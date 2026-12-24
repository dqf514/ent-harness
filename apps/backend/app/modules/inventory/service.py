from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.actor import Actor
from app.core.errors import AppError, Forbidden
from app.modules.inventory.models import Contract, Material, Partner
from app.modules.inventory.schemas import ContractCreate, MaterialCreate, MaterialUpdate, PartnerCreate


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
        "created_at": m.created_at.isoformat() if m.created_at else None,
    }


def _partner_out(p: Partner) -> dict:
    return {
        "id": p.id,
        "name": p.name,
        "partner_type": p.partner_type,
        "contact_name": p.contact_name,
        "phone": p.phone,
        "email": p.email,
        "crm_customer_id": p.crm_customer_id,
    }


def _contract_out(c: Contract) -> dict:
    return {
        "id": c.id,
        "contract_no": c.contract_no,
        "title": c.title,
        "partner_id": c.partner_id,
        "crm_customer_id": c.crm_customer_id,
        "amount": c.amount,
        "status": c.status,
        "start_date": c.start_date,
        "end_date": c.end_date,
        "created_at": c.created_at.isoformat() if c.created_at else None,
    }


async def list_materials(db: AsyncSession, actor: Actor, q: str = "") -> dict:
    _require(actor, "inventory.materials")
    stmt = select(Material).order_by(Material.code)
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
    await db.commit()
    await db.refresh(material)
    return _material_out(material)


async def update_material(db: AsyncSession, actor: Actor, material_id: str, payload: MaterialUpdate) -> dict:
    _require(actor, "inventory.materials", "edit")
    material = await db.get(Material, material_id)
    if material is None:
        raise AppError("not_found", "物料不存在", 404)
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(material, field, value)
    await db.commit()
    await db.refresh(material)
    return _material_out(material)


async def list_partners(db: AsyncSession, actor: Actor) -> dict:
    _require(actor, "inventory.partners")
    rows = (await db.execute(select(Partner).order_by(Partner.name))).scalars().all()
    return {"items": [_partner_out(p) for p in rows]}


async def create_partner(db: AsyncSession, actor: Actor, payload: PartnerCreate) -> dict:
    _require(actor, "inventory.partners", "edit")
    partner = Partner(**payload.model_dump())
    db.add(partner)
    await db.commit()
    await db.refresh(partner)
    return _partner_out(partner)


async def list_contracts(db: AsyncSession, actor: Actor) -> dict:
    _require(actor, "inventory.contracts")
    rows = (await db.execute(select(Contract).order_by(Contract.created_at.desc()))).scalars().all()
    return {"items": [_contract_out(c) for c in rows]}


async def create_contract(db: AsyncSession, actor: Actor, payload: ContractCreate) -> dict:
    _require(actor, "inventory.contracts", "edit")
    exists = (await db.execute(select(Contract).where(Contract.contract_no == payload.contract_no))).scalar_one_or_none()
    if exists is not None:
        raise AppError("contract_exists", "合同编号已存在", 409)
    contract = Contract(**payload.model_dump(), created_by=actor.user_id)
    db.add(contract)
    await db.commit()
    await db.refresh(contract)
    return _contract_out(contract)


async def stats(db: AsyncSession, actor: Actor) -> dict:
    _require(actor, "inventory.materials")
    materials = (await db.execute(select(Material))).scalars().all()
    contracts = (await db.execute(select(Contract))).scalars().all()
    low_stock = [m for m in materials if m.safety_stock > 0 and m.stock_qty <= m.safety_stock]
    return {
        "materials": len(materials),
        "low_stock": len(low_stock),
        "contracts": len(contracts),
        "contract_amount": float(sum(c.amount for c in contracts)),
    }
