from __future__ import annotations

from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.actor import Actor
from app.core.attachments import Attachment
from app.core.errors import AppError, Forbidden
from app.modules.inventory.models import Contract, Material, Partner, PartnerContact
from app.modules.inventory.contact_service import apply_legacy_contact, contact_count, sync_partner_primary
from app.modules.inventory.schemas import (
    ContractCreate,
    ContractUpdate,
    MaterialCreate,
    MaterialUpdate,
    PartnerCreate,
    PartnerUpdate,
)
from app.modules.platform.audit import record_audit


def _require(actor: Actor, perm: str, level: str = "read") -> None:
    if not actor.can(perm, level):
        raise Forbidden(perm)


def _material_out(m: Material) -> dict:
    return {
        "id": m.id,
        "code": m.code,
        "name": m.name,
        "spec": m.spec,
        "unit": m.unit,
        "category": m.category,
        "stock_qty": m.stock_qty,
        "safety_stock": m.safety_stock,
        "unit_price": m.unit_price,
        "is_active": m.is_active,
        "created_at": m.created_at.isoformat() if m.created_at else None,
    }


def _partner_out(p: Partner, contacts: int = 0) -> dict:
    return {
        "id": p.id,
        "contact_count": contacts,
        "name": p.name,
        "partner_type": p.partner_type,
        "contact_name": p.contact_name,
        "phone": p.phone,
        "email": p.email,
        "crm_customer_id": p.crm_customer_id,
        "is_active": p.is_active,
    }


def _contract_out(c: Contract) -> dict:
    return {
        "id": c.id,
        "contract_no": c.contract_no,
        "title": c.title,
        "partner_id": c.partner_id,
        "contact_id": c.contact_id,
        "contact_name_snapshot": c.contact_name_snapshot,
        "crm_customer_id": c.crm_customer_id,
        "amount": c.amount,
        "status": c.status,
        "start_date": c.start_date,
        "end_date": c.end_date,
        "created_at": c.created_at.isoformat() if c.created_at else None,
    }


def _validate_contract(contract_no: str, title: str, status: str, start_date: str, end_date: str) -> None:
    if status not in ("draft", "active", "completed", "terminated"):
        raise AppError("validation_error", "合同状态无效", 422)
    if not contract_no.strip() or not title.strip():
        raise AppError("validation_error", "合同编号和名称不能为空", 422)
    try:
        start = date.fromisoformat(start_date) if start_date else None
        end = date.fromisoformat(end_date) if end_date else None
    except ValueError as exc:
        raise AppError("validation_error", "合同日期必须为有效的 YYYY-MM-DD", 422) from exc
    if start and end and start > end:
        raise AppError("validation_error", "合同开始日期不能晚于结束日期", 422)


async def _contract_contact(db: AsyncSession, partner_id: str | None, contact_id: str | None) -> PartnerContact | None:
    if not contact_id:
        return None
    if not partner_id:
        raise AppError("invalid_contact", "选择合同联系人前必须先选择往来单位", 422)
    contact = await db.get(PartnerContact, contact_id)
    if contact is None or contact.partner_id != partner_id or not contact.is_active:
        raise AppError("invalid_contact", "只能选择当前往来单位的启用联系人", 422)
    return contact


async def _has_attachments(db: AsyncSession, resource_type: str, resource_id: str) -> bool:
    return (await db.execute(select(Attachment.id).where(
        Attachment.resource_type == resource_type, Attachment.resource_id == resource_id,
    ).limit(1))).first() is not None


async def list_materials(db: AsyncSession, actor: Actor, q: str = "", include_inactive: bool = False) -> dict:
    _require(actor, "inventory.materials")
    stmt = select(Material).order_by(Material.code)
    if not include_inactive:
        stmt = stmt.where(Material.is_active.is_(True))
    if q:
        like = f"%{q}%"
        stmt = stmt.where(Material.name.ilike(like) | Material.code.ilike(like))
    rows = (await db.execute(stmt.limit(500))).scalars().all()
    return {"items": [_material_out(m) for m in rows]}


async def create_material(db: AsyncSession, actor: Actor, payload: MaterialCreate) -> dict:
    _require(actor, "inventory.materials", "edit")
    exists = (await db.execute(select(Material).where(Material.code == payload.code))).scalar_one_or_none()
    if exists is not None:
        raise AppError("material_exists", "物料编码已存在", 409)
    material = Material(**payload.model_dump(), created_by=actor.user_id)
    db.add(material)
    await db.flush()
    await record_audit(db, actor, "inventory.material.create", "inventory_material", material.id, material.code, after={"name": material.name, "stock_qty": material.stock_qty})
    await db.commit()
    await db.refresh(material)
    return _material_out(material)


