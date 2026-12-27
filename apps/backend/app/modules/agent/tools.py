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
    ToolSpec(name="agent_recall_memory", title="检索个人记忆", description="按当前问题检索当前用户的个人记忆，不返回其他用户内容。", permission="agent.chat", approval="auto", risk="low", parameters={"type": "object", "properties": {"query": {"type": "string"}, "session_id": {"type": "string"}}}, handler=_recall),
    ToolSpec(name="agent_remember_fact", title="记住个人偏好", description="保存用户明确要求记住的偏好或资料（需审批，敏感信息拒绝保存）。", permission="agent.chat", approval="approve", risk="medium", parameters={"type": "object", "properties": {"content": {"type": "string"}, "session_id": {"type": "string"}}, "required": ["content"]}, handler=_remember),
    ToolSpec(name="agent_forget_fact", title="遗忘一条记忆", description="删除当前用户的一条长期记忆（需审批）。", permission="agent.chat", approval="approve", risk="medium", parameters={"type": "object", "properties": {"memory_id": {"type": "string"}}, "required": ["memory_id"]}, handler=_forget),
)
