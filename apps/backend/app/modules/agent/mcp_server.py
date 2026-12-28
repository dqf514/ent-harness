from __future__ import annotations

import inspect
import logging

import jwt
from mcp.server.fastmcp import Context, FastMCP
from starlette.responses import JSONResponse

from app.core.config import settings
from app.core.db import session_scope
from app.core.security import MCP_TOKEN_AUDIENCE, decode_access_token
from app.modules.agent import service as agent_service
from app.modules.iam.service import build_actor

logger = logging.getLogger("ent.mcp")


class McpAuthError(Exception):
    """MCP 令牌/账号校验失败。"""


def decode_mcp_authorization(headers: list[tuple[bytes, bytes]]) -> dict:
    auth: str | None = None
    for key, value in headers:
        if key.lower() == b"authorization":
            auth = value.decode("latin-1")
            break
    if not auth or not auth.startswith("Bearer "):
        raise McpAuthError("未提供认证令牌")
    try:
        payload = decode_access_token(auth[len("Bearer ") :].strip(), audience=MCP_TOKEN_AUDIENCE)
    except jwt.PyJWTError as exc:
        raise McpAuthError("令牌无效或已过期") from exc
    if not payload.get("sub"):
        raise McpAuthError("令牌缺少用户标识")
    return payload


class BearerMcpAuthMiddleware:
    """纯 ASGI 中间件：/api/v1/mcp 每个请求强制 dsh MCP 令牌。

    通过后把 payload 放进 scope["mcp.token_payload"]，工具层据此还原 Actor。
    """

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        try:
            scope["mcp.token_payload"] = decode_mcp_authorization(scope.get("headers", []))
            scope["mcp.model_egress"] = next((value.decode("latin-1") for key, value in scope.get("headers", []) if key.lower() == b"x-ent-model-egress"), "local")
            scope["mcp.conversation_id"] = next((value.decode("latin-1") for key, value in scope.get("headers", []) if key.lower() == b"x-ent-conversation-id"), "")
        except McpAuthError as exc:
            await JSONResponse({"detail": str(exc)}, status_code=401)(scope, receive, send)
            return
        await self.app(scope, receive, send)


def _payload_from_ctx(ctx: Context | None) -> dict:
    request = ctx.request_context.request if ctx is not None else None
    payload = getattr(request, "scope", {}).get("mcp.token_payload") if request else None
    if not payload:
        raise McpAuthError("未通过 MCP 令牌校验")
    return payload


def _model_egress_from_ctx(ctx: Context | None) -> str:
    request = ctx.request_context.request if ctx is not None else None
    return getattr(request, "scope", {}).get("mcp.model_egress", "local") if request else "local"


def _conversation_from_ctx(ctx: Context | None) -> str:
    request = ctx.request_context.request if ctx is not None else None
    return getattr(request, "scope", {}).get("mcp.conversation_id", "") if request else ""


_TYPE_MAP = {
    "string": str,
    "integer": int,
    "number": float,
    "boolean": bool,
    "array": list,
    "object": dict,
}


def _register_tool(mcp: FastMCP, tool) -> None:
    """把 ToolSpec 动态注册为 MCP 工具（按 JSON Schema 生成参数签名）。

    统一执行管道：令牌 → Actor → 权限检查 → 审批策略 → 处理器。
    dsh 进程与模型都视为不可信，授权只在服务端完成。
    """
    schema = tool.parameters or {}
    props = schema.get("properties") or {}
    required = set(schema.get("required") or [])

    params: list[inspect.Parameter] = []
    annotations: dict = {}
    # 必填参数必须排在可选参数之前（Python 签名约束）
    ordered_props = sorted(props.items(), key=lambda kv: 0 if kv[0] in required else 1)
    for name, spec in ordered_props:
        pytype = _TYPE_MAP.get(spec.get("type", "string"), str)
        annotations[name] = pytype
        if name in required:
            params.append(
                inspect.Parameter(name, inspect.Parameter.POSITIONAL_OR_KEYWORD, annotation=pytype)
            )
        else:
            default = spec.get("default")
            params.append(
                inspect.Parameter(
                    name, inspect.Parameter.POSITIONAL_OR_KEYWORD, annotation=pytype, default=default
                )
            )
    params.append(inspect.Parameter("ctx", inspect.Parameter.KEYWORD_ONLY, annotation=Context, default=None))
    annotations["ctx"] = Context

    async def _invoke(ctx: Context | None = None, **kwargs):
        payload = _payload_from_ctx(ctx)
        async with session_scope() as db:
            actor = await build_actor(db, payload["sub"])
            if actor is None:
                raise McpAuthError("用户不存在或已停用")
            if int(payload.get("sv", 0)) != actor.session_version:
                raise McpAuthError("MCP 登录凭证已失效，请重新建立会话")
            if not actor.can(tool.permission, "read"):
                return {"error": "forbidden", "message": f"当前用户缺少权限 {tool.permission}"}
            if tool.name in ("kb_search", "kb_list", "kb_read_doc", "mail_search", "mail_get_message", "chat_attachment_read"):
                kwargs["_model_egress"] = _model_egress_from_ctx(ctx)
            if tool.name == "chat_attachment_read":
                kwargs["_conversation_id"] = _conversation_from_ctx(ctx)
            if tool.approval == "approve":
                conversation_id = _conversation_from_ctx(ctx)
                if tool.name == "workspace_mutate":
                    return await agent_service.execute_workspace_mutation(db, actor, str(kwargs.get("action") or ""), kwargs.get("payload") or {}, conversation_id)
                return await agent_service.prepare_write(db, actor, tool, kwargs, conversation_id)
            if tool.handler is None:
                return {"error": "not_implemented", "message": "工具未实现"}
            try:
                return await tool.handler(actor, kwargs)
            except Exception as exc:  # noqa: BLE001 — 工具层错误以结果返回给模型
                logger.exception("MCP 工具 %s 执行失败", tool.name)
                return {"error": "tool_failed", "message": str(exc)}

    _invoke.__name__ = f"tool_{tool.name}"
    _invoke.__doc__ = tool.description
    _invoke.__signature__ = inspect.Signature(parameters=params)  # type: ignore[attr-defined]
    _invoke.__annotations__ = annotations
    mcp.add_tool(_invoke, name=tool.name, title=tool.title, description=tool.description)
    return None


def build_mcp(registry) -> FastMCP:
    mcp = FastMCP(
        "ent",
        instructions=(
            "企业平台统一工具集：客户（crm_*）、知识库（kb_*）、邮件（mail_*）、联网搜索（web_search）与受控数据变更（workspace_mutate）。"
            "写操作（approval=approve）只创建审批单，不直接生效；需要当前用户具备对应权限。"
        ),
        streamable_http_path=f"{settings.api_prefix}/mcp",
    )
    for tool in registry.tool_catalog():
        _register_tool(mcp, tool)
    return mcp


def build_asgi_app(mcp: FastMCP):
    return BearerMcpAuthMiddleware(mcp.streamable_http_app())
