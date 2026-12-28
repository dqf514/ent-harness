from __future__ import annotations

import mimetypes
import uuid
from pathlib import Path

import jwt
from fastapi import APIRouter, Depends, File, Query, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.actor import Actor
from app.core.config import settings
from app.core.db import get_db
from app.core.errors import AppError, Forbidden
from app.core.security import FILE_TOKEN_AUDIENCE, create_file_token, decode_access_token
from app.modules.chat import service
from app.modules.chat.schemas import (
    DirectCreate,
    GroupCreate,
    GroupUpdate,
    MembersAdd,
    MessageCreate,
    MessageUpdate,
    PinUpdate,
)
from app.modules.iam.deps import get_actor
from app.modules.iam.service import build_actor

router = APIRouter(prefix="/chat", tags=["chat"])

MAX_UPLOAD_BYTES = 25 * 1024 * 1024


def _require_chat(actor: Actor) -> None:
    if not actor.can("chat.use", "read"):
        raise Forbidden("chat.use")


def _upload_root() -> Path:
    root = Path(settings.upload_dir) / "chat"
    root.mkdir(parents=True, exist_ok=True)
    return root


@router.get("/users")
async def list_users(
    q: str = Query(default=""),
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    _require_chat(actor)
    return await service.list_users(db, actor, q=q)


@router.get("/conversations")
async def list_conversations(
    q: str = Query(default=""),
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    _require_chat(actor)
    return await service.list_conversations(db, actor, q=q)


@router.post("/conversations/direct")
async def create_direct(
    payload: DirectCreate,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    _require_chat(actor)
    return await service.get_or_create_direct(db, actor, payload.user_id)


@router.post("/conversations/group")
async def create_group(
    payload: GroupCreate,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    _require_chat(actor)
    return await service.create_group(db, actor, payload)


@router.get("/conversations/{conv_id}")
async def get_conversation(
    conv_id: str,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    _require_chat(actor)
    return await service.get_conversation(db, actor, conv_id)


@router.patch("/conversations/{conv_id}")
async def update_group(
    conv_id: str,
    payload: GroupUpdate,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    _require_chat(actor)
    return await service.update_group(db, actor, conv_id, payload)


@router.post("/conversations/{conv_id}/members")
async def add_members(
    conv_id: str,
    payload: MembersAdd,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    _require_chat(actor)
    return await service.add_members(db, actor, conv_id, payload.user_ids)


@router.delete("/conversations/{conv_id}/members/{user_id}")
async def remove_member(
    conv_id: str,
    user_id: str,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    _require_chat(actor)
    return await service.remove_member(db, actor, conv_id, user_id)


@router.delete("/conversations/{conv_id}")
async def hide_conversation(
    conv_id: str,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    _require_chat(actor)
    return await service.hide_conversation(db, actor, conv_id)


@router.put("/conversations/{conv_id}/pin")
async def pin_conversation(
    conv_id: str,
    payload: PinUpdate,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    _require_chat(actor)
    return await service.set_pinned(db, actor, conv_id, payload.pinned)


@router.get("/conversations/{conv_id}/messages")
async def list_messages(
    conv_id: str,
    before: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    _require_chat(actor)
    return await service.list_messages(db, actor, conv_id, before=before, limit=limit)


@router.get("/conversations/{conv_id}/messages/around/{message_id}")
async def messages_around(
    conv_id: str,
    message_id: str,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    _require_chat(actor)
    return await service.messages_around(db, actor, conv_id, message_id)


@router.post("/conversations/{conv_id}/messages")
async def send_message(
    conv_id: str,
    payload: MessageCreate,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    _require_chat(actor)
    return await service.send_message(db, actor, conv_id, payload)


@router.post("/conversations/{conv_id}/read")
async def mark_read(
    conv_id: str,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    _require_chat(actor)
    return await service.mark_read(db, actor, conv_id)


@router.post("/conversations/{conv_id}/typing")
async def typing(
    conv_id: str,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    _require_chat(actor)
    return await service.typing(db, actor, conv_id)


@router.patch("/messages/{message_id}")
async def edit_message(
    message_id: str,
    payload: MessageUpdate,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    _require_chat(actor)
    return await service.edit_message(db, actor, message_id, payload)


@router.delete("/messages/{message_id}")
async def recall_message(
    message_id: str,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    _require_chat(actor)
    return await service.recall_message(db, actor, message_id)


@router.get("/search")
async def search_messages(
    q: str = Query(min_length=1, max_length=200),
    conv_id: str = Query(default=""),
    limit: int = Query(default=30, ge=1, le=100),
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    _require_chat(actor)
    return await service.search_messages(db, actor, q, limit=limit, conv_id=conv_id)


@router.post("/upload")
async def upload_file(
    file: UploadFile = File(...),
    actor: Actor = Depends(get_actor),
) -> dict:
    _require_chat(actor)
    raw = await file.read()
    if not raw:
        raise AppError("validation_error", "文件为空", 422)
    if len(raw) > MAX_UPLOAD_BYTES:
        raise AppError("file_too_large", "文件超过 25MB 限制", 413)
    original = (file.filename or "file").strip() or "file"
    suffix = Path(original).suffix[:12]
    safe_suffix = "".join(ch for ch in suffix if ch.isalnum() or ch in "._-")
    stored = f"{uuid.uuid4().hex}{safe_suffix}"
    (_upload_root() / stored).write_bytes(raw)
    mime = file.content_type or mimetypes.guess_type(original)[0] or "application/octet-stream"
    token = create_file_token(actor.user_id, session_version=actor.session_version)
    return {
        "url": f"{settings.api_prefix}/chat/files/{stored}?t={token}",
        "name": original,
        "size": len(raw),
        "mime": mime,
        "type": "image" if mime.startswith("image/") else "file",
        "stored": stored,
    }


@router.get("/files/{filename}")
async def serve_file(filename: str, t: str = Query(default=""), db: AsyncSession = Depends(get_db)) -> FileResponse:
    """文件直链：通过短时效 file 令牌校验（供 <img>/下载链接使用）。"""
    if not t:
        raise AppError("unauthorized", "缺少文件令牌", 401)
    try:
        payload = decode_access_token(t, audience=FILE_TOKEN_AUDIENCE)
    except jwt.PyJWTError as exc:
        raise AppError("unauthorized", "文件令牌无效或已过期", 401) from exc
    actor = await build_actor(db, payload["sub"])
    if actor is None or int(payload.get("sv", 0)) != actor.session_version:
        raise AppError("unauthorized", "文件令牌已失效，请重新打开文件", 401)
    safe = Path(filename).name
    target = (_upload_root() / safe).resolve()
    if not str(target).startswith(str(_upload_root().resolve())) or not target.is_file():
        raise AppError("not_found", "文件不存在", 404)
    mime = mimetypes.guess_type(safe)[0] or "application/octet-stream"
    return FileResponse(target, media_type=mime)
