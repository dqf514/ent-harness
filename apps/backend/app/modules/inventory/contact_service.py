"""库存往来单位多联系人与主要联系人同步。"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.actor import Actor
from app.core.contact_rules import CONTACT_FIELDS, duplicate_contact, ensure_primary, normalize_contact
from app.core.contact_schemas import ContactCreate, ContactUpdate
from app.core.errors import AppError, Forbidden
from app.core.utils import utcnow
from app.modules.inventory.models import Contract, Partner, PartnerContact

LEGACY_FIELDS = ("contact_name", "phone", "email")


def _contact_out(row: PartnerContact, in_use: bool = False) -> dict:
    return {
        "id": row.id, "partner_id": row.partner_id, "name": row.name,
        "job_title": row.job_title, "department": row.department,
        "phone": row.phone, "email": row.email, "is_primary": row.is_primary,
        "is_active": row.is_active, "notes": row.notes, "in_use": in_use,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


def _ensure(actor: Actor, partner: Partner | None, level: str = "read") -> Partner:
    if not actor.can("inventory.partners", level):
        raise Forbidden("inventory.partners")
    if partner is None:
        raise AppError("not_found", "往来单位不存在", 404)
    return partner


async def _rows(db: AsyncSession, partner_id: str) -> list[PartnerContact]:
    return list((await db.execute(
        select(PartnerContact).where(PartnerContact.partner_id == partner_id)
        .order_by(PartnerContact.is_primary.desc(), PartnerContact.created_at, PartnerContact.id)
    )).scalars().all())


async def contact_count(db: AsyncSession, partner_id: str) -> int:
    return len(await _rows(db, partner_id))


async def sync_partner_primary(db: AsyncSession, partner: Partner) -> PartnerContact | None:
    rows = await _rows(db, partner.id)
    primary = ensure_primary(rows)
    partner.contact_name = primary.name if primary else ""
    partner.phone = primary.phone if primary else ""
    partner.email = primary.email if primary else ""
    return primary


async def _reference_ids(db: AsyncSession, contact_ids: list[str]) -> set[str]:
    if not contact_ids:
        return set()
    return set((await db.execute(select(Contract.contact_id).where(Contract.contact_id.in_(contact_ids), Contract.contact_id.is_not(None)))).scalars().all())


async def list_contacts(db: AsyncSession, actor: Actor, partner_id: str) -> dict:
    _ensure(actor, await db.get(Partner, partner_id))
    rows = await _rows(db, partner_id)
    used = await _reference_ids(db, [row.id for row in rows])
    return {"items": [_contact_out(row, row.id in used) for row in rows]}


async def create_contact(db: AsyncSession, actor: Actor, partner_id: str, payload: ContactCreate) -> dict:
    partner = _ensure(actor, await db.get(Partner, partner_id), "edit")
    data = normalize_contact(payload.model_dump())
    rows = await _rows(db, partner_id)
    if len(rows) >= 100:
        raise AppError("validation_error", "每个往来单位最多保存 100 位联系人", 422)
    if duplicate_contact(rows, data):
        raise AppError("contact_exists", "相同姓名、电话和邮箱的联系人已存在", 409)
    if data["is_primary"] and not data["is_active"]:
        raise AppError("validation_error", "停用联系人不能设为主要联系人", 422)
    row = PartnerContact(partner_id=partner_id, created_by=actor.user_id, **{field: data[field] for field in CONTACT_FIELDS})
    db.add(row)
    await db.flush()
    rows.append(row)
    ensure_primary(rows, row.id if row.is_primary else "")
    await sync_partner_primary(db, partner)
    from app.modules.platform.audit import record_audit

    await record_audit(db, actor, "inventory.contact.create", "inventory_partner_contact", row.id, row.name, after={"partner_id": partner_id, "is_primary": row.is_primary, "is_active": row.is_active})
    await db.commit()
    return _contact_out(row)


async def update_contact(db: AsyncSession, actor: Actor, contact_id: str, payload: ContactUpdate) -> dict:
    row = await db.get(PartnerContact, contact_id)
    if row is None:
        raise AppError("not_found", "联系人不存在", 404)
    _ensure(actor, await db.get(Partner, row.partner_id), "edit")
    changes = payload.model_dump(exclude_unset=True)
    data = normalize_contact(changes, partial=True)
    merged = {field: data.get(field, getattr(row, field)) for field in CONTACT_FIELDS}
    rows = await _rows(db, row.partner_id)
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
    await sync_partner_primary(db, partner=await db.get(Partner, row.partner_id))
    from app.modules.platform.audit import record_audit

    await record_audit(db, actor, "inventory.contact.update", "inventory_partner_contact", row.id, row.name, before=before, after={"is_primary": row.is_primary, "is_active": row.is_active, "changed_fields": sorted(changes)})
    await db.commit()
    return _contact_out(row, row.id in await _reference_ids(db, [row.id]))


async def delete_contact(db: AsyncSession, actor: Actor, contact_id: str) -> dict:
    row = await db.get(PartnerContact, contact_id)
    if row is None:
        raise AppError("not_found", "联系人不存在", 404)
    partner = _ensure(actor, await db.get(Partner, row.partner_id), "edit")
    if await _reference_ids(db, [row.id]):
        raise AppError("contact_in_use", "该联系人已被库存合同引用，请改为停用", 409)
    from app.modules.platform.audit import record_audit

    await record_audit(db, actor, "inventory.contact.delete", "inventory_partner_contact", row.id, row.name, before={"partner_id": row.partner_id, "is_primary": row.is_primary})
    await db.delete(row)
    await db.flush()
    await sync_partner_primary(db, partner)
    await db.commit()
    return {"deleted": True}


async def apply_legacy_contact(db: AsyncSession, actor: Actor, partner: Partner, changes: dict, *, create: bool = False) -> None:
    supplied = {key: str(changes.get(key) or "").strip() for key in LEGACY_FIELDS}
    rows = await _rows(db, partner.id)
    if create and not rows and any(supplied.values()):
        if not supplied["contact_name"]:
            raise AppError("validation_error", "填写电话或邮箱时，联系人姓名不能为空", 422)
        db.add(PartnerContact(partner_id=partner.id, name=supplied["contact_name"], phone=supplied["phone"], email=supplied["email"], is_primary=True, created_by=actor.user_id))
        await db.flush()
        await sync_partner_primary(db, partner)
        return
    if not any(key in changes for key in LEGACY_FIELDS):
        await sync_partner_primary(db, partner)
        return
    if not any(supplied.values()):
        primary = next((row for row in rows if row.is_primary and row.is_active), None)
        if primary:
            primary.is_active = False
        await sync_partner_primary(db, partner)
        return
    target = next((row for row in rows if row.is_primary and row.is_active), None) or next((row for row in rows if row.is_active), None)
    if target is None:
        if not supplied["contact_name"]:
            raise AppError("validation_error", "填写电话或邮箱时，联系人姓名不能为空", 422)
        target = PartnerContact(partner_id=partner.id, name=supplied["contact_name"], created_by=actor.user_id)
        db.add(target)
        await db.flush()
        rows.append(target)
    values = normalize_contact({
        "name": supplied["contact_name"] or target.name,
        "phone": supplied["phone"] if "phone" in changes else target.phone,
        "email": supplied["email"] if "email" in changes else target.email,
    })
    if duplicate_contact(rows, values, target.id):
        raise AppError("contact_exists", "相同姓名、电话和邮箱的联系人已存在", 409)
    target.name, target.phone, target.email = values["name"], values["phone"], values["email"]
    target.is_active = True
    target.updated_at = utcnow()
    await db.flush()
    ensure_primary(rows, target.id)
    await sync_partner_primary(db, partner)


async def migrate_legacy_contacts(db: AsyncSession, actor_user_id: str) -> None:
    partners = (await db.execute(select(Partner))).scalars().all()
    for partner in partners:
        if await _rows(db, partner.id) or not (partner.contact_name or partner.phone or partner.email):
            continue
        db.add(PartnerContact(
            partner_id=partner.id, name=partner.contact_name or "未命名联系人",
            phone=partner.phone, email=partner.email, is_primary=True, created_by=actor_user_id,
        ))
        await db.flush()
