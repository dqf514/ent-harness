"""CRM 客户多联系人、主要联系人同步与旧字段迁移。"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.actor import Actor
from app.core.contact_rules import CONTACT_FIELDS, duplicate_contact, ensure_primary, normalize_contact
from app.core.contact_schemas import ContactCreate, ContactUpdate
from app.core.errors import AppError, Forbidden
from app.core.utils import utcnow
from app.modules.crm.models import Customer, CustomerContact

LEGACY_FIELDS = ("contact_name", "contact_phone", "contact_email")


def _contact_out(row: CustomerContact, in_use: bool = False) -> dict:
    return {
        "id": row.id, "customer_id": row.customer_id, "name": row.name,
        "job_title": row.job_title, "department": row.department,
        "phone": row.phone, "email": row.email, "is_primary": row.is_primary,
        "is_active": row.is_active, "notes": row.notes, "in_use": in_use,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


def _ensure_view(db: AsyncSession, actor: Actor, customer: Customer | None) -> Customer:
    if not actor.can("crm.customer", "read"):
        raise Forbidden("crm.customer")
    if customer is None:
        raise AppError("not_found", "客户不存在", 404)
    if not actor.is_system_admin and customer.is_private and customer.owner_id != actor.user_id:
        raise AppError("forbidden", "无权查看该客户", 403)
    return customer


def _ensure_edit(actor: Actor, customer: Customer) -> None:
    if not actor.can("crm.customer", "edit"):
        raise Forbidden("crm.customer")
    if customer.owner_id != actor.user_id and not actor.is_system_admin and not actor.can("crm.customer", "owner"):
        raise AppError("forbidden", "只有负责人可以修改该客户联系人", 403)


async def _rows(db: AsyncSession, customer_id: str) -> list[CustomerContact]:
    return list((await db.execute(
        select(CustomerContact).where(CustomerContact.customer_id == customer_id)
        .order_by(CustomerContact.is_primary.desc(), CustomerContact.created_at, CustomerContact.id)
    )).scalars().all())


async def contact_count(db: AsyncSession, customer_id: str) -> int:
    return len(await _rows(db, customer_id))


async def sync_customer_primary(db: AsyncSession, customer: Customer) -> CustomerContact | None:
    rows = await _rows(db, customer.id)
    primary = ensure_primary(rows)
    customer.contact_name = primary.name if primary else ""
    customer.contact_phone = primary.phone if primary else ""
    customer.contact_email = primary.email if primary else ""
    return primary


async def _reference_ids(db: AsyncSession, contact_ids: list[str]) -> set[str]:
    if not contact_ids:
        return set()
    from app.modules.crm.models import FollowUp
    from app.modules.sales.models import SalesContract

    used = set((await db.execute(select(FollowUp.contact_id).where(FollowUp.contact_id.in_(contact_ids), FollowUp.contact_id.is_not(None)))).scalars().all())
    used.update((await db.execute(select(SalesContract.contact_id).where(SalesContract.contact_id.in_(contact_ids), SalesContract.contact_id.is_not(None)))).scalars().all())
    return {str(item) for item in used}


async def list_contacts(db: AsyncSession, actor: Actor, customer_id: str) -> dict:
    _ensure_view(db, actor, await db.get(Customer, customer_id))
    rows = await _rows(db, customer_id)
    used = await _reference_ids(db, [row.id for row in rows])
    return {"items": [_contact_out(row, row.id in used) for row in rows]}


async def create_contact(db: AsyncSession, actor: Actor, customer_id: str, payload: ContactCreate) -> dict:
    customer = _ensure_view(db, actor, await db.get(Customer, customer_id))
    _ensure_edit(actor, customer)
    data = normalize_contact(payload.model_dump())
    rows = await _rows(db, customer_id)
    if len(rows) >= 100:
        raise AppError("validation_error", "每个客户最多保存 100 位联系人", 422)
    if duplicate_contact(rows, data):
        raise AppError("contact_exists", "相同姓名、电话和邮箱的联系人已存在", 409)
    if data["is_primary"] and not data["is_active"]:
        raise AppError("validation_error", "停用联系人不能设为主要联系人", 422)
    row = CustomerContact(customer_id=customer_id, created_by=actor.user_id, **{field: data[field] for field in CONTACT_FIELDS})
    db.add(row)
    await db.flush()
    rows.append(row)
    ensure_primary(rows, row.id if row.is_primary else "")
    await sync_customer_primary(db, customer)
    customer.updated_at = utcnow()
    from app.modules.platform.audit import record_audit

    await record_audit(db, actor, "crm.contact.create", "crm_customer_contact", row.id, row.name, after={"customer_id": customer_id, "is_primary": row.is_primary, "is_active": row.is_active})
    await db.commit()
    return _contact_out(row)


async def update_contact(db: AsyncSession, actor: Actor, contact_id: str, payload: ContactUpdate) -> dict:
    row = await db.get(CustomerContact, contact_id)
    if row is None:
        raise AppError("not_found", "联系人不存在", 404)
    customer = _ensure_view(db, actor, await db.get(Customer, row.customer_id))
    _ensure_edit(actor, customer)
    changes = payload.model_dump(exclude_unset=True)
    data = normalize_contact(changes, partial=True)
    merged = {field: data.get(field, getattr(row, field)) for field in CONTACT_FIELDS}
    rows = await _rows(db, row.customer_id)
    if duplicate_contact(rows, merged, row.id):
        raise AppError("contact_exists", "相同姓名、电话和邮箱的联系人已存在", 409)
    if data.get("is_primary") is True and not merged["is_active"]:
        raise AppError("validation_error", "停用联系人不能设为主要联系人", 422)
    before = {"is_primary": row.is_primary, "is_active": row.is_active}
    for field, value in data.items():
        setattr(row, field, value)
    row.updated_at = utcnow()
    await db.flush()
    ensure_primary(rows, row.id if row.is_primary else "")
    await sync_customer_primary(db, customer)
    customer.updated_at = utcnow()
    from app.modules.platform.audit import record_audit

    await record_audit(db, actor, "crm.contact.update", "crm_customer_contact", row.id, row.name, before=before, after={"is_primary": row.is_primary, "is_active": row.is_active, "changed_fields": sorted(changes)})
    await db.commit()
    return _contact_out(row, row.id in await _reference_ids(db, [row.id]))


async def delete_contact(db: AsyncSession, actor: Actor, contact_id: str) -> dict:
    row = await db.get(CustomerContact, contact_id)
    if row is None:
        raise AppError("not_found", "联系人不存在", 404)
    customer = _ensure_view(db, actor, await db.get(Customer, row.customer_id))
    _ensure_edit(actor, customer)
    if await _reference_ids(db, [row.id]):
        raise AppError("contact_in_use", "该联系人已被跟进或销售合同引用，请改为停用", 409)
    from app.modules.platform.audit import record_audit

    await record_audit(db, actor, "crm.contact.delete", "crm_customer_contact", row.id, row.name, before={"customer_id": row.customer_id, "is_primary": row.is_primary})
    await db.delete(row)
    await db.flush()
    await sync_customer_primary(db, customer)
    customer.updated_at = utcnow()
    await db.commit()
    return {"deleted": True}


async def apply_legacy_contact(db: AsyncSession, actor: Actor, customer: Customer, changes: dict, *, create: bool = False) -> None:
    """旧联系人字段仍可用，但实际写入统一进入联系人档案。"""
    supplied = {key: str(changes.get(key) or "").strip() for key in LEGACY_FIELDS}
    rows = await _rows(db, customer.id)
    if create and not rows and any(supplied.values()):
        if not supplied["contact_name"]:
            raise AppError("validation_error", "填写电话或邮箱时，联系人姓名不能为空", 422)
        db.add(CustomerContact(
            customer_id=customer.id, name=supplied["contact_name"], phone=supplied["contact_phone"],
            email=supplied["contact_email"], is_primary=True, created_by=actor.user_id,
        ))
        await db.flush()
        await sync_customer_primary(db, customer)
        return
    if not any(key in changes for key in LEGACY_FIELDS):
        await sync_customer_primary(db, customer)
        return
    if not any(supplied.values()):
        primary = next((row for row in rows if row.is_primary and row.is_active), None)
        if primary:
            primary.is_active = False
        await sync_customer_primary(db, customer)
        return
    target = next((row for row in rows if row.is_primary and row.is_active), None) or next((row for row in rows if row.is_active), None)
    if target is None:
        if not supplied["contact_name"]:
            raise AppError("validation_error", "填写电话或邮箱时，联系人姓名不能为空", 422)
        target = CustomerContact(customer_id=customer.id, name=supplied["contact_name"], created_by=actor.user_id)
        db.add(target)
        await db.flush()
        rows.append(target)
    values = {
        "name": supplied["contact_name"] or target.name,
        "phone": supplied["contact_phone"] if "contact_phone" in changes else target.phone,
        "email": supplied["contact_email"] if "contact_email" in changes else target.email,
    }
    values = normalize_contact(values)
    if duplicate_contact(rows, values, target.id):
        raise AppError("contact_exists", "相同姓名、电话和邮箱的联系人已存在", 409)
    target.name, target.phone, target.email = values["name"], values["phone"], values["email"]
    target.is_active = True
    target.updated_at = utcnow()
    await db.flush()
    ensure_primary(rows, target.id)
    await sync_customer_primary(db, customer)


async def migrate_legacy_contacts(db: AsyncSession, actor_user_id: str) -> None:
    customers = (await db.execute(select(Customer))).scalars().all()
    for customer in customers:
        if await _rows(db, customer.id) or not (customer.contact_name or customer.contact_phone or customer.contact_email):
            continue
        db.add(CustomerContact(
            customer_id=customer.id, name=customer.contact_name or "未命名联系人",
            phone=customer.contact_phone, email=customer.contact_email,
            is_primary=True, created_by=actor_user_id,
        ))
        await db.flush()
