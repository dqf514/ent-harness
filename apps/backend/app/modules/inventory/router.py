from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.actor import Actor
from app.core.db import get_db
from app.modules.iam.deps import get_actor
from app.modules.inventory import service
from app.modules.inventory.schemas import ContractCreate, MaterialCreate, MaterialUpdate, PartnerCreate

router = APIRouter(prefix="/inventory", tags=["inventory"])


@router.get("/materials")
async def list_materials(
    q: str = Query(default=""),
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await service.list_materials(db, actor, q=q)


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


@router.get("/partners")
async def list_partners(actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.list_partners(db, actor)


@router.post("/partners")
async def create_partner(
    payload: PartnerCreate,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await service.create_partner(db, actor, payload)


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


@router.get("/stats")
async def stats(actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.stats(db, actor)
