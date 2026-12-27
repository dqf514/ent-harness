from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.actor import Actor
from app.core.errors import AppError, Forbidden
from app.core.utils import utcnow
from app.modules.agent.models import AgentApproval, AgentMemory, AgentSessionLink
from app.modules.iam.service import build_actor


def _approval_out(a: AgentApproval) -> dict:
    return {
        "id": a.id,
        "user_id": a.user_id,
        "conversation_id": a.conversation_id,
        "tool_name": a.tool_name,
        "title": a.title,
        "arguments": a.arguments or {},
        "summary": a.summary,
        "status": a.status,
        "result": a.result,
        "error": a.error,
        "created_at": a.created_at.isoformat() if a.created_at else None,
        "reviewed_at": a.reviewed_at.isoformat() if a.reviewed_at else None,
    }


async def create_approval(db: AsyncSession, actor: Actor, tool, args: dict, conversation_id: str = "") -> dict:
    """写工具：生成可由本人或有审批权者确认的操作单。"""
    approval = AgentApproval(
        user_id=actor.user_id,
        conversation_id=conversation_id or None,
        tool_name=tool.name,
        title=tool.title,
        arguments=args,
        summary=f"{actor.display_name} 请求执行「{tool.title}」",
        status="pending",
    )
    db.add(approval)
    await db.commit()
    await db.refresh(approval)
    return {
        "status": "pending_approval",
        "approval_id": approval.id,
        "message": f"该操作需要审批，已生成审批单（{tool.title}），批准后生效。",
    }


def _tool_scope(tool) -> tuple[str, str]:
    module = tool.module or tool.name.split("_", 1)[0]
    operation = tool.operation
    if operation in ("", "read", "mutate"):
        name = tool.name.lower()
        if any(word in name for word in ("delete", "forget", "offboard", "recall")):
            operation = "delete"
        elif any(word in name for word in ("update", "edit", "decide", "complete", "terminate")):
            operation = "update"
        else:
            operation = "create"
    return module, operation


async def _session_allows(db: AsyncSession, actor: Actor, conversation_id: str, tool) -> bool:
    if not conversation_id or tool.risk == "high":
        return False
    from app.modules.agent.models import AgentConversation

    conversation = await db.get(AgentConversation, conversation_id)
    if conversation is None or conversation.user_id != actor.user_id:
        return False
    module, operation = _tool_scope(tool)
    return f"{module}:{operation}" in (conversation.grants or [])


async def prepare_write(db: AsyncSession, actor: Actor, tool, args: dict, conversation_id: str = "") -> dict:
    if not actor.can(tool.permission, "edit"):
        raise Forbidden(tool.permission)
    if tool.handler is None:
        return {"error": "not_implemented", "message": "工具未实现"}
    if await _session_allows(db, actor, conversation_id, tool):
        result = await tool.handler(actor, args)
        return {"status": "executed", "scope": "conversation_grant", "result": result}
    return await create_approval(db, actor, tool, args, conversation_id)


async def execute_workspace_mutation(db: AsyncSession, actor: Actor, action: str, payload: dict, conversation_id: str = "") -> dict:
    from app.modules.agent.mutations import get_mutation

    spec = get_mutation(action)
    if not isinstance(payload, dict):
        raise AppError("validation_error", "变更 payload 必须是对象", 422)
    tool = spec.tool()
    return await prepare_write(db, actor, tool, payload, conversation_id)


async def list_approvals(db: AsyncSession, actor: Actor, status: str = "", conversation_id: str = "") -> dict:
    if conversation_id:
        stmt = select(AgentApproval).where(AgentApproval.user_id == actor.user_id, AgentApproval.conversation_id == conversation_id)
    elif not actor.can("agent.approve", "read") and not actor.is_system_admin:
        # 普通用户只能看到自己发起的审批
        stmt = select(AgentApproval).where(AgentApproval.user_id == actor.user_id)
    else:
        stmt = select(AgentApproval)
    if status:
        stmt = stmt.where(AgentApproval.status == status)
    rows = (await db.execute(stmt.order_by(AgentApproval.created_at.desc()).limit(200))).scalars().all()
    return {"items": [_approval_out(a) for a in rows]}


