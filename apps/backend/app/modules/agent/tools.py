from __future__ import annotations

from app.core.actor import Actor
from app.core.config import settings
from app.core.db import session_scope
from app.core.tools import ToolSpec
from app.modules.agent.memory import build_memory_context, delete_fact, save_fact
from app.modules.agent.mutations import WORKSPACE_MUTATE_TOOL, mutation_manifest
from app.modules.agent.web_search import handle_web_search


async def _recall(actor: Actor, args: dict) -> dict:
    async with session_scope() as db:
        context = await build_memory_context(db, actor, str(args.get("session_id") or ""), str(args.get("query") or ""))
        return {"context": context, "privacy": "仅当前用户个人记忆"}


async def _remember(actor: Actor, args: dict) -> dict:
    async with session_scope() as db:
        result = await save_fact(db, actor, str(args.get("content") or ""), kind="preference", pinned=True, importance=0.9, source_session_id=str(args.get("session_id") or "") or None)
        await db.commit()
        return result


async def _forget(actor: Actor, args: dict) -> dict:
    async with session_scope() as db:
        return await delete_fact(db, actor, str(args.get("memory_id") or ""))


async def _contacts(actor: Actor, _args: dict) -> dict:
    from app.modules.iam.profile_service import list_emergency_contacts

    async with session_scope() as db:
        return await list_emergency_contacts(db, actor)


async def _mutation_catalog(_actor: Actor, _args: dict) -> dict:
    return {"items": mutation_manifest()}


async def _chat_attachment_read(actor: Actor, args: dict) -> dict:
    """读取当前用户本人在 AI 会话中上传的附件原文：支持页码范围、字符偏移或关键词定位。"""
    from app.core.attachments import Attachment
    from app.core.errors import AppError

    async with session_scope() as db:
        row = await db.get(Attachment, str(args.get("attachment_id") or ""))
        if row is None or row.resource_type != "agent_conversation" or row.uploaded_by != actor.user_id or row.visibility != "owner":
            raise AppError("forbidden", "只能读取本人在当前企业 AI 会话中上传的附件", 403)
        conv_id = str(args.get("_conversation_id") or "")
        if conv_id and row.resource_id != conv_id:
            raise AppError("forbidden", "该附件属于其他会话，不能跨会话读取", 403)
        model_egress = str(args.get("_model_egress") or "local")
        if model_egress == "external" and not row.allow_external_model:
            raise AppError("attachment_egress_denied", f"附件 {row.original_name} 未允许发送给外部模型", 403)
        text = row.text_content or ""
        max_chars = max(1000, min(32_000, int(args.get("max_chars") or 24_000)))
        start_page = args.get("start_page")
        end_page = args.get("end_page")
        query = str(args.get("query") or "").strip()
        from app.modules.agent.conversation_service import _page_blocks

        blocks, has_pages = _page_blocks(text)
        if query:
            terms = [term.lower() for term in query.replace("，", " ").split() if term]
            if not terms:
                terms = [query.lower()]
            matched = []
            for b_start, b_end, content in blocks:
                low = content.lower()
                score = sum(low.count(term) for term in terms)
                if score:
                    matched.append((score, b_start, b_end, content))
            matched.sort(key=lambda item: -item[0])
            selected = sorted(matched[:8], key=lambda item: item[1])
            body = "\n\n".join(item[3] for item in selected)[:max_chars]
            return {
                "attachment_id": row.id, "name": row.original_name, "total_chars": len(text),
                "total_pages": max((item[1] for item in blocks), default=0) if has_pages else None,
                "mode": "keyword", "query": query, "matches": len(selected), "text": body,
            }
        if has_pages and (start_page is not None or end_page is not None):
            sp = max(1, int(start_page or 1))
            ep = min(sp + 29, int(end_page)) if end_page is not None else min(sp + 11, max(item[1] for item in blocks))
            selected = [b for b in blocks if b[1] >= sp and b[0] <= ep]
            body = "\n".join(item[2] for item in selected)
            truncated = len(body) > max_chars
            body = body[:max_chars]
            import re

            last_page = max((item[1] for item in blocks), default=sp)
            covered_pages = sorted({int(n) for n in re.findall(r"\[第 (\d+) 页\]", body)})
            next_page = (max(covered_pages) + 1) if covered_pages and max(covered_pages) < min(ep, last_page) else None
            return {
                "attachment_id": row.id, "name": row.original_name, "total_chars": len(text),
                "total_pages": last_page, "mode": "pages", "start_page": sp, "end_page": min(ep, last_page),
                "covered_pages": covered_pages, "next_start_page": next_page if (next_page is not None and next_page <= last_page) else None,
                "truncated_by_char_limit": truncated, "text": body,
            }
        offset = max(0, int(args.get("offset") or 0))
        piece = text[offset:offset + max_chars]
        next_offset = offset + len(piece)
        return {
            "attachment_id": row.id, "name": row.original_name, "total_chars": len(text),
            "mode": "offset", "offset": offset, "next_offset": next_offset if next_offset < len(text) else None,
            "has_more": next_offset < len(text), "text": piece,
        }


