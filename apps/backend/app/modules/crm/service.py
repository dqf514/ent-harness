from __future__ import annotations

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.actor import Actor
from app.core.attachments import Attachment
from app.core.errors import AppError, Forbidden
from app.core.utils import utcnow
from app.modules.crm.models import Customer, CustomerContact, FollowUp, Opportunity, Task
from app.modules.crm.contact_service import apply_legacy_contact, contact_count, list_contacts, sync_customer_primary
from app.modules.crm.schemas import (
    CustomerCreate,
    CustomerUpdate,
    FollowUpCreate,
    OpportunityCreate,
    OpportunityUpdate,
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


def _customer_out(c: Customer, contacts: int = 0) -> dict:
    return {
        "id": c.id,
        "contact_count": contacts,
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
                Customer.contact_email.ilike(like),
                select(CustomerContact.id).where(
                    CustomerContact.customer_id == Customer.id,
                    or_(
                        CustomerContact.name.ilike(like),
                        CustomerContact.phone.ilike(like),
                        CustomerContact.email.ilike(like),
                    ),
                ).exists(),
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
    items = []
    for customer in rows:
        items.append(_customer_out(customer, await contact_count(db, customer.id)))
    return {"items": items, "total": int(total), "limit": limit, "offset": offset}


async def create_customer(db: AsyncSession, actor: Actor, payload: CustomerCreate) -> dict:
    _require_edit(actor)
    data = payload.model_dump()
    legacy = {key: data.pop(key) for key in ("contact_name", "contact_phone", "contact_email")}
    customer = Customer(
        name=data["name"].strip(),
        industry=data["industry"],
        status=data["status"] if data["status"] in ("lead", "active", "inactive") else "lead",
        owner_id=actor.user_id,
        is_private=data["is_private"],
        tags=data["tags"],
        notes=data["notes"],
    )
    db.add(customer)
    await db.flush()
    await apply_legacy_contact(db, actor, customer, legacy, create=True)
    await db.commit()
    await db.refresh(customer)
    return _customer_out(customer, await contact_count(db, customer.id))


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
        "customer": _customer_out(customer, await contact_count(db, customer.id)),
        "contacts": (await list_contacts(db, actor, customer_id))["items"],
        "followups": [
            {
                "id": f.id,
                "contact_id": f.contact_id,
                "contact_name_snapshot": f.contact_name_snapshot,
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
    legacy = {key: data.pop(key) for key in ("contact_name", "contact_phone", "contact_email") if key in data}
    if data.get("status") not in (None, "lead", "active", "inactive"):
        raise AppError("validation_error", "客户状态无效", 422)
    if data.get("name") is not None and not data["name"].strip():
        raise AppError("validation_error", "客户名称不能为空", 422)
    before = {"name": customer.name, "status": customer.status, "is_private": customer.is_private}
    for field, value in data.items():
        setattr(customer, field, value.strip() if field == "name" and isinstance(value, str) else value)
    customer.updated_at = utcnow()
    await apply_legacy_contact(db, actor, customer, legacy)
    changed_fields = sorted([*data, *legacy])
    from app.modules.platform.audit import record_audit

    await record_audit(db, actor, "crm.customer.update", "crm_customer", customer.id, customer.name, before=before, after={"name": customer.name, "status": customer.status, "is_private": customer.is_private, "changed_fields": changed_fields})
    await db.commit()
    await db.refresh(customer)
    return _customer_out(customer, await contact_count(db, customer.id))


async def delete_customer(db: AsyncSession, actor: Actor, customer_id: str) -> dict:
    _require_owner(actor)
    customer = _ensure_view(actor, await db.get(Customer, customer_id))
    if customer.owner_id != actor.user_id and not actor.is_system_admin:
        raise AppError("forbidden", "只有负责人可以删除该客户", 403)
    from app.modules.inventory.models import Contract as InventoryContract, Partner
    from app.modules.sales.models import SalesContract, SalesInvoice, SalesReceipt

    protected_checks = (
        (SalesContract, SalesContract.customer_id, "销售合同"),
        (SalesInvoice, SalesInvoice.customer_id, "销售发票"),
        (SalesReceipt, SalesReceipt.customer_id, "收款记录"),
        (InventoryContract, InventoryContract.crm_customer_id, "库存合同"),
        (Partner, Partner.crm_customer_id, "库存往来单位"),
    )
    for model, field, label in protected_checks:
        if (await db.execute(select(model.id).where(field == customer_id).limit(1))).first():
            raise AppError("customer_in_use", f"客户已关联{label}，不能删除，请将客户标记为已流失", 409)
    for model, field, label in ((FollowUp, FollowUp.customer_id, "跟进记录"), (Opportunity, Opportunity.customer_id, "商机"), (Task, Task.customer_id, "任务")):
        if (await db.execute(select(model.id).where(field == customer_id).limit(1))).first():
            raise AppError("customer_has_activity", f"客户仍有{label}，不能静默级联删除；请先在详情中清理或改用已流失状态", 409)
    if (await db.execute(select(Attachment.id).where(Attachment.resource_type == "crm_customer", Attachment.resource_id == customer_id).limit(1))).first():
        raise AppError("customer_has_attachments", "客户仍有附件，请先移除附件或改用已流失状态", 409)
    from app.modules.platform.audit import record_audit

    await record_audit(db, actor, "crm.customer.delete", "crm_customer", customer.id, customer.name, before={"status": customer.status, "is_private": customer.is_private})
    contacts = (await db.execute(select(CustomerContact).where(CustomerContact.customer_id == customer.id))).scalars().all()
    for contact in contacts:
        await db.delete(contact)
    await db.delete(customer)
    await db.commit()
    return {"deleted": True}


async def _followup_contact(db: AsyncSession, customer_id: str, contact_id: str | None) -> CustomerContact | None:
    if not contact_id:
        return None
    contact = await db.get(CustomerContact, contact_id)
    if contact is None or contact.customer_id != customer_id or not contact.is_active:
        raise AppError("invalid_contact", "只能选择当前客户的启用联系人", 422)
    return contact


async def add_followup(db: AsyncSession, actor: Actor, customer_id: str, payload: FollowUpCreate) -> dict:
    _require_edit(actor)
    _ensure_view(actor, await db.get(Customer, customer_id))
    contact = await _followup_contact(db, customer_id, payload.contact_id)
    followup = FollowUp(
        customer_id=customer_id,
        contact_id=contact.id if contact else None,
        contact_name_snapshot=contact.name if contact else "",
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
        "contact_id": followup.contact_id,
        "contact_name_snapshot": followup.contact_name_snapshot,
        "content": followup.content,
        "next_step": followup.next_step,
        "author_id": followup.author_id,
        "created_at": followup.created_at.isoformat() if followup.created_at else None,
    }


async def update_followup(db: AsyncSession, actor: Actor, followup_id: str, payload: FollowUpCreate) -> dict:
    _require_edit(actor)
    followup = await db.get(FollowUp, followup_id)
    if followup is None:
        raise AppError("not_found", "跟进记录不存在", 404)
    customer = _ensure_view(actor, await db.get(Customer, followup.customer_id))
    if followup.author_id != actor.user_id and customer.owner_id != actor.user_id and not actor.can("crm.customer", "owner"):
        raise AppError("forbidden", "只有跟进作者或客户管理者可以修改", 403)
    followup.content = payload.content.strip()
    followup.next_step = payload.next_step
    changes = payload.model_dump(exclude_unset=True)
    if "contact_id" in changes:
        contact = await _followup_contact(db, followup.customer_id, payload.contact_id)
        followup.contact_id = contact.id if contact else None
        followup.contact_name_snapshot = contact.name if contact else ""
    from app.modules.platform.audit import record_audit

    await record_audit(db, actor, "crm.followup.update", "crm_followup", followup.id, customer.name, after={"customer_id": customer.id, "changed_fields": ["content", "next_step"]})
    await db.commit()
    await db.refresh(followup)
    return {"id": followup.id, "customer_id": followup.customer_id, "contact_id": followup.contact_id, "contact_name_snapshot": followup.contact_name_snapshot, "content": followup.content, "next_step": followup.next_step, "author_id": followup.author_id, "created_at": followup.created_at.isoformat() if followup.created_at else None}


async def delete_followup(db: AsyncSession, actor: Actor, followup_id: str) -> dict:
    _require_edit(actor)
    followup = await db.get(FollowUp, followup_id)
    if followup is None:
        raise AppError("not_found", "跟进记录不存在", 404)
    customer = _ensure_view(actor, await db.get(Customer, followup.customer_id))
    if followup.author_id != actor.user_id and customer.owner_id != actor.user_id and not actor.can("crm.customer", "owner"):
        raise AppError("forbidden", "只有跟进作者或客户管理者可以删除", 403)
    from app.modules.platform.audit import record_audit

    await record_audit(db, actor, "crm.followup.delete", "crm_followup", followup.id, customer.name, before={"customer_id": customer.id})
    await db.delete(followup)
    await db.commit()
    return {"deleted": True}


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


async def update_opportunity(db: AsyncSession, actor: Actor, opportunity_id: str, payload: OpportunityUpdate) -> dict:
    _require_edit(actor)
    opportunity = await db.get(Opportunity, opportunity_id)
    if opportunity is None:
        raise AppError("not_found", "商机不存在", 404)
    customer = _ensure_view(actor, await db.get(Customer, opportunity.customer_id))
    if opportunity.owner_id != actor.user_id and customer.owner_id != actor.user_id and not actor.can("crm.customer", "owner"):
        raise AppError("forbidden", "只有商机负责人或客户管理者可以修改", 403)
    data = payload.model_dump(exclude_unset=True)
    if data.get("stage") not in (None, "lead", "qualified", "proposal", "negotiation", "won", "lost"):
        raise AppError("validation_error", "商机阶段无效", 422)
    before = {"stage": opportunity.stage, "amount": opportunity.amount}
    for field, value in data.items():
        setattr(opportunity, field, value.strip() if field == "title" and isinstance(value, str) else value)
    from app.modules.platform.audit import record_audit

    await record_audit(db, actor, "crm.opportunity.update", "crm_opportunity", opportunity.id, opportunity.title, before=before, after={"stage": opportunity.stage, "amount": opportunity.amount, "changed_fields": sorted(data)})
    await db.commit()
    await db.refresh(opportunity)
    return _opportunity_out(opportunity)


async def delete_opportunity(db: AsyncSession, actor: Actor, opportunity_id: str) -> dict:
    _require_edit(actor)
    opportunity = await db.get(Opportunity, opportunity_id)
    if opportunity is None:
        raise AppError("not_found", "商机不存在", 404)
    customer = _ensure_view(actor, await db.get(Customer, opportunity.customer_id))
    if opportunity.owner_id != actor.user_id and customer.owner_id != actor.user_id and not actor.can("crm.customer", "owner"):
        raise AppError("forbidden", "只有商机负责人或客户管理者可以删除", 403)
    from app.modules.sales.models import SalesContract

    if (await db.execute(select(SalesContract.id).where(SalesContract.opportunity_id == opportunity_id).limit(1))).first():
        raise AppError("opportunity_in_use", "商机已被销售合同引用，不能删除", 409)
    from app.modules.platform.audit import record_audit

    await record_audit(db, actor, "crm.opportunity.delete", "crm_opportunity", opportunity.id, opportunity.title, before={"customer_id": customer.id, "stage": opportunity.stage})
    await db.delete(opportunity)
    await db.commit()
    return {"deleted": True}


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
    from app.modules.platform.audit import record_audit

    await record_audit(db, actor, "crm.task.update", "crm_task", task.id, task.title, after={"status": task.status, "assignee_id": task.assignee_id, "changed_fields": sorted(data)})
    await db.commit()
    await db.refresh(task)
    return _task_out(task)


async def delete_task(db: AsyncSession, actor: Actor, task_id: str) -> dict:
    if not actor.can("crm.task", "edit"):
        raise Forbidden("crm.task")
    task = await db.get(Task, task_id)
    if task is None:
        raise AppError("not_found", "任务不存在", 404)
    if not actor.is_system_admin and actor.user_id not in (task.assignee_id, task.created_by):
        raise AppError("forbidden", "无权删除该任务", 403)
    if task.source != "manual" and not actor.is_system_admin:
        raise AppError("task_from_workflow", "流程生成的任务请在原流程中处理，不能直接删除", 409)
    from app.modules.platform.audit import record_audit

    await record_audit(db, actor, "crm.task.delete", "crm_task", task.id, task.title, before={"status": task.status, "source": task.source})
    await db.delete(task)
    await db.commit()
    return {"deleted": True}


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
    sales_contracts = []
    sales_invoices = []
    sales_receipts = []
    if actor.can("sales.contracts", "read"):
        from app.modules.sales.models import SalesContract

        sales_contracts = [
            {"id": row.id, "contract_no": row.contract_no, "title": row.title, "amount": float(row.amount), "status": row.status, "start_date": row.start_date, "end_date": row.end_date}
            for row in (await db.execute(select(SalesContract).where(SalesContract.customer_id == customer_id).order_by(SalesContract.created_at.desc()))).scalars().all()
        ]
    if actor.can("sales.invoices", "read"):
        from app.modules.sales.models import SalesInvoice

        sales_invoices = [
            {"id": row.id, "invoice_no": row.invoice_no, "amount": float(row.amount), "status": row.status, "due_date": row.due_date}
            for row in (await db.execute(select(SalesInvoice).where(SalesInvoice.customer_id == customer_id).order_by(SalesInvoice.invoice_date.desc()))).scalars().all()
        ]
    if actor.can("sales.receipts", "read"):
        from app.modules.sales.models import SalesReceipt

        sales_receipts = [
            {"id": row.id, "receipt_no": row.receipt_no, "amount": float(row.amount), "status": row.status, "receipt_date": row.receipt_date}
            for row in (await db.execute(select(SalesReceipt).where(SalesReceipt.customer_id == customer_id).order_by(SalesReceipt.receipt_date.desc()))).scalars().all()
        ]
    return {**detail, "workflow_instances": related, "sales_contracts": sales_contracts, "sales_invoices": sales_invoices, "sales_receipts": sales_receipts}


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
