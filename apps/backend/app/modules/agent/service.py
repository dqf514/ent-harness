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


async def create_approval(db: AsyncSession, actor: Actor, tool, args: dict) -> dict:
    """写工具：只创建审批单，不直接执行。"""
    approval = AgentApproval(
        user_id=actor.user_id,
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


async def list_approvals(db: AsyncSession, actor: Actor, status: str = "") -> dict:
    if not actor.can("agent.approve", "read") and not actor.is_system_admin:
        # 普通用户只能看到自己发起的审批
        stmt = select(AgentApproval).where(AgentApproval.user_id == actor.user_id)
    else:
        stmt = select(AgentApproval)
    if status:
        stmt = stmt.where(AgentApproval.status == status)
    rows = (await db.execute(stmt.order_by(AgentApproval.created_at.desc()).limit(200))).scalars().all()
    return {"items": [_approval_out(a) for a in rows]}


async def decide_approval(db: AsyncSession, actor: Actor, approval_id: str, approve: bool) -> dict:
    if not actor.can("agent.approve", "edit"):
        raise Forbidden("agent.approve")
    approval = await db.get(AgentApproval, approval_id)
    if approval is None:
        raise AppError("not_found", "审批单不存在", 404)
    if approval.status != "pending":
        raise AppError("approval_not_pending", "审批单已处理", 409)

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

    tool = _find_tool(approval.tool_name)
    if tool is None or tool.handler is None:
        approval.status = "failed"
        approval.error = "工具不存在或未实现"
        await db.commit()
        return _approval_out(approval)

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


_TOOLS: list = []


def bind_tools(tools: list) -> None:
    global _TOOLS
    _TOOLS = list(tools)


def _find_tool(name: str):
    return next((t for t in _TOOLS if t.name == name), None)


# ---------------- memory ----------------

async def save_memory(db: AsyncSession, actor: Actor, content: str) -> dict:
    content = content.strip()
    if not content:
        raise AppError("validation_error", "记忆内容不能为空", 422)
    existing = (
        await db.execute(
            select(AgentMemory).where(AgentMemory.user_id == actor.user_id, AgentMemory.content == content)
        )
    ).scalar_one_or_none()
    if existing is not None:
        existing.updated_at = utcnow()
        await db.commit()
        return {"id": existing.id, "content": existing.content, "exists": True}
    memory = AgentMemory(user_id=actor.user_id, content=content[:500])
    db.add(memory)
    await db.commit()
    await db.refresh(memory)
    return {"id": memory.id, "content": memory.content}


async def list_memories(db: AsyncSession, actor: Actor) -> dict:
    rows = (
        await db.execute(
            select(AgentMemory).where(AgentMemory.user_id == actor.user_id).order_by(AgentMemory.updated_at.desc())
        )
    ).scalars().all()
    return {"items": [{"id": m.id, "content": m.content, "updated_at": m.updated_at.isoformat() if m.updated_at else None} for m in rows]}


async def delete_memory(db: AsyncSession, actor: Actor, memory_id: str) -> dict:
    memory = await db.get(AgentMemory, memory_id)
    if memory is None or memory.user_id != actor.user_id:
        raise AppError("not_found", "记忆不存在", 404)
    await db.delete(memory)
    await db.commit()
    return {"deleted": True}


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
