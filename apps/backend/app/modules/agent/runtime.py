"""dsh ACP 桥接：单进程 + 每会话动态挂载统一 MCP。

- dsh 以 `dsh --profile acp` 启动（stdio ACP v1），进程内一次只挂载一个 MCP server
  （平台统一 MCP，工具来自各模块 `tools.py`）。
- 每个会话 `session/new` / `session/resume` 时新签该用户的 `aud=dsh-mcp` 令牌，
  通过 MCP HTTP 头注入，不落盘。
- 模型配置：进程启动时按 DB 中默认 chat 模型生成 model patch（llm-pi-ai 路由）。
- 权限应答：dsh 的 session/request_permission 在平台侧统一策略下处理——只读工具
  自动放行；写工具默认拒绝（写操作走平台审批单）。
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import time
from contextlib import suppress
from pathlib import Path

from sqlalchemy import select

from app.core.config import settings
from app.core.crypto import decrypt_secret
from app.core.db import SessionLocal
from app.core.security import create_mcp_token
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
    """dsh ACP 运行环境不可用。"""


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
        """dsh 工具审批应答：只读类工具自动 allow-once，其余拒绝（写工具走平台审批单）。"""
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


class AcpBridge:
    """单租户单 dsh ACP 进程（懒启动、崩溃自愈、shutdown 时 close_all）。"""

    def __init__(self) -> None:
        self._handler = _ClientHandler()
        self._cm = None
        self._conn = None
        self._proc = None
        self._active_sessions: set[str] = set()
        self._mount_times: dict[str, float] = {}
        self._lock = asyncio.Lock()
        self._session_locks: dict[str, asyncio.Lock] = {}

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
        base = settings.dsh_patches_path or str(Path(settings.dsh_home or ".dsh") / "patches")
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
                "# dsh 基础 patch（静态）。\n"
                "# 预留：禁用 session-persistence-jsonl 并换 PG 持久化插件（见 dsh/plugins）。\n",
                encoding="utf-8",
            )
        return p

    def _write_process_patch(self, model_name: str) -> Path:
        p = self._patches_dir() / "acp-model.yml"
        model_literal = json.dumps(model_name)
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
            "- id: acp\n"
            "  config:\n"
            "    provider: ent\n"
            f"    model: {model_literal}\n"
            "- id: tool-web\n"
            "  disabled: true\n",
            encoding="utf-8",
        )
        return p

    # ---------------- model ----------------

    async def _resolve_chat_model(self) -> tuple[str, str, str]:
        """读取默认 chat 模型：DB 注册的 AIModel + AIProvider。

        配置了 dsh_gateway_url（默认）时，返回平台 AI 网关地址 + 服务令牌，
        使 dsh 的模型调用同样经过网关的配额与计量。
        """
        async with SessionLocal() as session:
            row = (
                await session.execute(
                    select(AIModel, AIProvider)
                    .join(AIProvider, AIProvider.id == AIModel.provider_id)
                    .where(
                        AIModel.enabled.is_(True),
                        AIProvider.enabled.is_(True),
                        AIModel.capability == "chat",
                    )
                    .order_by(AIModel.is_default.desc(), AIModel.created_at.desc())
                    .limit(1)
                )
            ).first()
            if row is None:
                raise AcpUnavailable("尚未在「AI 管理」中注册可用的对话模型")
            model, provider = row
            if settings.dsh_gateway_url:
                from app.core.security import create_service_token
                from app.modules.iam.models import User as IamUser

                admin = (
                    await session.execute(
                        select(IamUser)
                        .where(IamUser.is_system_admin.is_(True), IamUser.is_active.is_(True))
                        .order_by(IamUser.created_at)
                        .limit(1)
                    )
                ).scalar_one_or_none()
                if admin is not None:
                    return (
                        model.model_id,
                        settings.dsh_gateway_url.rstrip("/"),
                        create_service_token(admin.id, days=30),
                    )
        api_key = decrypt_secret(provider.api_key_enc) if provider.api_key_enc else "sk-local"
        return model.model_id, provider.base_url, api_key

    # ---------------- process ----------------

    def _workspace(self) -> Path:
        base = settings.dsh_workspace_root or str(Path(settings.dsh_home or ".dsh") / "workspace")
        p = Path(base)
        p.mkdir(parents=True, exist_ok=True)
        return p

    def _mcp_server(self, user) -> "HttpMcpServer":
        token = create_mcp_token(user.id, settings.dsh_mcp_token_expire_minutes)
        return HttpMcpServer(
            type="http",
            name="ent",
            url=settings.dsh_mcp_url,
            headers=[HttpHeader(name="Authorization", value=f"Bearer {token}")],
        )

    async def _get_conn(self):
        if acp is None:
            raise AcpUnavailable("未安装 agent-client-protocol")
        if not settings.dsh_bin:
            raise AcpUnavailable("未配置 DSH_BIN")
        async with self._lock:
            self._discard_if_dead()
            if self._conn is not None:
                return self._conn
            model_name, base_url, api_key = await self._resolve_chat_model()
            patches: list[str] = []
            base_patch = self._ensure_base_patch()
            if self._has_content(base_patch):
                patches.append(str(base_patch))
            patches.append(str(self._write_process_patch(model_name)))
            args = ["--profile", "acp"]
            for p in patches:
                args += ["--patch", p]
            dsh_home = Path(settings.dsh_home or ".dsh")
            dsh_home.mkdir(parents=True, exist_ok=True)
            env = {
                "DSH_HOME": str(dsh_home),
                "ENT_MODEL_BASE_URL": base_url,
                "ENT_MODEL_API_KEY": api_key,
            }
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
            logger.info("dsh ACP 进程已启动（pid=%s，模型 %s）", proc.pid, model_name)
            return conn

    def _discard_if_dead(self) -> None:
        if self._proc is not None and self._proc.returncode is not None:
            logger.warning("dsh ACP 进程已退出（rc=%s），下次请求自动重建", self._proc.returncode)
            self._cm = self._conn = self._proc = None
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

    async def new_session(self, user) -> str:
        conn = await self._get_conn()
        resp = await conn.new_session(cwd=str(self._workspace()), mcp_servers=[self._mcp_server(user)])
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

    async def resume_session(self, user, session_id: str) -> None:
        async with self._session_lock(session_id):
            conn = await self._get_conn()
            if session_id in self._active_sessions:
                if not self._mount_token_stale(session_id):
                    return
                async with self._lock:
                    await self._close_locked()
                conn = await self._get_conn()
            await conn.resume_session(
                session_id=session_id, cwd=str(self._workspace()), mcp_servers=[self._mcp_server(user)]
            )
            self._active_sessions.add(session_id)
            self._mount_times[session_id] = time.monotonic()

    async def run_turn(self, user, dsh_session_id: str, question: str):
        async with self._session_lock(dsh_session_id):
            async for item in self._run_turn(dsh_session_id, question):
                yield item

    async def _run_turn(self, dsh_session_id: str, question: str):
        try:
            conn = await self._get_conn()
        except Exception as exc:
            yield {"kind": "error", "detail": f"dsh 进程不可用: {exc}"}
            return
        queue = self._handler.subscribe(dsh_session_id)
        parts: list[str] = []
        prompt_task = asyncio.create_task(
            conn.prompt(session_id=dsh_session_id, prompt=[acp.text_block(question)])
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
                logger.warning("dsh ACP 运行失败（会话 %s）: %s", dsh_session_id, exc)
                self._discard_if_dead()
                yield {"kind": "error", "detail": f"dsh 运行失败: {exc}"}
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
