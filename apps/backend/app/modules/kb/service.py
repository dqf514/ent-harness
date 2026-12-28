from __future__ import annotations

import asyncio
from pathlib import Path

from fastapi import UploadFile
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.actor import Actor
from app.core.config import settings
from app.core.document_parser import extract_document
from app.core.errors import AppError, Forbidden
from app.core.security import create_file_token
from app.modules.kb.models import Chunk, Document, KnowledgeBase
from app.modules.kb.schemas import DocumentCreate, DocumentUpdate, KBCreate, KBUpdate

CHUNK_SIZE = 512
CHUNK_OVERLAP = 64
IMAGE_EXTENSIONS = (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif", ".tif", ".tiff")
GENERIC_IMAGE_WORDS = {"照片", "图片", "图像", "相片", "截图", "相片集", "picture", "photo", "photos", "image", "images"}


def _require(actor: Actor, level: str = "read") -> None:
    if not actor.can("kb.knowledge", level):
        raise Forbidden("kb.knowledge")


def _kb_visible(actor: Actor, kb: KnowledgeBase) -> bool:
    if kb.visibility == "owner" or kb.is_private:
        return kb.owner_id == actor.user_id
    return actor.is_system_admin or kb.owner_id == actor.user_id or kb.visibility == "team"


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
        "visibility": kb.visibility,
        "allow_external_model": kb.allow_external_model,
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


async def list_kbs(db: AsyncSession, actor: Actor, model_egress: str = "local") -> dict:
    _require(actor)
    stmt = (
        select(KnowledgeBase, func.count(Document.id))
        .outerjoin(Document, Document.kb_id == KnowledgeBase.id)
        .group_by(KnowledgeBase.id)
    )
    if not actor.is_system_admin:
        stmt = stmt.where(or_(KnowledgeBase.is_private.is_(False), KnowledgeBase.owner_id == actor.user_id))
    rows = (await db.execute(stmt.order_by(KnowledgeBase.created_at.desc()))).all()
    return {"items": [_kb_out(kb, int(count or 0)) for kb, count in rows if _kb_visible(actor, kb) and (model_egress != "external" or kb.allow_external_model)]}


async def create_kb(db: AsyncSession, actor: Actor, payload: KBCreate) -> dict:
    _require(actor, "edit")
    kb = KnowledgeBase(
        name=payload.name.strip(),
        description=payload.description,
        owner_id=actor.user_id,
        is_private=payload.is_private or payload.visibility == "owner",
        visibility=payload.visibility if payload.visibility in ("owner", "team") else "team",
        allow_external_model=payload.allow_external_model,
    )
    db.add(kb)
    await db.commit()
    await db.refresh(kb)
    return _kb_out(kb)


async def update_kb(db: AsyncSession, actor: Actor, kb_id: str, payload: KBUpdate) -> dict:
    _require(actor, "edit")
    kb = _ensure_kb_view(actor, await db.get(KnowledgeBase, kb_id))
    if kb.owner_id != actor.user_id and not actor.can("kb.knowledge", "owner"):
        raise AppError("forbidden", "只有知识库创建者或知识库管理者可以编辑", 403)
    data = payload.model_dump(exclude_unset=True)
    if data.get("visibility") not in (None, "owner", "team"):
        raise AppError("validation_error", "知识库可见范围无效", 422)
    before = {"name": kb.name, "visibility": kb.visibility, "allow_external_model": kb.allow_external_model}
    for field, value in data.items():
        setattr(kb, field, value.strip() if field == "name" and isinstance(value, str) else value)
    if "visibility" in data:
        kb.is_private = kb.visibility == "owner"
    from app.modules.platform.audit import record_audit

    await record_audit(db, actor, "kb.update", "kb", kb.id, kb.name, before=before, after={"name": kb.name, "visibility": kb.visibility, "allow_external_model": kb.allow_external_model, "changed_fields": sorted(data)})
    await db.commit()
    await db.refresh(kb)
    return _kb_out(kb)


def is_image_document(doc: Document) -> bool:
    return (doc.content_type or "").startswith("image/") or Path(doc.filename or doc.title or "").suffix.lower() in IMAGE_EXTENSIONS


def is_image_document_row(doc: dict) -> bool:
    return (doc.get("content_type") or "").startswith("image/") or Path(doc.get("filename") or doc.get("title") or "").suffix.lower() in IMAGE_EXTENSIONS


def _query_tokens(query: str) -> list[str]:
    import re

    cleaned = re.sub(
        r"(知识库|帮我|帮忙|麻烦|有些|一些|找找看|找找|找一下|帮我找|找出来|上传了|上传的|分析一下|分析|看看|看看看|一下|哪些|哪张|几张|里面的|里面的|照片|图片|图像|相片|截图|资料|文件|里|中|的|了|请|啥的|什么)",
        " ",
        query.lower(),
    )
    tokens: list[str] = []
    for part in re.split(r"[^0-9a-zA-Z一-鿿]+", cleaned):
        if len(part) >= 2 and part not in GENERIC_IMAGE_WORDS:
            tokens.append(part)
    return tokens[:8]


async def find_image_documents(
    db: AsyncSession,
    actor: Actor,
    *,
    query: str = "",
    limit: int = 4,
    model_egress: str = "local",
    kb_id: str | None = None,
    doc_ids: list[str] | None = None,
    require_ai_index: bool = True,
) -> list[dict]:
    """检索当前用户可读、允许 AI 使用的图片文档；无文字分块也能按标题/文件名检索或按最近照片列出。"""
    if not actor.can("kb.knowledge", "read"):
        return []
    image_clauses = [Document.content_type.ilike("image/%")] + [func.lower(Document.filename).like(f"%{ext}") for ext in IMAGE_EXTENSIONS]
    stmt = (
        select(Document, KnowledgeBase)
        .join(KnowledgeBase, KnowledgeBase.id == Document.kb_id)
        .where(or_(*image_clauses), Document.status.in_(["ready", "partial"]))
        .order_by(Document.created_at.desc())
        .limit(300)
    )
    if require_ai_index:
        stmt = stmt.where(Document.ai_index.is_(True))
    if kb_id:
        stmt = stmt.where(Document.kb_id == kb_id)
    if doc_ids:
        if not doc_ids:
            return []
        stmt = stmt.where(Document.id.in_(doc_ids))
    rows = (await db.execute(stmt)).all()

    tokens = _query_tokens(query)
    scored: list[tuple[float, Document, KnowledgeBase]] = []
    for doc, kb in rows:
        if not _kb_visible(actor, kb):
            continue
        if model_egress == "external" and (not kb.allow_external_model or not doc.allow_external_model):
            continue
        hay_name = f"{doc.filename} {doc.title}".lower()
        hay_all = f"{hay_name} {doc.summary or ''} {doc.text_content[:400]}".lower()
        score = 0.0
        for token in tokens:
            if token in hay_name:
                score += 5
            elif token in hay_all:
                score += 2
            elif len(token) > 2:
                # 中文长片段未整段命中时，用二字片段部分命中避免把文件全滤掉
                bigrams = {token[i:i + 2] for i in range(len(token) - 1)}
                hits = sum(1 for gram in bigrams if gram in hay_name)
                score += min(hits, 2) * 1.2
        if tokens and score <= 0:
            continue
        scored.append((score, doc, kb))
    scored.sort(key=lambda item: (-item[0], item[1].created_at.timestamp() if item[1].created_at else 0))
    return [
        {
            "document_id": doc.id, "document_title": doc.title, "filename": doc.filename,
            "content_type": doc.content_type, "size": doc.size, "is_image": True, "kind": "image",
            "kb_id": kb.id, "kb_name": kb.name, "created_at": doc.created_at.isoformat() if doc.created_at else None,
            "snippet": (doc.summary or doc.text_content[:200] or f"知识库照片《{doc.title or doc.filename}》，可查看原图进行图像分析"),
            "allow_external_model": bool(doc.allow_external_model and kb.allow_external_model),
        }
        for _score, doc, kb in scored[:max(1, min(limit, 20))]
    ]


def _document_out(doc: Document, actor: Actor) -> dict:
    return {
        "id": doc.id, "title": doc.title, "filename": doc.filename,
        "content_type": doc.content_type, "size": doc.size, "status": doc.status,
        "error": doc.error, "extraction_method": doc.extraction_method, "page_count": doc.page_count,
        "ai_index": doc.ai_index, "allow_external_model": doc.allow_external_model,
        "owner_id": doc.owner_id, "created_at": doc.created_at.isoformat() if doc.created_at else None,
        "source_attachment_id": doc.source_attachment_id, "source_metadata": doc.source_metadata or {},
        "url": f"{settings.api_prefix}/kb/documents/{doc.id}/file?t={create_file_token(actor.user_id, session_version=actor.session_version)}" if doc.storage_path else "",
    }


async def get_kb(db: AsyncSession, actor: Actor, kb_id: str) -> dict:
    _require(actor)
    kb = _ensure_kb_view(actor, await db.get(KnowledgeBase, kb_id))
    docs = (
        await db.execute(select(Document).where(Document.kb_id == kb_id).order_by(Document.created_at.desc()))
    ).scalars().all()
    return {
        "kb": _kb_out(kb, len(docs)),
        "documents": [_document_out(doc, actor) for doc in docs],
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
    from app.modules.platform.audit import record_audit

    await record_audit(db, actor, "kb.delete", "kb", kb.id, kb.name, before={"document_count": len(docs), "visibility": kb.visibility})
    await db.commit()
    for doc in docs:
        if doc.storage_path:
            try:
                Path(doc.storage_path).unlink(missing_ok=True)
            except OSError:
                pass
    return {"deleted": True}


async def upload_document(db: AsyncSession, actor: Actor, kb_id: str, file: UploadFile, *, ai_index: bool = True, allow_external_model: bool = False) -> dict:
    _require(actor, "edit")
    _ensure_kb_view(actor, await db.get(KnowledgeBase, kb_id))
    original = Path(file.filename or "document").name[:300]
    raw = await file.read()
    if not raw:
        raise AppError("validation_error", "不能上传空文件", 422)
    if len(raw) > 50 * 1024 * 1024:
        raise AppError("file_too_large", "单个文档不能超过 50MB", 413)
    doc = Document(
        kb_id=kb_id, title=original, filename=original, content_type=file.content_type or "application/octet-stream",
        size=len(raw), status="pending", owner_id=actor.user_id,
        ai_index=ai_index, allow_external_model=allow_external_model,
    )
    db.add(doc)
    await db.flush()
    root = Path(settings.upload_dir) / "kb" / kb_id / doc.id
    root.mkdir(parents=True, exist_ok=True)
    target = root / original
    target.write_bytes(raw)
    doc.storage_path = str(target)
    extracted = await asyncio.to_thread(extract_document, target, original)
    doc.text_content = extracted.text
    doc.status = extracted.status
    doc.error = extracted.message
    doc.extraction_method = extracted.method
    doc.page_count = extracted.page_count
    doc.summary = extracted.text[:160] if extracted.text else extracted.message
    if ai_index and extracted.text:
        for idx, piece in enumerate(split_chunks(extracted.text)):
            db.add(Chunk(document_id=doc.id, idx=idx, content=piece))
    from app.modules.platform.audit import record_audit

    await record_audit(db, actor, "kb.document.upload", "kb_document", doc.id, doc.title, after={"kb_id": kb_id, "size": doc.size, "status": doc.status, "extraction_method": doc.extraction_method, "ai_index": ai_index, "allow_external_model": allow_external_model})
    await db.commit()
    return _document_out(doc, actor)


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
        ai_index=payload.ai_index,
        allow_external_model=payload.allow_external_model,
        owner_id=actor.user_id,
    )
    db.add(doc)
    await db.flush()
    if payload.ai_index:
        for idx, piece in enumerate(split_chunks(text)):
            db.add(Chunk(document_id=doc.id, idx=idx, content=piece))
    from app.modules.platform.audit import record_audit

    await record_audit(db, actor, "kb.document.create", "kb_document", doc.id, doc.title, after={"kb_id": kb_id, "size": doc.size, "content_type": doc.content_type})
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


async def get_document(db: AsyncSession, actor: Actor, doc_id: str, model_egress: str = "local") -> dict:
    _require(actor)
    doc = await db.get(Document, doc_id)
    if doc is None:
        raise AppError("not_found", "文档不存在", 404)
    kb = _ensure_kb_view(actor, await db.get(KnowledgeBase, doc.kb_id))
    if model_egress == "external" and (not kb.allow_external_model or not doc.allow_external_model):
        raise AppError("forbidden", "该文档禁止提供给外部模型", 403)
    del kb
    return {
        **_document_out(doc, actor),
        "kb_id": doc.kb_id,
        "text_content": doc.text_content,
        "summary": doc.summary,
    }


async def get_document_file(db: AsyncSession, actor: Actor, doc_id: str) -> tuple[Path, Document]:
    _require(actor)
    doc = await db.get(Document, doc_id)
    if doc is None:
        raise AppError("not_found", "文档不存在", 404)
    _ensure_kb_view(actor, await db.get(KnowledgeBase, doc.kb_id))
    path = Path(doc.storage_path).resolve()
    root = (Path(settings.upload_dir) / "kb").resolve()
    if not doc.storage_path or root not in path.parents or not path.is_file():
        raise AppError("not_found", "原始文档不存在", 404)
    return path, doc


async def update_document(db: AsyncSession, actor: Actor, doc_id: str, payload: DocumentUpdate) -> dict:
    _require(actor, "edit")
    doc = await db.get(Document, doc_id)
    if doc is None:
        raise AppError("not_found", "文档不存在", 404)
    kb = _ensure_kb_view(actor, await db.get(KnowledgeBase, doc.kb_id))
    if doc.owner_id != actor.user_id and kb.owner_id != actor.user_id and not actor.can("kb.knowledge", "owner"):
        raise AppError("forbidden", "只有文档上传者或知识库管理者可以编辑", 403)
    data = payload.model_dump(exclude_unset=True)
    if "content" in data and doc.storage_path:
        raise AppError("original_document_locked", "上传的原始文档不能直接改写，请重新上传新版本；标题和 AI 策略仍可编辑", 409)
    before = {"title": doc.title, "ai_index": doc.ai_index, "allow_external_model": doc.allow_external_model}
    if "title" in data:
        doc.title = data["title"].strip()
    if "content" in data:
        text = data["content"].strip()
        doc.text_content = text
        doc.summary = text[:160]
        doc.size = len(text.encode("utf-8"))
        doc.status = "ready"
        doc.error = ""
    if "ai_index" in data:
        doc.ai_index = data["ai_index"]
    if "allow_external_model" in data:
        doc.allow_external_model = data["allow_external_model"]
    if "content" in data or "ai_index" in data:
        chunks = (await db.execute(select(Chunk).where(Chunk.document_id == doc.id))).scalars().all()
        for chunk in chunks:
            await db.delete(chunk)
        if doc.ai_index and doc.text_content:
            await db.flush()
            for idx, piece in enumerate(split_chunks(doc.text_content)):
                db.add(Chunk(document_id=doc.id, idx=idx, content=piece))
    from app.modules.platform.audit import record_audit

    await record_audit(db, actor, "kb.document.update", "kb_document", doc.id, doc.title, before=before, after={"title": doc.title, "ai_index": doc.ai_index, "allow_external_model": doc.allow_external_model, "changed_fields": sorted(data)})
    await db.commit()
    await db.refresh(doc)
    return _document_out(doc, actor)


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
    from app.modules.platform.audit import record_audit

    await record_audit(db, actor, "kb.document.delete", "kb_document", doc.id, doc.title, before={"kb_id": doc.kb_id, "size": doc.size})
    await db.commit()
    if doc.storage_path:
        try:
            Path(doc.storage_path).unlink(missing_ok=True)
        except OSError:
            pass
    return {"deleted": True}


async def search(db: AsyncSession, actor: Actor, q: str, kb_id: str | None = None, limit: int = 8, model_egress: str = "local") -> dict:
    _require(actor)
    keyword = q.strip()
    if not keyword:
        return {"items": []}
    stmt = (
        select(Chunk, Document, KnowledgeBase)
        .join(Document, Document.id == Chunk.document_id)
        .join(KnowledgeBase, KnowledgeBase.id == Document.kb_id)
        .where(Chunk.content.ilike(f"%{keyword}%"), Document.ai_index.is_(True))
    )
    if kb_id:
        stmt = stmt.where(Document.kb_id == kb_id)
    rows = (await db.execute(stmt.order_by(Document.created_at.desc()).limit(100))).all()
    items = []
    lowered = keyword.lower()
    for chunk, doc, kb in rows:
        if not _kb_visible(actor, kb):
            continue
        if model_egress == "external" and (not kb.allow_external_model or not doc.allow_external_model):
            continue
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
    for item in items:
        item.setdefault("is_image", False)
        item.setdefault("kind", "text")
    image_matches = await find_image_documents(db, actor, query=keyword, limit=max(limit, 6), model_egress=model_egress)
    existing_doc_ids = {item["document_id"] for item in items}
    for image in image_matches:
        if image["document_id"] in existing_doc_ids:
            for item in items:
                if item["document_id"] == image["document_id"]:
                    item["is_image"] = True
                    item["kind"] = "image"
                    item["filename"] = image["filename"]
                    item["content_type"] = image["content_type"]
                    break
        else:
            items.append({**image, "chunk_id": "", "hits": 3})
    if not kb_id or kb_id == "attachments":
        from app.modules.attachments.service import search_attachment_chunks

        items.extend(await search_attachment_chunks(db, actor, keyword, limit=limit, model_egress=model_egress))
    items.sort(key=lambda x: (1 if x.get("is_image") else 0, x.get("hits", 1)), reverse=True)
    return {"items": items[:max(limit, min(len(image_matches), 6))], "query": keyword}
