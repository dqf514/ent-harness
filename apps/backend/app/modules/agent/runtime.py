"""智能体 ACP 桥接：单进程 + 每会话动态挂载统一 MCP。

- 智能体 以 `智能体 --profile acp` 启动（stdio ACP v1），进程内一次只挂载一个 MCP server
  （平台统一 MCP，工具来自各模块 `tools.py`）。
- 每个会话 `session/new` / `session/resume` 时新签该用户的 `aud=智能体-mcp` 令牌，
  通过 MCP HTTP 头注入，不落盘。
- 模型配置：进程启动时按 DB 中默认 chat 模型生成 model patch（llm-pi-ai 路由）。
- 权限应答：智能体 的 session/request_permission 在平台侧统一策略下处理——只读工具
  自动放行；写工具默认拒绝（写操作走平台审批单）。
"""
from __future__ import annotations

import asyncio
import ipaddress
import json
import logging
import time
from contextlib import suppress
from pathlib import Path
from urllib.parse import urlparse

from sqlalchemy import select

from app.core.config import settings
from app.core.crypto import decrypt_secret
from app.core.db import session_scope
from app.core.errors import AppError
from app.core.security import create_mcp_token, create_service_token
from app.modules.ai.models import AIModel, AIProvider

logger = logging.getLogger("ent.agent.runtime")

try:  # agent-client-protocol 未安装时 agent 功能整体不可用
    import acp
    from acp.schema import (
        AllowedOutcome,
        ClientCapabilities,
        DeniedOutcome,
        HttpHeader,
        HttpMcpServer,
        RequestPermissionResponse,
    )
except ImportError:  # pragma: no cover
    acp = None
    AllowedOutcome = ClientCapabilities = DeniedOutcome = None  # type: ignore[assignment]
    HttpHeader = HttpMcpServer = RequestPermissionResponse = None  # type: ignore[assignment]

_SPAWN_TIMEOUT_SECONDS = 60


class AcpUnavailable(Exception):
    """智能体 ACP 运行环境不可用。"""


class _ClientHandler:
    def __init__(self) -> None:
        self._subscribers: dict[str, set[asyncio.Queue]] = {}

    def subscribe(self, session_id: str) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue()
        self._subscribers.setdefault(session_id, set()).add(q)
        return q

    def unsubscribe(self, session_id: str, q: asyncio.Queue) -> None:
        subs = self._subscribers.get(session_id)
        if subs is None:
            return
        subs.discard(q)
        if not subs:
            self._subscribers.pop(session_id, None)

    async def session_update(self, session_id: str, update, **kwargs) -> None:
        subs = self._subscribers.get(session_id)
        if not subs:
            return
        event = update.model_dump(exclude_none=True) if hasattr(update, "model_dump") else update
        for q in subs:
            q.put_nowait(event)

    async def request_permission(self, session_id: str, tool_call, options, **kwargs):
        """智能体 工具审批应答：只读类工具自动 allow-once，其余拒绝（写工具走平台审批单）。"""
        title = (getattr(tool_call, "title", "") or "").lower()
        read_only_hint = any(
            token in title for token in ("search", "list", "get", "read", "whoami", "stats")
        ) and not any(token in title for token in ("create", "update", "delete", "write", "add"))
        if read_only_hint:
            option_id = next(
                (o.option_id for o in options if o.option_id == "allow-once"),
                options[0].option_id if options else "allow-once",
            )
            return RequestPermissionResponse(outcome=AllowedOutcome(outcome="selected", option_id=option_id))
        reject_id = next((o.option_id for o in options if o.option_id == "reject-once"), None)
        if reject_id is not None:
            return RequestPermissionResponse(outcome=AllowedOutcome(outcome="selected", option_id=reject_id))
        return RequestPermissionResponse(outcome=DeniedOutcome(outcome="cancelled"))


def _is_local_model_endpoint(base_url: str) -> bool:
    host = urlparse(base_url).hostname or ""
    if host in ("localhost", "127.0.0.1", "::1"):
        return True
    try:
        return ipaddress.ip_address(host).is_private
    except ValueError:
        return host.endswith(".local")


