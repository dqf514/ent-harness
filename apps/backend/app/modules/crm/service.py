from __future__ import annotations

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.actor import Actor
from app.core.errors import AppError, Forbidden
from app.core.utils import utcnow
from app.modules.crm.models import Customer, FollowUp, Opportunity, Task
from app.modules.crm.schemas import (
    CustomerCreate,
    CustomerUpdate,
    FollowUpCreate,
    OpportunityCreate,
    TaskCreate,
    TaskUpdate,
)


def _require_read(actor: Actor) -> None:
    if not actor.can("crm.customer", "read"):
        raise Forbidden("crm.customer")


def _require_edit(actor: Actor) -> None:
    if not actor.can("crm.customer", "edit"):
        raise Forbidden("crm.customer")


def _require_owner(actor: Actor) -> None:
    if not actor.can("crm.customer", "owner"):
        raise Forbidden("crm.customer")


def _can_view(actor: Actor, customer: Customer) -> bool:
    if actor.is_system_admin or customer.owner_id == actor.user_id:
        return True
    return not customer.is_private


def _ensure_view(actor: Actor, customer: Customer | None) -> Customer:
    if customer is None:
        raise AppError("not_found", "客户不存在", 404)
    if not _can_view(actor, customer):
        raise AppError("forbidden", "无权查看该客户", 403)
    return customer


def _customer_out(c: Customer) -> dict:
    return {
        "id": c.id,
        "name": c.name,
        "industry": c.industry,
        "contact_name": c.contact_name,
        "contact_phone": c.contact_phone,
        "contact_email": c.contact_email,
        "status": c.status,
        "owner_id": c.owner_id,
        "is_private": c.is_private,
        "tags": c.tags or [],
        "notes": c.notes,
        "ai_brief": c.ai_brief,
        "created_at": c.created_at.isoformat() if c.created_at else None,
        "updated_at": c.updated_at.isoformat() if c.updated_at else None,
    }


async def list_customers(
    db: AsyncSession,
    actor: Actor,
    *,
    q: str = "",
    status: str = "",
    limit: int = 50,
    offset: int = 0,
) -> dict:
    _require_read(actor)
    stmt = select(Customer)
    count_stmt = select(func.count(Customer.id))
    filters = []
    if q:
        like = f"%{q.strip()}%"
        filters.append(
            or_(
                Customer.name.ilike(like),
                Customer.contact_name.ilike(like),
                Customer.contact_phone.ilike(like),
            )
        )
    if status:
        filters.append(Customer.status == status)
    if not actor.is_system_admin:
        filters.append(or_(Customer.is_private.is_(False), Customer.owner_id == actor.user_id))
    if filters:
        stmt = stmt.where(*filters)
        count_stmt = count_stmt.where(*filters)
    total = (await db.execute(count_stmt)).scalar_one()
    rows = (
        await db.execute(stmt.order_by(Customer.updated_at.desc(), Customer.created_at.desc()).limit(limit).offset(offset))
    ).scalars().all()
    return {"items": [_customer_out(c) for c in rows], "total": int(total), "limit": limit, "offset": offset}


async def create_customer(db: AsyncSession, actor: Actor, payload: CustomerCreate) -> dict:
    _require_edit(actor)
    customer = Customer(
        name=payload.name.strip(),
        industry=payload.industry,
        contact_name=payload.contact_name,
        contact_phone=payload.contact_phone,
        contact_email=payload.contact_email,
        status=payload.status if payload.status in ("lead", "active", "inactive") else "lead",
        owner_id=actor.user_id,
        is_private=payload.is_private,
        tags=payload.tags,
        notes=payload.notes,
    )
    db.add(customer)
    await db.commit()
    await db.refresh(customer)
    return _customer_out(customer)


