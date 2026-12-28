from __future__ import annotations

from pathlib import Path

import jwt
from fastapi import APIRouter, Depends, File, Query, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.actor import Actor
from app.core.config import settings
from app.core.db import get_db
from app.core.errors import AppError
from app.core.security import FILE_TOKEN_AUDIENCE, decode_access_token
from app.modules.iam.deps import get_actor
from app.modules.iam.models import User
from app.modules.iam.profile_schemas import ProfileUpdate
from app.modules.iam.service import build_actor
from app.modules.iam import profile_service

router = APIRouter(prefix="/iam", tags=["iam-profile"])


@router.post("/profile/avatar")
async def upload_profile_avatar(
    file: UploadFile = File(...),
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await profile_service.upload_avatar(db, actor, file)


@router.delete("/profile/avatar")
async def delete_profile_avatar(actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await profile_service.delete_avatar(db, actor)


@router.get("/avatars/{user_id}")
async def get_user_avatar(user_id: str, t: str = Query(default=""), db: AsyncSession = Depends(get_db)) -> FileResponse:
    try:
        payload = decode_access_token(t, audience=FILE_TOKEN_AUDIENCE)
    except jwt.PyJWTError as exc:
        raise AppError("unauthorized", "头像访问令牌无效或已过期", 401) from exc
    viewer = await build_actor(db, str(payload.get("sub") or ""))
    if viewer is None or int(payload.get("sv", 0)) != viewer.session_version:
        raise AppError("unauthorized", "头像访问令牌已失效", 401)
    target = await db.get(User, user_id)
    root = (Path(settings.upload_dir) / "avatars").resolve()
    path = Path(target.avatar_path).resolve() if target and target.avatar_path else None
    if path is None or root not in path.parents or not path.is_file():
        raise AppError("not_found", "用户尚未设置头像", 404)
    return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=3600"})


@router.get("/profile")
async def get_profile(actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await profile_service.get_profile(db, actor)


@router.put("/profile")
async def save_profile(
    payload: ProfileUpdate,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await profile_service.save_profile(db, actor, payload)