async def decide_approval(db: AsyncSession, actor: Actor, approval_id: str, approve: bool) -> dict:
    approval = await db.get(AgentApproval, approval_id)
    if approval is None:
        raise AppError("not_found", "审批单不存在", 404)
    own_request = approval.user_id == actor.user_id
    if not own_request and not actor.can("agent.approve", "edit"):
        raise Forbidden("agent.approve")
    if approval.status != "pending":
        raise AppError("approval_not_pending", "审批单已处理", 409)
    tool = _find_tool(approval.tool_name)
    if tool is None:
        raise AppError("not_found", "操作工具不存在或已下线", 404)
    if own_request and not actor.can(tool.permission, "edit"):
        raise Forbidden(tool.permission)
    if approval.conversation_id:
        from app.modules.agent.models import AgentConversation

        conversation = await db.get(AgentConversation, approval.conversation_id)
        if conversation is None or conversation.user_id != approval.user_id:
            raise AppError("approval_context_invalid", "原会话已删除，不能继续执行该操作", 409)

    approval.reviewed_by = actor.user_id
    approval.reviewed_at = utcnow()

    if not approve:
        approval.status = "rejected"
        await db.commit()
        return _approval_out(approval)

    # 以申请人身份执行，权限判断仍在工具处理器内部按申请人 Actor 进行
    requester = await build_actor(db, approval.user_id)
    if requester is None:
        approval.status = "failed"
        approval.error = "申请人不存在或已停用"
        await db.commit()
        return _approval_out(approval)

    from fastapi import Request  # noqa: F401 — 仅为说明 handler 不入请求上下文

    if tool.handler is None:
        approval.status = "failed"
        approval.error = "工具不存在或未实现"
        await db.commit()
        return _approval_out(approval)

    # 先结束审批写事务。业务处理器使用独立 session_scope，SQLite 下不能在
    # 当前连接仍持有写锁时跨连接执行，否则会出现 database is locked。
    approval.status = "executing"
    await db.commit()
    try:
        result = await tool.handler(requester, approval.arguments or {})
        approval.result = result if isinstance(result, dict) else {"value": result}
        approval.status = "approved"
    except Exception as exc:  # noqa: BLE001
        approval.status = "failed"
        approval.error = str(exc)[:500]
    await db.commit()
    await db.refresh(approval)
    return _approval_out(approval)


async def retry_approval(db: AsyncSession, actor: Actor, approval_id: str) -> dict:
    """用户明确点击重试后，重新执行一次失败操作；不会自动重放。"""
    approval = await db.get(AgentApproval, approval_id)
    if approval is None:
        raise AppError("not_found", "审批单不存在", 404)
    if approval.user_id != actor.user_id and not actor.can("agent.approve", "edit"):
        raise Forbidden("agent.approve")
    if approval.status != "failed":
        raise AppError("approval_not_failed", "只有失败操作可以重试", 409)
    approval.status = "pending"
    approval.error = ""
    approval.reviewed_by = None
    approval.reviewed_at = None
    await db.commit()
    return await decide_approval(db, actor, approval_id, True)


_TOOLS: list = []


def bind_tools(tools: list) -> None:
    global _TOOLS
    _TOOLS = list(tools)


def _find_tool(name: str):
    tool = next((t for t in _TOOLS if t.name == name), None)
    if tool is not None:
        return tool
    if name.startswith("workspace_mutate:"):
        from app.modules.agent.mutations import get_mutation

        return get_mutation(name.split(":", 1)[1]).tool()
    return None


# ---------------- memory ----------------

async def save_memory(db: AsyncSession, actor: Actor, content: str) -> dict:
    from app.modules.agent.memory import save_fact

    result = await save_fact(db, actor, content, kind="preference", pinned=True, importance=0.9)
    await db.commit()
    return result


async def list_memories(db: AsyncSession, actor: Actor) -> dict:
    from app.modules.agent.memory import list_facts

    return await list_facts(db, actor)


async def delete_memory(db: AsyncSession, actor: Actor, memory_id: str) -> dict:
    from app.modules.agent.memory import delete_fact

    return await delete_fact(db, actor, memory_id)


# ---------------- session links ----------------

async def create_session_link(db: AsyncSession, user_id: str, dsh_session_id: str, title: str = "新会话") -> AgentSessionLink:
    link = AgentSessionLink(user_id=user_id, dsh_session_id=dsh_session_id, title=title or "新会话")
    db.add(link)
    await db.commit()
    await db.refresh(link)
    return link


async def list_session_links(db: AsyncSession, actor: Actor) -> list[dict]:
    rows = (
        await db.execute(
            select(AgentSessionLink)
            .where(AgentSessionLink.user_id == actor.user_id)
            .order_by(AgentSessionLink.updated_at.desc())
            .limit(50)
        )
    ).scalars().all()
    return [
        {
            "id": s.id,
            "dsh_session_id": s.dsh_session_id,
            "title": s.title,
            "updated_at": s.updated_at.isoformat() if s.updated_at else None,
        }
        for s in rows
    ]
