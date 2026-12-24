from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.actor import Actor
from app.core.db import get_db
from app.modules.datatable import service
from app.modules.datatable.schemas import RecordCreate, RecordUpdate, TableCreate, TableUpdate
from app.modules.iam.deps import get_actor

router = APIRouter(prefix="/data-tables", tags=["datatable"])


@router.get("")
async def list_tables(actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.list_tables(db, actor)


@router.post("")
async def create_table(
    payload: TableCreate,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await service.create_table(db, actor, payload)


@router.put("/{table_id}")
async def update_table(
    table_id: str,
    payload: TableUpdate,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await service.update_table(db, actor, table_id, payload)


@router.delete("/{table_id}")
async def delete_table(
    table_id: str,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await service.delete_table(db, actor, table_id)


@router.get("/{table_id}")
async def get_table(
    table_id: str,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await service.get_table(db, actor, table_id)


@router.post("/{table_id}/records")
async def add_record(
    table_id: str,
    payload: RecordCreate,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await service.add_record(db, actor, table_id, payload)


@router.patch("/{table_id}/records/{record_id}")
async def update_record(
    table_id: str,
    record_id: str,
    payload: RecordUpdate,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await service.update_record(db, actor, table_id, record_id, payload)


@router.delete("/{table_id}/records/{record_id}")
async def delete_record(
    table_id: str,
    record_id: str,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await service.delete_record(db, actor, table_id, record_id)
