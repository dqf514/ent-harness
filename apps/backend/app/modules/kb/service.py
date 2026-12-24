from __future__ import annotations

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.actor import Actor
from app.core.errors import AppError, Forbidden
from app.modules.kb.models import Chunk, Document, KnowledgeBase
from app.modules.kb.schemas import DocumentCreate, KBCreate

CHUNK_SIZE = 512
CHUNK_OVERLAP = 64


def _require(actor: Actor, level: str = "read") -> None:
    if not actor.can("kb.knowledge", level):
        raise Forbidden("kb.knowledge")


def _kb_visible(actor: Actor, kb: KnowledgeBase) -> bool:
    if actor.is_system_admin or kb.owner_id == actor.user_id:
        return True
    return not kb.is_private


def _ensure_kb_view(actor: Actor, kb: KnowledgeBase | None) -> KnowledgeBase:
    if kb is None:
        raise AppError("not_found", "知识库不存在", 404)
    if not _kb_visible(actor, kb):
        raise AppError("forbidden", "无权访问该知识库", 403)
    return kb


def _kb_out(kb: KnowledgeBase, doc_count: int = 0) -> dict:
    return {
        "id": kb.id,
        "name": kb.name,
        "description": kb.description,
        "owner_id": kb.owner_id,
        "is_private": kb.is_private,
        "document_count": doc_count,
        "created_at": kb.created_at.isoformat() if kb.created_at else None,
    }


def split_chunks(text: str, size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP) -> list[str]:
    text = text.strip()
    if not text:
        return []
    if len(text) <= size:
        return [text]
    chunks: list[str] = []
    step = max(1, size - overlap)
    for start in range(0, len(text), step):
        piece = text[start : start + size].strip()
        if piece:
            chunks.append(piece)
        if start + size >= len(text):
            break
    return chunks


async def list_kbs(db: AsyncSession, actor: Actor) -> dict:
    _require(actor)
    stmt = (
        select(KnowledgeBase, func.count(Document.id))
        .outerjoin(Document, Document.kb_id == KnowledgeBase.id)
        .group_by(KnowledgeBase.id)
    )
    if not actor.is_system_admin:
        stmt = stmt.where(or_(KnowledgeBase.is_private.is_(False), KnowledgeBase.owner_id == actor.user_id))
    rows = (await db.execute(stmt.order_by(KnowledgeBase.created_at.desc()))).all()
    return {"items": [_kb_out(kb, int(count or 0)) for kb, count in rows]}


async def create_kb(db: AsyncSession, actor: Actor, payload: KBCreate) -> dict:
    _require(actor, "edit")
    kb = KnowledgeBase(
        name=payload.name.strip(),
        description=payload.description,
        owner_id=actor.user_id,
        is_private=payload.is_private,
    )
    db.add(kb)
    await db.commit()
    await db.refresh(kb)
    return _kb_out(kb)


async def get_kb(db: AsyncSession, actor: Actor, kb_id: str) -> dict:
    _require(actor)
    kb = _ensure_kb_view(actor, await db.get(KnowledgeBase, kb_id))
    docs = (
        await db.execute(select(Document).where(Document.kb_id == kb_id).order_by(Document.created_at.desc()))
    ).scalars().all()
    return {
        "kb": _kb_out(kb, len(docs)),
        "documents": [
            {
                "id": d.id,
                "title": d.title,
                "filename": d.filename,
                "content_type": d.content_type,
                "size": d.size,
                "status": d.status,
                "owner_id": d.owner_id,
                "created_at": d.created_at.isoformat() if d.created_at else None,
            }
            for d in docs
        ],
    }


async def delete_kb(db: AsyncSession, actor: Actor, kb_id: str) -> dict:
    _require(actor, "owner")
    kb = _ensure_kb_view(actor, await db.get(KnowledgeBase, kb_id))
    if kb.owner_id != actor.user_id and not actor.is_system_admin:
        raise AppError("forbidden", "只有创建者可以删除知识库", 403)
    docs = (await db.execute(select(Document).where(Document.kb_id == kb_id))).scalars().all()
    for doc in docs:
        chunks = (await db.execute(select(Chunk).where(Chunk.document_id == doc.id))).scalars().all()
        for chunk in chunks:
            await db.delete(chunk)
        await db.delete(doc)
    await db.delete(kb)
    await db.commit()
    return {"deleted": True}


