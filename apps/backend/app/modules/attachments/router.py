from __future__ import annotations

import jwt
from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.actor import Actor
from app.core.db import get_db
from app.core.errors import AppError
from app.core.security import FILE_TOKEN_AUDIENCE, decode_access_token
from app.modules.attachments import service
from app.modules.iam.deps import get_actor
from app.modules.iam.service import build_actor

router = APIRouter(prefix="/attachments", tags=["attachments"])


@router.get("/file/{attachment_id}")
async def read_file(attachment_id: str, t: str = Query(default=""), db: AsyncSession = Depends(get_db)) -> FileResponse:
    if not t:
        raise AppError("unauthorized", "缺少附件访问令牌", 401)
    try:
        payload = decode_access_token(t, audience=FILE_TOKEN_AUDIENCE)
    except jwt.PyJWTError as exc:
        raise AppError("unauthorized", "附件令牌无效或已过期", 401) from exc
    actor = await build_actor(db, payload["sub"])
    if actor is None:
        raise AppError("unauthorized", "附件访问者不存在或已停用", 401)
    if int(payload.get("sv", 0)) != actor.session_version:
        raise AppError("unauthorized", "附件令牌已失效，请重新打开文件", 401)
    path, row = await service.get_attachment_file(db, actor, attachment_id)
    return FileResponse(path, media_type=row.content_type, filename=row.original_name, content_disposition_type="inline")


@router.get("/{resource_type}/{resource_id}")
async def list_files(resource_type: str, resource_id: str, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.list_attachments(db, actor, resource_type, resource_id)


@router.post("/{resource_type}/{resource_id}")
async def upload_files(
    resource_type: str,
    resource_id: str,
    files: list[UploadFile] = File(...),
    category: str = Form(default="general"),
    description: str = Form(default=""),
    visibility: str = Form(default="resource"),
    ai_index: bool = Form(default=False),
    allow_external_model: bool = Form(default=False),
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await service.upload_attachments(db, actor, resource_type, resource_id, files, category, description, visibility, ai_index, allow_external_model)


@router.delete("/{attachment_id}")
async def delete_file(attachment_id: str, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.delete_attachment(db, actor, attachment_id)
