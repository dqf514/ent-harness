"""聊天文档自动进入当前用户私密的“来自消息”知识库。"""
from __future__ import annotations

import asyncio
import shutil
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.actor import Actor
from app.core.attachments import Attachment
from app.core.config import settings
from app.core.document_parser import extract_document
from app.core.utils import utcnow
from app.modules.kb.models import Chunk, Document, KnowledgeBase
from app.modules.kb.service import split_chunks
from app.modules.platform.audit import record_audit


async def _message_kb(db: AsyncSession, actor: Actor) -> KnowledgeBase:
    kb = (await db.execute(select(KnowledgeBase).where(KnowledgeBase.owner_id == actor.user_id, KnowledgeBase.name == "来自消息"))).scalar_one_or_none()
    if kb is None:
        kb = KnowledgeBase(
            name="来自消息", description="AI 对话和内部聊天中发送的文档，仅本人可见。",
            owner_id=actor.user_id, is_private=True, visibility="owner", allow_external_model=False,
        )
        db.add(kb)
        await db.flush()
    return kb


def _metadata(actor: Actor, source: dict) -> dict:
    return {
        **source,
        "sender_id": actor.user_id,
        "sender_name": actor.display_name,
        "uploaded_at": utcnow().isoformat(),
    }


async def _ingest(
    db: AsyncSession, actor: Actor, *, source_path: Path, original_name: str, content_type: str,
    source_attachment_id: str, source_metadata: dict,
    text: str = "", parse_status: str = "", parse_message: str = "", extraction_method: str = "",
) -> str:
    existing = (await db.execute(select(Document).where(Document.source_attachment_id == source_attachment_id, Document.owner_id == actor.user_id))).scalar_one_or_none()
    if existing:
        return existing.id
    source = source_path.resolve()
    upload_root = Path(settings.upload_dir).resolve()
    if upload_root not in source.parents or not source.is_file():
        raise ValueError("聊天文档来源不在受控上传目录中")
    if source.stat().st_size > 50 * 1024 * 1024:
        raise ValueError("聊天文档超过知识库入库限制")
    if not text and not parse_status:
        extracted = await asyncio.to_thread(extract_document, source, original_name)
        text, parse_status, parse_message, extraction_method = extracted.text, extracted.status, extracted.message, extracted.method
    kb = await _message_kb(db, actor)
    safe_name = Path(original_name.replace("\\", "/")).name[:300] or "document"
    doc = Document(
        kb_id=kb.id, title=safe_name, filename=safe_name, content_type=content_type,
        size=source.stat().st_size, status=parse_status or "ready", text_content=text,
        summary=text[:160] if text else parse_message, error=parse_message,
        extraction_method=extraction_method or "text", ai_index=bool(text), allow_external_model=False,
        owner_id=actor.user_id, source_attachment_id=source_attachment_id, source_metadata=source_metadata,
    )
    db.add(doc)
    await db.flush()
    directory = Path(settings.upload_dir) / "kb" / kb.id / doc.id
    directory.mkdir(parents=True, exist_ok=True)
    await asyncio.to_thread(shutil.copy2, source, directory / safe_name)
    doc.storage_path = str(directory / safe_name)
    if doc.ai_index:
        for index, piece in enumerate(split_chunks(text)):
            db.add(Chunk(document_id=doc.id, idx=index, content=piece))
    await record_audit(db, actor, "kb.document.chat_ingest", "kb_document", doc.id, doc.title, after={"kb_id": kb.id, "source_attachment_id": source_attachment_id, "source_metadata": source_metadata})
    await db.commit()
    return doc.id


async def ingest_agent_attachment(db: AsyncSession, actor: Actor, row: Attachment, conversation_title: str) -> str:
    return await _ingest(
        db, actor, source_path=Path(row.stored_path), original_name=row.original_name, content_type=row.content_type,
        source_attachment_id=row.id,
        source_metadata=_metadata(actor, {"source_kind": "agent_conversation", "conversation_id": row.resource_id, "conversation_title": conversation_title}),
        text=row.text_content, parse_status=row.parse_status, parse_message=row.parse_message, extraction_method=row.extraction_method,
    )


async def ingest_chat_file(db: AsyncSession, actor: Actor, *, stored_name: str, original_name: str, content_type: str, conversation_id: str, conversation_title: str, message_id: str) -> str:
    source = Path(settings.upload_dir) / "chat" / Path(stored_name).name
    return await _ingest(
        db, actor, source_path=source, original_name=original_name, content_type=content_type,
        source_attachment_id=f"chat-{message_id}-{stored_name}",
        source_metadata=_metadata(actor, {"source_kind": "chat_message", "conversation_id": conversation_id, "conversation_title": conversation_title, "message_id": message_id}),
    )