class AcpBridge:
    """单租户单 智能体 ACP 进程（懒启动、崩溃自愈、shutdown 时 close_all）。"""

    def __init__(self) -> None:
        self._handler = _ClientHandler()
        self._cm = None
        self._conn = None
        self._proc = None
        self._active_sessions: set[str] = set()
        self._mount_times: dict[str, float] = {}
        self._model_egress = "local"
        self._lock = asyncio.Lock()
        self._session_locks: dict[str, asyncio.Lock] = {}
        self._model_user_id = ""
        self._model_name = ""
        self._model_base_url = ""
        self._model_supports_vision = False
        self._resolved_supports_vision = False

    def _session_lock(self, session_id: str) -> asyncio.Lock:
        lock = self._session_locks.get(session_id)
        if lock is None:
            lock = asyncio.Lock()
            self._session_locks[session_id] = lock
        return lock

    @property
    def available(self) -> bool:
        return acp is not None and bool(settings.dsh_bin)

    # ---------------- patches ----------------

    def _patches_dir(self) -> Path:
        base = settings.dsh_patches_path or str(Path(settings.dsh_home or ".智能体") / "patches")
        d = Path(base)
        d.mkdir(parents=True, exist_ok=True)
        return d

    @staticmethod
    def _has_content(path: Path) -> bool:
        try:
            for line in path.read_text(encoding="utf-8").splitlines():
                s = line.strip()
                if s and not s.startswith("#"):
                    return True
        except OSError:
            return False
        return False

    def _ensure_base_patch(self) -> Path:
        p = self._patches_dir() / "base.yml"
        if not p.exists():
            p.write_text(
                "# 智能体 基础 patch（静态）。\n"
                "# 预留：禁用 session-persistence-jsonl 并换 PG 持久化插件（见 智能体/plugins）。\n",
                encoding="utf-8",
            )
        return p

    def _write_process_patch(self, model_name: str, supports_vision: bool = False) -> Path:
        p = self._patches_dir() / "acp-model.yml"
        model_literal = json.dumps(model_name)
        fetch_enabled = str(settings.dsh_web_fetch_enabled).lower()
        search_enabled = str(settings.dsh_web_search_enabled and bool(settings.deepseek_api_key)).lower()
        p.write_text(
            "# 由 agent runtime 自动生成（进程启动时覆盖），请勿手改\n"
            "- id: llm-pi-ai\n"
            "  config:\n"
            "    providers:\n"
            "      ent:\n"
            "        displayName: Ent 平台模型\n"
            "        api: openai-completions\n"
            '        baseURL: !!js "process.env.ENT_MODEL_BASE_URL ?? \'\'"\n'
            "        apiKeyEnv: ENT_MODEL_API_KEY\n"
            "        models:\n"
            f"          - id: {model_literal}\n"
            "            contextWindow: 131072\n"
            + ('            input: ["text", "image"]\n' if supports_vision else '')
            + "- id: acp\n"
            "  config:\n"
            "    provider: ent\n"
            f"    model: {model_literal}\n"
            "- id: tool-web\n"
            "  config:\n"
            f"    fetch: {fetch_enabled}\n"
            f"    search: {search_enabled}\n",
            encoding="utf-8",
        )
        return p

    # ---------------- model ----------------

    async def _resolve_chat_model(self, user, requested_model_id: str = "") -> tuple[str, str, str]:
        """按实际用户和会话模型解析网关凭证；空值表示自动选择。"""
        async with session_scope() as session:
            # ACP 会把下游 429 折叠成无正文错误。启动会话前先检查同一配额，
            # 保留准确的额度原因；真正请求仍由 AI 网关再次强制执行配额。
            from app.modules.ai.service import check_quota, quota_exceeded_error
            from app.modules.iam.service import build_actor

            actor = await build_actor(session, user.id)
            if actor is None:
                raise AppError("unauthorized", "用户不存在或已停用", 401)
            decision = await check_quota(session, actor)
            if not decision.allowed:
                raise quota_exceeded_error(decision)
            stmt = (
                select(AIModel, AIProvider)
                .join(AIProvider, AIProvider.id == AIModel.provider_id)
                .where(
                    AIModel.enabled.is_(True),
                    AIProvider.enabled.is_(True),
                    AIModel.capability.in_(["agent", "chat"]),
                )
                .order_by(AIModel.capability == "agent", AIModel.is_default.desc(), AIModel.created_at.desc())
                .limit(1)
            )
            if requested_model_id:
                stmt = stmt.where(AIModel.model_id == requested_model_id)
            row = (await session.execute(stmt)).first()
            if row is None:
                raise AcpUnavailable("所选模型不存在、已停用或不适用于聊天 / Agent")
            model, provider = row
            self._model_egress = "local" if _is_local_model_endpoint(provider.base_url) else "external"
            supports_vision = model.supports_vision or model.capability == "vision" or (
                provider.base_url.rstrip("/") == settings.local_model_base_url.rstrip("/") and model.model_id == settings.local_model_id
            )
            self._resolved_supports_vision = supports_vision
            if settings.dsh_gateway_url:
                return (
                    model.model_id,
                    settings.dsh_gateway_url.rstrip("/"),
                    create_service_token(user.id, days=30, session_version=user.session_version),
                )
        api_key = decrypt_secret(provider.api_key_enc) if provider.api_key_enc else "sk-local"
        return model.model_id, provider.base_url, api_key

    # ---------------- process ----------------

    def _workspace(self) -> Path:
        base = settings.dsh_workspace_root or str(Path(settings.dsh_home or ".智能体") / "workspace")
        p = Path(base)
        p.mkdir(parents=True, exist_ok=True)
        return p

    def _mcp_server(self, user, conversation_id: str = "") -> "HttpMcpServer":
        token = create_mcp_token(user.id, settings.dsh_mcp_token_expire_minutes, session_version=user.session_version)
        return HttpMcpServer(
            type="http",
            name="ent",
            url=settings.dsh_mcp_url,
            headers=[
                HttpHeader(name="Authorization", value=f"Bearer {token}"),
                HttpHeader(name="X-Ent-Model-Egress", value=self._model_egress),
                HttpHeader(name="X-Ent-Conversation-Id", value=conversation_id),
            ],
        )

    async def _get_conn(self, user, requested_model_id: str = ""):
        if acp is None:
            raise AcpUnavailable("未安装 agent-client-protocol")
        if not settings.dsh_bin:
            raise AcpUnavailable("未配置 DSH_BIN")
        async with self._lock:
            self._discard_if_dead()
            model_name, base_url, api_key = await self._resolve_chat_model(user, requested_model_id)
            supports_vision = self._resolved_supports_vision
            if self._conn is not None and self._model_user_id == user.id and self._model_name == model_name and self._model_base_url == base_url and self._model_supports_vision == supports_vision:
                return self._conn
            if self._conn is not None:
                await self._close_locked()
            patches: list[str] = []
            base_patch = self._ensure_base_patch()
            if self._has_content(base_patch):
                patches.append(str(base_patch))
            patches.append(str(self._write_process_patch(model_name, supports_vision)))
            args = ["--profile", "acp"]
            for p in patches:
                args += ["--patch", p]
            dsh_home = Path(settings.dsh_home or ".智能体")
            dsh_home.mkdir(parents=True, exist_ok=True)
            env = {
                "DSH_HOME": str(dsh_home),
                "ENT_MODEL_BASE_URL": base_url,
                "ENT_MODEL_API_KEY": api_key,
            }
            if settings.deepseek_api_key:
                env["DEEPSEEK_API_KEY"] = settings.deepseek_api_key
            if settings.deepseek_search_base_url:
                env["DEEPSEEK_SEARCH_BASE_URL"] = settings.deepseek_search_base_url
            if settings.dsh_pg_url:
                env["DSH_PG_URL"] = settings.dsh_pg_url
            cm = acp.spawn_agent_process(
                self._handler, settings.dsh_bin, *args, env=env, cwd=str(self._workspace())
            )
            try:
                conn, proc = await asyncio.wait_for(cm.__aenter__(), timeout=_SPAWN_TIMEOUT_SECONDS)
                await asyncio.wait_for(
                    conn.initialize(
                        protocol_version=acp.PROTOCOL_VERSION,
                        client_capabilities=ClientCapabilities(),
                    ),
                    timeout=_SPAWN_TIMEOUT_SECONDS,
                )
            except Exception:
                with suppress(Exception):
                    await cm.__aexit__(None, None, None)
                raise
            self._cm, self._conn, self._proc = cm, conn, proc
            self._model_user_id = user.id
            self._model_name = model_name
            self._model_base_url = base_url
            self._model_supports_vision = supports_vision
            logger.info("智能体 ACP 进程已启动（pid=%s，模型 %s，用户 %s，图片输入 %s）", proc.pid, model_name, user.username, supports_vision)
            return conn

    def _discard_if_dead(self) -> None:
        if self._proc is not None and self._proc.returncode is not None:
            logger.warning("智能体 ACP 进程已退出（rc=%s），下次请求自动重建", self._proc.returncode)
            self._cm = self._conn = self._proc = None
            self._model_user_id = self._model_name = self._model_base_url = ""
            self._active_sessions.clear()
            self._mount_times.clear()

    async def _close_locked(self) -> None:
        cm = self._cm
        self._cm = self._conn = self._proc = None
        self._active_sessions.clear()
        self._mount_times.clear()
        if cm is not None:
            with suppress(Exception):
                await cm.__aexit__(None, None, None)

    async def close_all(self) -> None:
        async with self._lock:
            await self._close_locked()

    # ---------------- session ----------------

    async def new_session(self, user, conversation_id: str = "", model_id: str = "") -> str:
        conn = await self._get_conn(user, model_id)
        resp = await conn.new_session(cwd=str(self._workspace()), mcp_servers=[self._mcp_server(user, conversation_id)])
        self._active_sessions.add(resp.session_id)
        self._mount_times[resp.session_id] = time.monotonic()
        return resp.session_id

    def _mount_token_stale(self, session_id: str) -> bool:
        mounted_at = self._mount_times.get(session_id)
        if mounted_at is None:
            return False
        ttl = settings.dsh_mcp_token_expire_minutes * 60
        margin = min(1800, ttl * 0.1)
        return (time.monotonic() - mounted_at) > ttl - margin

    async def resume_session(self, user, session_id: str, conversation_id: str = "", model_id: str = "") -> None:
        async with self._session_lock(session_id):
            conn = await self._get_conn(user, model_id)
            if session_id in self._active_sessions:
                if not self._mount_token_stale(session_id):
                    return
                async with self._lock:
                    await self._close_locked()
                conn = await self._get_conn(user, model_id)
            await conn.resume_session(
                session_id=session_id, cwd=str(self._workspace()), mcp_servers=[self._mcp_server(user, conversation_id)]
            )
            self._active_sessions.add(session_id)
            self._mount_times[session_id] = time.monotonic()

    async def run_turn(self, user, dsh_session_id: str, question: str | list, model_id: str = ""):
        async with self._session_lock(dsh_session_id):
            async for item in self._run_turn(user, dsh_session_id, question, model_id):
                yield item

    async def cancel_session(self, dsh_session_id: str) -> None:
        if self._conn is not None:
            with suppress(Exception):
                await self._conn.cancel(dsh_session_id)

    async def _run_turn(self, user, dsh_session_id: str, question: str | list, model_id: str = ""):
        try:
            conn = await self._get_conn(user, model_id)
        except Exception as exc:
            yield {"kind": "error", "detail": f"智能体 进程不可用: {exc}"}
            return
        queue = self._handler.subscribe(dsh_session_id)
        parts: list[str] = []
        prompt_blocks = [acp.text_block(question)] if isinstance(question, str) else question
        prompt_task = asyncio.create_task(
            conn.prompt(session_id=dsh_session_id, prompt=prompt_blocks)
        )
        try:
            while True:
                if prompt_task.done() and queue.empty():
                    break
                try:
                    event = await asyncio.wait_for(queue.get(), timeout=0.2)
                except asyncio.TimeoutError:
                    continue
                if event.get("session_update") == "agent_message_chunk":
                    content = event.get("content") or {}
                    if content.get("type") == "text":
                        parts.append(content.get("text") or "")
                yield {"kind": "event", "event": event}
            try:
                resp = prompt_task.result()
            except Exception as exc:
                logger.warning("智能体 ACP 运行失败（会话 %s）: %s", dsh_session_id, exc)
                self._discard_if_dead()
                yield {"kind": "error", "detail": f"智能体 运行失败: {exc}"}
                return
            yield {
                "kind": "done",
                "final_response": "".join(parts),
                "finish_reason": getattr(resp, "stop_reason", None),
            }
        finally:
            self._handler.unsubscribe(dsh_session_id, queue)
            if not prompt_task.done():
                prompt_task.cancel()
                with suppress(Exception):
                    await conn.cancel(dsh_session_id)


bridge = AcpBridge()
