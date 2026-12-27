from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession

import jwt

from app.core.actor import Actor
from app.core.db import get_db
from app.core.errors import AppError
from app.core.security import FILE_TOKEN_AUDIENCE, decode_access_token
from app.modules.iam.service import build_actor
from app.modules.iam.deps import get_actor
from app.modules.kb import service
from app.modules.kb.schemas import DocumentCreate, DocumentUpdate, KBCreate, KBUpdate

router = APIRouter(prefix="/kb", tags=["kb"])


@router.get("/kbs")
async def list_kbs(actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.list_kbs(db, actor)


@router.post("/kbs")
async def create_kb(
    payload: KBCreate,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await service.create_kb(db, actor, payload)


@router.get("/kbs/{kb_id}")
async def get_kb(
    kb_id: str,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await service.get_kb(db, actor, kb_id)


@router.patch("/kbs/{kb_id}")
async def update_kb(
    kb_id: str,
    payload: KBUpdate,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await service.update_kb(db, actor, kb_id, payload)


@router.delete("/kbs/{kb_id}")
async def delete_kb(
    kb_id: str,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await service.delete_kb(db, actor, kb_id)


@router.post("/kbs/{kb_id}/documents")
async def add_document(
    kb_id: str,
    payload: DocumentCreate,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await service.add_document(db, actor, kb_id, payload)


@router.post("/kbs/{kb_id}/upload")
async def upload_document(
    kb_id: str,
    file: UploadFile = File(...),
    ai_index: bool = Form(default=True),
    allow_external_model: bool = Form(default=False),
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await service.upload_document(db, actor, kb_id, file, ai_index=ai_index, allow_external_model=allow_external_model)


@router.post("/kbs/{kb_id}/upload-batch")
async def upload_documents(
    kb_id: str,
    files: list[UploadFile] = File(...),
    ai_index: bool = Form(default=True),
    allow_external_model: bool = Form(default=False),
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    if len(files) > 10:
        raise AppError("validation_error", "一次最多上传 10 个文档", 422)
    items = []
    for file in files:
        items.append(await service.upload_document(db, actor, kb_id, file, ai_index=ai_index, allow_external_model=allow_external_model))
    return {"items": items}


@router.get("/documents/{doc_id}/file")
async def get_document_file(doc_id: str, t: str = Query(default=""), db: AsyncSession = Depends(get_db)) -> FileResponse:
    if not t:
        raise AppError("unauthorized", "缺少文档访问令牌", 401)
    try:
        payload = decode_access_token(t, audience=FILE_TOKEN_AUDIENCE)
    except jwt.PyJWTError as exc:
        raise AppError("unauthorized", "文档令牌无效或已过期", 401) from exc
    actor = await build_actor(db, payload["sub"])
    if actor is None:
        raise AppError("unauthorized", "文档访问者不存在或已停用", 401)
    if int(payload.get("sv", 0)) != actor.session_version:
        raise AppError("unauthorized", "文档令牌已失效，请重新打开文件", 401)
    path, doc = await service.get_document_file(db, actor, doc_id)
    return FileResponse(path, media_type=doc.content_type, filename=doc.filename, content_disposition_type="inline")


@router.get("/documents/{doc_id}")
async def get_document(
    doc_id: str,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await service.get_document(db, actor, doc_id)


@router.patch("/documents/{doc_id}")
async def update_document(
    doc_id: str,
    payload: DocumentUpdate,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await service.update_document(db, actor, doc_id, payload)


@router.delete("/documents/{doc_id}")
async def delete_document(
    doc_id: str,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await service.delete_document(db, actor, doc_id)


@router.get("/search")
async def search(
    q: str = Query(min_length=1),
    kb_id: str | None = Query(default=None),
    limit: int = Query(default=8, ge=1, le=50),
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await service.search(db, actor, q, kb_id=kb_id, limit=limit)