async def update_material(db: AsyncSession, actor: Actor, material_id: str, payload: MaterialUpdate) -> dict:
    _require(actor, "inventory.materials", "edit")
    material = await db.get(Material, material_id)
    if material is None:
        raise AppError("not_found", "物料不存在", 404)
    data = payload.model_dump(exclude_unset=True)
    before = {"name": material.name, "is_active": material.is_active}
    for field, value in data.items():
        setattr(material, field, value.strip() if field == "name" and isinstance(value, str) else value)
    await record_audit(db, actor, "inventory.material.update", "inventory_material", material.id, material.code, before=before, after={"name": material.name, "is_active": material.is_active, "changed_fields": sorted(data)})
    await db.commit()
    await db.refresh(material)
    return _material_out(material)


async def delete_material(db: AsyncSession, actor: Actor, material_id: str) -> dict:
    _require(actor, "inventory.materials", "edit")
    material = await db.get(Material, material_id)
    if material is None:
        raise AppError("not_found", "物料不存在", 404)
    if material.stock_qty:
        raise AppError("material_in_use", "有库存的物料不能删除，请停用该物料", 409)
    if await _has_attachments(db, "inventory_material", material_id):
        raise AppError("material_has_attachments", "物料仍有附件，请先在编辑窗口中移除附件或改用停用", 409)
    await record_audit(db, actor, "inventory.material.delete", "inventory_material", material.id, material.code, before={"name": material.name, "stock_qty": material.stock_qty})
    await db.delete(material)
    await db.commit()
    return {"deleted": True}


async def list_partners(db: AsyncSession, actor: Actor, include_inactive: bool = False) -> dict:
    _require(actor, "inventory.partners")
    stmt = select(Partner).order_by(Partner.name)
    if not include_inactive:
        stmt = stmt.where(Partner.is_active.is_(True))
    rows = (await db.execute(stmt)).scalars().all()
    items = []
    for partner in rows:
        items.append(_partner_out(partner, await contact_count(db, partner.id)))
    return {"items": items}


async def create_partner(db: AsyncSession, actor: Actor, payload: PartnerCreate) -> dict:
    _require(actor, "inventory.partners", "edit")
    if payload.partner_type not in ("supplier", "customer", "both"):
        raise AppError("validation_error", "往来单位类型无效", 422)
    data = payload.model_dump()
    legacy = {key: data.pop(key) for key in ("contact_name", "phone", "email")}
    partner = Partner(**data)
    db.add(partner)
    await db.flush()
    await apply_legacy_contact(db, actor, partner, legacy, create=True)
    await record_audit(db, actor, "inventory.partner.create", "inventory_partner", partner.id, partner.name, after={"partner_type": partner.partner_type})
    await db.commit()
    await db.refresh(partner)
    return _partner_out(partner, await contact_count(db, partner.id))


async def update_partner(db: AsyncSession, actor: Actor, partner_id: str, payload: PartnerUpdate) -> dict:
    _require(actor, "inventory.partners", "edit")
    partner = await db.get(Partner, partner_id)
    if partner is None:
        raise AppError("not_found", "往来单位不存在", 404)
    data = payload.model_dump(exclude_unset=True)
    legacy = {key: data.pop(key) for key in ("contact_name", "phone", "email") if key in data}
    if data.get("partner_type") not in (None, "supplier", "customer", "both"):
        raise AppError("validation_error", "往来单位类型无效", 422)
    before = {"name": partner.name, "is_active": partner.is_active}
    for field, value in data.items():
        setattr(partner, field, value.strip() if field == "name" and isinstance(value, str) else value)
    await apply_legacy_contact(db, actor, partner, legacy)
    changed_fields = sorted([*data, *legacy])
    await record_audit(db, actor, "inventory.partner.update", "inventory_partner", partner.id, partner.name, before=before, after={"name": partner.name, "is_active": partner.is_active, "changed_fields": changed_fields})
    await db.commit()
    await db.refresh(partner)
    return _partner_out(partner, await contact_count(db, partner.id))


async def delete_partner(db: AsyncSession, actor: Actor, partner_id: str) -> dict:
    _require(actor, "inventory.partners", "edit")
    partner = await db.get(Partner, partner_id)
    if partner is None:
        raise AppError("not_found", "往来单位不存在", 404)
    if (await db.execute(select(Contract.id).where(Contract.partner_id == partner_id).limit(1))).first():
        raise AppError("partner_in_use", "往来单位已被合同引用，不能删除，请停用", 409)
    if await _has_attachments(db, "inventory_partner", partner_id):
        raise AppError("partner_has_attachments", "往来单位仍有附件，请先移除附件或改用停用", 409)
    await record_audit(db, actor, "inventory.partner.delete", "inventory_partner", partner.id, partner.name, before={"partner_type": partner.partner_type})
    contacts = (await db.execute(select(PartnerContact).where(PartnerContact.partner_id == partner.id))).scalars().all()
    for contact in contacts:
        await db.delete(contact)
    await db.delete(partner)
    await db.commit()
    return {"deleted": True}


