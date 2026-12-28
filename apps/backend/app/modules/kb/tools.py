from __future__ import annotations


from app.core.actor import Actor
from app.core.db import session_scope
from app.core.tools import ToolSpec
from app.modules.kb import service
from app.modules.kb.schemas import DocumentCreate


async def _kb_search(actor: Actor, args: dict) -> dict:
    async with session_scope() as db:
        model_egress = str(args.get("_model_egress") or "local")
        if str(args.get("kind") or "") == "image":
            items = await service.find_image_documents(
                db, actor, query=str(args.get("query") or ""), limit=int(args.get("limit") or 6), model_egress=model_egress,
                kb_id=str(args.get("kb_id")) if args.get("kb_id") else None,
            )
            return {"items": items, "count": len(items), "note": "这些是知识库图片文件。用户询问照片内容时，系统会把当前可访问的照片原图一并交给视觉模型。"}
        return await service.search(
            db,
            actor,
            str(args.get("query") or ""),
            kb_id=args.get("kb_id"),
            limit=int(args.get("limit") or 5),
            model_egress=model_egress,
        )


async def _kb_list(actor: Actor, _args: dict) -> dict:
    async with session_scope() as db:
        return await service.list_kbs(db, actor, model_egress=str(_args.get("_model_egress") or "local"))


async def _kb_read_doc(actor: Actor, args: dict) -> dict:
    async with session_scope() as db:
        doc = await service.get_document(db, actor, str(args.get("document_id") or ""), model_egress=str(args.get("_model_egress") or "local"))
        is_image = service.is_image_document_row(doc)
        return {
            "id": doc["id"],
            "title": doc["title"],
            "is_image": is_image,
            "text": doc["text_content"][: int(args.get("max_chars") or 8000)],
            "note": "这是知识库照片/图片；图片原图会在用户询问照片分析时作为视觉输入提供，不要把空文字当成文件不存在。" if is_image else "",
        }


async def _kb_search_for_acl_check_dummy():  # pragma: no cover
    return None


async def _kb_add_doc(actor: Actor, args: dict) -> dict:
    async with session_scope() as db:
        return await service.add_document(db, actor, str(args.get("kb_id") or ""), DocumentCreate(
            title=str(args.get("title") or ""), content=str(args.get("content") or ""),
            content_type=str(args.get("content_type") or "text/markdown"),
        ))


TOOLS = (
    ToolSpec(
        name="kb_search",
        title="检索知识库",
        description="检索当前用户可读的知识库文本片段与照片/图片资料；kind=image 可按标题/文件名找照片或列出最近照片。用户问知识库照片内容时系统会自动附上可访问的照片原图。",
        permission="kb.knowledge",
        approval="auto",
        risk="low",
        parameters={
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "kb_id": {"type": "string"},
                "limit": {"type": "integer", "default": 6},
                "kind": {"type": "string", "enum": ["all", "image"], "description": "image 只查照片/图片文件"},
            },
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
    ToolSpec(
        name="kb_add_document",
        title="保存研究文档到知识库",
        description="将研究、分析或管理报告保存为可检索的知识库文档（写操作需审批）。",
        permission="kb.knowledge",
        approval="approve",
        risk="medium",
        parameters={
            "type": "object",
            "properties": {
                "kb_id": {"type": "string"},
                "title": {"type": "string"},
                "content": {"type": "string", "description": "Markdown 研究正文及引用来源"},
            },
            "required": ["kb_id", "title", "content"],
        },
        handler=_kb_add_doc,
    ),
)
