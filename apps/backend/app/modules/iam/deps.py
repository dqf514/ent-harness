from __future__ import annotations

from typing import Annotated

import jwt
from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.actor import Actor
from app.core.db import get_db
from app.core.errors import AppError, Forbidden
from app.core.security import decode_access_token
from app.modules.iam.service import build_actor

_bearer = HTTPBearer(auto_error=False)


async def get_actor(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Actor:
    if credentials is None or not credentials.credentials:
        raise AppError("unauthorized", "未登录", 401)
    raw = credentials.credentials
    if raw.startswith("ent_"):
        # 个人访问令牌（PAT）
        from app.modules.iam.service import authenticate_personal_token

        actor = await authenticate_personal_token(db, raw)
        if actor is None:
            raise AppError("unauthorized", "个人令牌无效、已过期或已吊销", 401)
        return actor
    try:
        payload = decode_access_token(raw)
    except jwt.PyJWTError as exc:
        raise AppError("unauthorized", "登录已失效，请重新登录", 401) from exc
    actor = await build_actor(db, payload["sub"])
    if actor is None:
        raise AppError("unauthorized", "用户不存在或已停用", 401)
    if int(payload.get("sv", 0)) != actor.session_version:
        raise AppError("session_revoked", "登录状态已失效，请使用新密码重新登录", 401)
    return actor


def require(permission: str, level: str = "read"):
    """路由依赖工厂：要求当前用户具备某权限的最低级别。"""

    async def dependency(actor: Annotated[Actor, Depends(get_actor)]) -> Actor:
        if not actor.can(permission, level):
            raise Forbidden(permission)
        return actor

    return dependency