PUBLIC_WEB_TOOLS = () if settings.deepseek_api_key else (
    ToolSpec(
        name="web_search", title="联网搜索公开网页", description="搜索最新公开资料并返回标题、URL、摘要和可取得的发布日期。无需用户提供网址；查询中禁止包含密码、Token、内部敏感数据或私密邮件内容。",
        permission="agent.chat", approval="auto", risk="low", module="web", operation="read",
        parameters={"type": "object", "properties": {"query": {"type": "string", "description": "公开搜索关键词"}, "limit": {"type": "integer", "default": 6}}, "required": ["query"]},
        handler=handle_web_search,
    ),
)


TOOLS = (
    *PUBLIC_WEB_TOOLS,
    ToolSpec(name="profile_list_emergency_contacts", title="查询本人紧急联系人", description="只查询当前用户自己的紧急联系人，不查询员工或他人资料。", permission="agent.chat", approval="auto", risk="low", module="profile", operation="read", handler=_contacts),
    ToolSpec(name="workspace_mutation_catalog", title="查询可授权的数据变更目录", description="列出 WorkSpace 允许 AI 请求的数据变更动作、所需权限、模块和风险。执行变更请调用 workspace_mutate。", permission="agent.chat", approval="auto", risk="low", module="workspace", operation="read", handler=_mutation_catalog),
    WORKSPACE_MUTATE_TOOL,
    ToolSpec(
        name="chat_attachment_read", title="读取会话附件原文页", description="按页码范围、字符 offset 或关键词读取当前用户在本会话上传附件的完整原文。长 PDF 在提示词里只附部分片段时，用此工具翻页读取后续页面。",
        permission="agent.chat", approval="auto", risk="low", module="agent", operation="read",
        parameters={
            "type": "object",
            "properties": {
                "attachment_id": {"type": "string", "description": "附件 ID（附件说明中的 attachment_id）"},
                "start_page": {"type": "integer", "description": "起始页码（从 1 开始，每次最多约 30 页）"},
                "end_page": {"type": "integer", "description": "结束页码（含）"},
                "offset": {"type": "integer", "description": "无页码标记时的字符偏移，默认 0"},
                "max_chars": {"type": "integer", "default": 24000},
                "query": {"type": "string", "description": "可选关键词，定位相关页片段"},
            },
            "required": ["attachment_id"],
        },
        handler=_chat_attachment_read,
    ),
    ToolSpec(name="agent_recall_memory", title="检索个人记忆", description="按当前问题检索当前用户的个人记忆，不返回其他用户内容。", permission="agent.chat", approval="auto", risk="low", parameters={"type": "object", "properties": {"query": {"type": "string"}, "session_id": {"type": "string"}}}, handler=_recall),
    ToolSpec(name="agent_remember_fact", title="记住个人偏好", description="保存用户明确要求记住的偏好或资料（需审批，敏感信息拒绝保存）。", permission="agent.chat", approval="approve", risk="medium", parameters={"type": "object", "properties": {"content": {"type": "string"}, "session_id": {"type": "string"}}, "required": ["content"]}, handler=_remember),
    ToolSpec(name="agent_forget_fact", title="遗忘一条记忆", description="删除当前用户的一条长期记忆（需审批）。", permission="agent.chat", approval="approve", risk="medium", parameters={"type": "object", "properties": {"memory_id": {"type": "string"}}, "required": ["memory_id"]}, handler=_forget),
)
