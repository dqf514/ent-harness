from __future__ import annotations

import jwt
from fastapi import APIRouter, Depends, Query, Request, WebSocket, WebSocketDisconnect
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.actor import Actor
from app.core.config import settings
from app.core.db import SessionLocal, get_db
from app.core.registry import PermissionDef
from app.core.security import decode_access_token
from app.core.tools import ToolSpec
from app.modules.iam.deps import get_actor
from app.modules.iam.service import build_actor
from app.modules.platform import setup_service

router = APIRouter(tags=["platform"])


@router.get("/platform/branding")
async def public_branding(db: AsyncSession = Depends(get_db)) -> dict:
    """登录页可读取的非敏感品牌信息，不暴露 SMTP 或初始化细节。"""
    from app.core.settings_store import get_value

    brand = await get_value(db, "brand", {})
    return {
        "app_name": brand.get("app_name") or settings.app_name,
        "company_name": brand.get("company_name") or "",
    }


@router.get("/platform/meta")
async def platform_meta(request: Request, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    """前端启动时拉取：模块清单、权限目录、Agent 工具、当前身份。"""
    registry = request.app.state.registry
    setup = await setup_service.setup_status(db, actor)
    return {
        "app": {"name": setup["company"]["app_name"], "env": settings.env},
        "modules": registry.module_manifests(),
        "permissions": registry.permission_catalog(),
        "tools": [t.manifest() for t in registry.tool_catalog()],
        "actor": actor.to_dict(),
        "setup": setup,
    }


async def _whoami(actor: Actor, _args: dict) -> dict:
    return actor.to_dict()


TOOLS = (
    ToolSpec(
        name="platform_whoami",
        title="查询当前身份",
        description="返回当前调用者的身份、角色与有效权限。",
        permission="agent.chat",
        approval="auto",
        risk="low",
        handler=_whoami,
    ),
)


@router.websocket("/realtime")
async def realtime(ws: WebSocket, token: str = Query(default="")) -> None:
    """实时通道：连接后由平台推送聊天消息、待办与 Agent 流事件。"""
    from app.core.realtime import hub

    try:
        payload = decode_access_token(token)
    except jwt.PyJWTError:
        await ws.close(code=4401)
        return
    async with SessionLocal() as db:
        actor = await build_actor(db, payload["sub"])
    if actor is None:
        await ws.close(code=4401)
        return
    await ws.accept()
    hub.connect(actor.user_id, ws)
    await ws.send_json({"type": "connected", "user_id": actor.user_id})
    try:
        while True:
            message = await ws.receive_json()
            if message.get("type") == "ping":
                await ws.send_json({"type": "pong"})
    except WebSocketDisconnect:
        return
    finally:
        hub.disconnect(actor.user_id, ws)