async def add_document(db: AsyncSession, actor: Actor, kb_id: str, payload: DocumentCreate) -> dict:
    _require(actor, "edit")
    _ensure_kb_view(actor, await db.get(KnowledgeBase, kb_id))
    text = payload.content.strip()
    doc = Document(
        kb_id=kb_id,
        title=payload.title.strip(),
        filename=payload.filename,
        content_type=payload.content_type,
        size=len(text.encode("utf-8")),
        status="ready",
        text_content=text,
        summary=text[:160],
        owner_id=actor.user_id,
    )
    db.add(doc)
    await db.flush()
    for idx, piece in enumerate(split_chunks(text)):
        db.add(Chunk(document_id=doc.id, idx=idx, content=piece))
    await db.commit()
    await db.refresh(doc)
    return {
        "id": doc.id,
        "kb_id": doc.kb_id,
        "title": doc.title,
        "status": doc.status,
        "size": doc.size,
        "chunks": len(split_chunks(text)),
        "created_at": doc.created_at.isoformat() if doc.created_at else None,
    }


async def get_document(db: AsyncSession, actor: Actor, doc_id: str) -> dict:
    _require(actor)
    doc = await db.get(Document, doc_id)
    if doc is None:
        raise AppError("not_found", "文档不存在", 404)
    kb = _ensure_kb_view(actor, await db.get(KnowledgeBase, doc.kb_id))
    del kb
    return {
        "id": doc.id,
        "kb_id": doc.kb_id,
        "title": doc.title,
        "filename": doc.filename,
        "content_type": doc.content_type,
        "size": doc.size,
        "status": doc.status,
        "text_content": doc.text_content,
        "summary": doc.summary,
        "owner_id": doc.owner_id,
        "created_at": doc.created_at.isoformat() if doc.created_at else None,
    }


async def delete_document(db: AsyncSession, actor: Actor, doc_id: str) -> dict:
    _require(actor, "edit")
    doc = await db.get(Document, doc_id)
    if doc is None:
        raise AppError("not_found", "文档不存在", 404)
    _ensure_kb_view(actor, await db.get(KnowledgeBase, doc.kb_id))
    if doc.owner_id != actor.user_id and not actor.is_system_admin:
        raise AppError("forbidden", "只有上传者可以删除该文档", 403)
    chunks = (await db.execute(select(Chunk).where(Chunk.document_id == doc_id))).scalars().all()
    for chunk in chunks:
        await db.delete(chunk)
    await db.delete(doc)
    await db.commit()
    return {"deleted": True}


async def search(db: AsyncSession, actor: Actor, q: str, kb_id: str | None = None, limit: int = 8) -> dict:
    _require(actor)
    keyword = q.strip()
    if not keyword:
        return {"items": []}
    stmt = (
        select(Chunk, Document, KnowledgeBase)
        .join(Document, Document.id == Chunk.document_id)
        .join(KnowledgeBase, KnowledgeBase.id == Document.kb_id)
        .where(Chunk.content.ilike(f"%{keyword}%"))
    )
    if kb_id:
        stmt = stmt.where(Document.kb_id == kb_id)
    if not actor.is_system_admin:
        stmt = stmt.where(or_(KnowledgeBase.is_private.is_(False), KnowledgeBase.owner_id == actor.user_id))
    rows = (await db.execute(stmt.order_by(Document.created_at.desc()).limit(limit))).all()
    items = []
    lowered = keyword.lower()
    for chunk, doc, kb in rows:
        content = chunk.content
        hits = content.lower().count(lowered)
        snippet = content[:280] + ("…" if len(content) > 280 else "")
        items.append(
            {
                "chunk_id": chunk.id,
                "document_id": doc.id,
                "document_title": doc.title,
                "kb_id": kb.id,
                "kb_name": kb.name,
                "snippet": snippet,
                "hits": hits,
            }
        )
    items.sort(key=lambda x: x["hits"], reverse=True)
    return {"items": items, "query": keyword}
