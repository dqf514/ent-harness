from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.actor import Actor
from app.core.db import get_db
from app.modules.iam.deps import get_actor
from app.modules.kb import service
from app.modules.kb.schemas import DocumentCreate, KBCreate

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


@router.get("/documents/{doc_id}")
async def get_document(
    doc_id: str,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await service.get_document(db, actor, doc_id)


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