async def get_customer(db: AsyncSession, actor: Actor, customer_id: str) -> dict:
    _require_read(actor)
    customer = _ensure_view(actor, await db.get(Customer, customer_id))
    followups = (
        await db.execute(
            select(FollowUp).where(FollowUp.customer_id == customer_id).order_by(FollowUp.created_at.desc())
        )
    ).scalars().all()
    opportunities = (
        await db.execute(
            select(Opportunity).where(Opportunity.customer_id == customer_id).order_by(Opportunity.created_at.desc())
        )
    ).scalars().all()
    tasks = (
        await db.execute(select(Task).where(Task.customer_id == customer_id).order_by(Task.created_at.desc()))
    ).scalars().all()
    return {
        "customer": _customer_out(customer),
        "followups": [
            {
                "id": f.id,
                "content": f.content,
                "next_step": f.next_step,
                "author_id": f.author_id,
                "created_at": f.created_at.isoformat() if f.created_at else None,
            }
            for f in followups
        ],
        "opportunities": [_opportunity_out(o) for o in opportunities],
        "tasks": [_task_out(t) for t in tasks],
    }


async def update_customer(
    db: AsyncSession, actor: Actor, customer_id: str, payload: CustomerUpdate
) -> dict:
    _require_edit(actor)
    customer = _ensure_view(actor, await db.get(Customer, customer_id))
    if customer.owner_id != actor.user_id and not actor.is_system_admin:
        if not actor.can("crm.customer", "owner"):
            raise AppError("forbidden", "只有负责人可以修改该客户", 403)
    data = payload.model_dump(exclude_unset=True)
    for field, value in data.items():
        setattr(customer, field, value)
    customer.updated_at = utcnow()
    await db.commit()
    await db.refresh(customer)
    return _customer_out(customer)


async def delete_customer(db: AsyncSession, actor: Actor, customer_id: str) -> dict:
    _require_owner(actor)
    customer = _ensure_view(actor, await db.get(Customer, customer_id))
    if customer.owner_id != actor.user_id and not actor.is_system_admin:
        raise AppError("forbidden", "只有负责人可以删除该客户", 403)
    for model in (FollowUp, Opportunity):
        rows = (await db.execute(select(model).where(model.customer_id == customer_id))).scalars().all()
        for row in rows:
            await db.delete(row)
    tasks = (await db.execute(select(Task).where(Task.customer_id == customer_id))).scalars().all()
    for task in tasks:
        task.customer_id = None
    await db.delete(customer)
    await db.commit()
    return {"deleted": True}


async def add_followup(db: AsyncSession, actor: Actor, customer_id: str, payload: FollowUpCreate) -> dict:
    _require_edit(actor)
    _ensure_view(actor, await db.get(Customer, customer_id))
    followup = FollowUp(
        customer_id=customer_id,
        content=payload.content.strip(),
        next_step=payload.next_step,
        author_id=actor.user_id,
    )
    db.add(followup)
    await db.commit()
    await db.refresh(followup)
    return {
        "id": followup.id,
        "customer_id": followup.customer_id,
        "content": followup.content,
        "next_step": followup.next_step,
        "author_id": followup.author_id,
        "created_at": followup.created_at.isoformat() if followup.created_at else None,
    }


def _opportunity_out(o: Opportunity) -> dict:
    return {
        "id": o.id,
        "customer_id": o.customer_id,
        "title": o.title,
        "amount": o.amount,
        "stage": o.stage,
        "expected_close_date": o.expected_close_date,
        "owner_id": o.owner_id,
        "created_at": o.created_at.isoformat() if o.created_at else None,
    }


async def add_opportunity(
    db: AsyncSession, actor: Actor, customer_id: str, payload: OpportunityCreate
) -> dict:
    _require_edit(actor)
    _ensure_view(actor, await db.get(Customer, customer_id))
    opportunity = Opportunity(
        customer_id=customer_id,
        title=payload.title.strip(),
        amount=payload.amount,
        stage=payload.stage,
        expected_close_date=payload.expected_close_date,
        owner_id=actor.user_id,
    )
    db.add(opportunity)
    await db.commit()
    await db.refresh(opportunity)
    return _opportunity_out(opportunity)


