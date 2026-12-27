from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.actor import Actor
from app.core.contact_schemas import ContactCreate, ContactUpdate
from app.core.db import get_db
from app.modules.iam.deps import get_actor
from app.modules.inventory import contact_service, service
from app.modules.inventory.schemas import (
    ContractCreate,
    ContractUpdate,
    MaterialCreate,
    MaterialUpdate,
    PartnerCreate,
    PartnerUpdate,
)

router = APIRouter(prefix="/inventory", tags=["inventory"])


@router.get("/materials")
async def list_materials(
    q: str = Query(default=""),
    include_inactive: bool = Query(default=False),
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await service.list_materials(db, actor, q=q, include_inactive=include_inactive)


@router.post("/materials")
async def create_material(
    payload: MaterialCreate,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await service.create_material(db, actor, payload)


@router.patch("/materials/{material_id}")
async def update_material(
    material_id: str,
    payload: MaterialUpdate,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await service.update_material(db, actor, material_id, payload)


@router.delete("/materials/{material_id}")
async def delete_material(
    material_id: str,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await service.delete_material(db, actor, material_id)


@router.get("/partners")
async def list_partners(
    include_inactive: bool = Query(default=False),
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await service.list_partners(db, actor, include_inactive=include_inactive)


@router.post("/partners")
async def create_partner(
    payload: PartnerCreate,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await service.create_partner(db, actor, payload)


@router.patch("/partners/{partner_id}")
async def update_partner(
    partner_id: str,
    payload: PartnerUpdate,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await service.update_partner(db, actor, partner_id, payload)


@router.delete("/partners/{partner_id}")
async def delete_partner(
    partner_id: str,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await service.delete_partner(db, actor, partner_id)


@router.get("/partners/{partner_id}/contacts")
async def list_partner_contacts(partner_id: str, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await contact_service.list_contacts(db, actor, partner_id)


@router.post("/partners/{partner_id}/contacts")
async def create_partner_contact(partner_id: str, payload: ContactCreate, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await contact_service.create_contact(db, actor, partner_id, payload)


@router.patch("/contacts/{contact_id}")
async def update_partner_contact(contact_id: str, payload: ContactUpdate, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await contact_service.update_contact(db, actor, contact_id, payload)


@router.delete("/contacts/{contact_id}")
async def delete_partner_contact(contact_id: str, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await contact_service.delete_contact(db, actor, contact_id)


@router.get("/contracts")
async def list_contracts(actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.list_contracts(db, actor)


@router.post("/contracts")
async def create_contract(
    payload: ContractCreate,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await service.create_contract(db, actor, payload)


@router.patch("/contracts/{contract_id}")
async def update_contract(
    contract_id: str,
    payload: ContractUpdate,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await service.update_contract(db, actor, contract_id, payload)


@router.delete("/contracts/{contract_id}")
async def delete_contract(
    contract_id: str,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await service.delete_contract(db, actor, contract_id)


@router.get("/stats")
async def stats(actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.stats(db, actor)
