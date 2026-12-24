from __future__ import annotations

from sqlalchemy import select

from app.core.actor import Actor
from app.core.db import session_scope
from app.core.tools import ToolSpec
from app.modules.kb import service
from app.modules.kb.models import Document, KnowledgeBase


async def _kb_search(actor: Actor, args: dict) -> dict:
    async with session_scope() as db:
        return await service.search(
            db,
            actor,
            str(args.get("query") or ""),
            kb_id=args.get("kb_id"),
            limit=int(args.get("limit") or 5),
        )


async def _kb_list(actor: Actor, _args: dict) -> dict:
    async with session_scope() as db:
        return await service.list_kbs(db, actor)


async def _kb_read_doc(actor: Actor, args: dict) -> dict:
    async with session_scope() as db:
        doc = await service.get_document(db, actor, str(args.get("document_id") or ""))
        return {
            "id": doc["id"],
            "title": doc["title"],
            "text": doc["text_content"][: int(args.get("max_chars") or 8000)],
        }


async def _kb_search_for_acl_check_dummy():  # pragma: no cover
    return None


TOOLS = (
    ToolSpec(
        name="kb_search",
        title="检索知识库",
        description="按关键词检索当前用户可读的知识库切片，返回文档标题与片段。",
        permission="kb.knowledge",
        approval="auto",
        risk="low",
        parameters={
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "kb_id": {"type": "string"},
                "limit": {"type": "integer", "default": 5},
            },
            "required": ["query"],
        },
        handler=_kb_search,
    ),
    ToolSpec(
        name="kb_list",
        title="列出知识库",
        description="列出当前用户可见的知识库及其文档数量。",
        permission="kb.knowledge",
        approval="auto",
        risk="low",
        handler=_kb_list,
    ),
    ToolSpec(
        name="kb_read_doc",
        title="读取文档正文",
        description="按文档 ID 读取当前用户可读的文档正文（截断）。",
        permission="kb.knowledge",
        approval="auto",
        risk="low",
        parameters={
            "type": "object",
            "properties": {
                "document_id": {"type": "string"},
                "max_chars": {"type": "integer", "default": 8000},
            },
            "required": ["document_id"],
        },
        handler=_kb_read_doc,
    ),
)