def _task_out(t: Task) -> dict:
    return {
        "id": t.id,
        "customer_id": t.customer_id,
        "title": t.title,
        "description": t.description,
        "due_date": t.due_date,
        "status": t.status,
        "assignee_id": t.assignee_id,
        "created_by": t.created_by,
        "source": t.source,
        "created_at": t.created_at.isoformat() if t.created_at else None,
    }


async def list_tasks(db: AsyncSession, actor: Actor, *, status: str = "", limit: int = 100) -> dict:
    if not actor.can("crm.task", "read"):
        raise Forbidden("crm.task")
    stmt = select(Task)
    if status:
        stmt = stmt.where(Task.status == status)
    if not actor.is_system_admin:
        stmt = stmt.where(or_(Task.assignee_id == actor.user_id, Task.created_by == actor.user_id))
    rows = (await db.execute(stmt.order_by(Task.created_at.desc()).limit(limit))).scalars().all()
    return {"items": [_task_out(t) for t in rows]}


async def create_task(db: AsyncSession, actor: Actor, payload: TaskCreate) -> dict:
    if not actor.can("crm.task", "edit"):
        raise Forbidden("crm.task")
    if payload.customer_id:
        _ensure_view(actor, await db.get(Customer, payload.customer_id))
    task = Task(
        title=payload.title.strip(),
        description=payload.description,
        due_date=payload.due_date,
        customer_id=payload.customer_id,
        assignee_id=payload.assignee_id or actor.user_id,
        created_by=actor.user_id,
    )
    db.add(task)
    await db.commit()
    await db.refresh(task)
    return _task_out(task)


async def update_task(db: AsyncSession, actor: Actor, task_id: str, payload: TaskUpdate) -> dict:
    if not actor.can("crm.task", "edit"):
        raise Forbidden("crm.task")
    task = await db.get(Task, task_id)
    if task is None:
        raise AppError("not_found", "任务不存在", 404)
    if not actor.is_system_admin and actor.user_id not in (task.assignee_id, task.created_by):
        raise AppError("forbidden", "无权修改该任务", 403)
    data = payload.model_dump(exclude_unset=True)
    if "status" in data and data["status"] not in ("open", "done"):
        raise AppError("validation_error", "无效的任务状态", 422)
    for field, value in data.items():
        setattr(task, field, value)
    await db.commit()
    await db.refresh(task)
    return _task_out(task)


async def customer_360(db: AsyncSession, actor: Actor, customer_id: str) -> dict:
    """客户 360：CRM 资料 + 关联流程实例（跨域聚合，供页面与 Agent 共用）。"""
    detail = await get_customer(db, actor, customer_id)
    from app.modules.workflow.models import WorkflowInstance

    instances = (
        await db.execute(select(WorkflowInstance).order_by(WorkflowInstance.created_at.desc()).limit(500))
    ).scalars().all()
    related = [
        {
            "id": i.id,
            "display_no": i.display_no,
            "title": i.title,
            "status": i.status,
            "created_at": i.created_at.isoformat() if i.created_at else None,
        }
        for i in instances
        if str((i.form_data or {}).get("customer_id") or "") == customer_id
    ]
    return {**detail, "workflow_instances": related}


async def stats(db: AsyncSession, actor: Actor) -> dict:
    _require_read(actor)
    customer_total = (await db.execute(select(func.count(Customer.id)))).scalar_one()
    by_status_rows = (
        await db.execute(select(Customer.status, func.count(Customer.id)).group_by(Customer.status))
    ).all()
    opportunity_total = (await db.execute(select(func.count(Opportunity.id)))).scalar_one()
    opp_amount = (await db.execute(select(func.coalesce(func.sum(Opportunity.amount), 0.0)))).scalar_one()
    open_tasks = (
        await db.execute(select(func.count(Task.id)).where(Task.status == "open"))
    ).scalar_one()
    return {
        "customers": int(customer_total),
        "customers_by_status": {row[0]: int(row[1]) for row in by_status_rows},
        "opportunities": int(opportunity_total),
        "pipeline_amount": float(opp_amount or 0.0),
        "open_tasks": int(open_tasks),
    }