async def list_contracts(db: AsyncSession, actor: Actor) -> dict:
    _require(actor, "inventory.contracts")
    rows = (await db.execute(select(Contract).order_by(Contract.created_at.desc()))).scalars().all()
    return {"items": [_contract_out(c) for c in rows]}


async def create_contract(db: AsyncSession, actor: Actor, payload: ContractCreate) -> dict:
    _require(actor, "inventory.contracts", "edit")
    exists = (await db.execute(select(Contract).where(Contract.contract_no == payload.contract_no))).scalar_one_or_none()
    if exists is not None:
        raise AppError("contract_exists", "合同编号已存在", 409)
    _validate_contract(payload.contract_no, payload.title, payload.status, payload.start_date, payload.end_date)
    if payload.partner_id and await db.get(Partner, payload.partner_id) is None:
        raise AppError("not_found", "往来单位不存在", 404)
    contact = await _contract_contact(db, payload.partner_id, payload.contact_id)
    data = payload.model_dump()
    data["contact_name_snapshot"] = contact.name if contact else ""
    contract = Contract(**data, created_by=actor.user_id)
    db.add(contract)
    await db.flush()
    await record_audit(db, actor, "inventory.contract.create", "inventory_contract", contract.id, contract.contract_no, after={"amount": contract.amount, "status": contract.status})
    await db.commit()
    await db.refresh(contract)
    return _contract_out(contract)


async def update_contract(db: AsyncSession, actor: Actor, contract_id: str, payload: ContractUpdate) -> dict:
    _require(actor, "inventory.contracts", "edit")
    contract = await db.get(Contract, contract_id)
    if contract is None:
        raise AppError("not_found", "合同不存在", 404)
    data = payload.model_dump(exclude_unset=True)
    if contract.status != "draft" and set(data) - {"status"}:
        raise AppError("contract_locked", "非草稿合同只能变更履约状态，不能改写合同内容", 409)
    next_status = data.get("status", contract.status)
    if contract.status == "active" and next_status not in ("active", "completed", "terminated"):
        raise AppError("invalid_status_transition", "履行中合同只能完成或终止", 409)
    if contract.status in ("completed", "terminated") and next_status != contract.status:
        raise AppError("invalid_status_transition", "已完成或已终止合同不能重新变更状态", 409)
    values = {**_contract_out(contract), **data}
    _validate_contract(values["contract_no"], values["title"], next_status, values["start_date"], values["end_date"])
    if "contract_no" in data:
        duplicate = (await db.execute(select(Contract).where(Contract.contract_no == data["contract_no"], Contract.id != contract_id))).scalar_one_or_none()
        if duplicate:
            raise AppError("contract_exists", "合同编号已存在", 409)
    if data.get("partner_id") and await db.get(Partner, data["partner_id"]) is None:
        raise AppError("not_found", "往来单位不存在", 404)
    contact = await _contract_contact(db, values["partner_id"], values["contact_id"])
    before = {"status": contract.status, "amount": contract.amount}
    for field, value in data.items():
        setattr(contract, field, value.strip() if field in ("contract_no", "title") and isinstance(value, str) else value)
    contract.contact_name_snapshot = contact.name if contact else ""
    await record_audit(db, actor, "inventory.contract.update", "inventory_contract", contract.id, contract.contract_no, before=before, after={"status": contract.status, "amount": contract.amount, "changed_fields": sorted(data)})
    await db.commit()
    await db.refresh(contract)
    return _contract_out(contract)


async def delete_contract(db: AsyncSession, actor: Actor, contract_id: str) -> dict:
    _require(actor, "inventory.contracts", "edit")
    contract = await db.get(Contract, contract_id)
    if contract is None:
        raise AppError("not_found", "合同不存在", 404)
    if contract.status != "draft":
        raise AppError("contract_not_draft", "只有草稿合同可以删除，已生效合同请终止或保留档案", 409)
    if await _has_attachments(db, "inventory_contract", contract_id):
        raise AppError("contract_has_attachments", "合同仍有附件，请先移除附件后再删除", 409)
    await record_audit(db, actor, "inventory.contract.delete", "inventory_contract", contract.id, contract.contract_no, before={"amount": contract.amount, "status": contract.status})
    await db.delete(contract)
    await db.commit()
    return {"deleted": True}


async def stats(db: AsyncSession, actor: Actor) -> dict:
    _require(actor, "inventory.materials")
    materials = (await db.execute(select(Material).where(Material.is_active.is_(True)))).scalars().all()
    contracts = (await db.execute(select(Contract).where(Contract.status != "terminated"))).scalars().all()
    low_stock = [m for m in materials if m.safety_stock > 0 and m.stock_qty <= m.safety_stock]
    return {
        "materials": len(materials),
        "low_stock": len(low_stock),
        "contracts": len(contracts),
        "contract_amount": float(sum(c.amount for c in contracts)),
    }
