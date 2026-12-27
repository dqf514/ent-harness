from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.actor import Actor
from app.core.contact_schemas import ContactCreate, ContactUpdate
from app.core.db import get_db
from app.modules.crm import contact_service, service
from app.modules.crm.schemas import (
    CustomerCreate,
    CustomerUpdate,
    FollowUpCreate,
    OpportunityCreate,
    OpportunityUpdate,
    TaskCreate,
    TaskUpdate,
)
from app.modules.iam.deps import get_actor

router = APIRouter(prefix="/crm", tags=["crm"])


@router.get("/customers")
async def list_customers(
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
    q: str = Query(default=""),
    status: str = Query(default=""),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> dict:
    return await service.list_customers(db, actor, q=q, status=status, limit=limit, offset=offset)


@router.post("/customers")
async def create_customer(
    payload: CustomerCreate,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await service.create_customer(db, actor, payload)


@router.get("/customers/{customer_id}")
async def get_customer(
    customer_id: str,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await service.get_customer(db, actor, customer_id)


@router.get("/customers/{customer_id}/contacts")
async def list_customer_contacts(customer_id: str, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await contact_service.list_contacts(db, actor, customer_id)


@router.post("/customers/{customer_id}/contacts")
async def create_customer_contact(customer_id: str, payload: ContactCreate, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await contact_service.create_contact(db, actor, customer_id, payload)


@router.patch("/contacts/{contact_id}")
async def update_customer_contact(contact_id: str, payload: ContactUpdate, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await contact_service.update_contact(db, actor, contact_id, payload)


@router.delete("/contacts/{contact_id}")
async def delete_customer_contact(contact_id: str, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await contact_service.delete_contact(db, actor, contact_id)


@router.get("/customers/{customer_id}/360")
async def customer_360(
    customer_id: str,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await service.customer_360(db, actor, customer_id)


@router.patch("/customers/{customer_id}")
async def update_customer(
    customer_id: str,
    payload: CustomerUpdate,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await service.update_customer(db, actor, customer_id, payload)


@router.delete("/customers/{customer_id}")
async def delete_customer(
    customer_id: str,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await service.delete_customer(db, actor, customer_id)


@router.post("/customers/{customer_id}/followups")
async def add_followup(
    customer_id: str,
    payload: FollowUpCreate,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await service.add_followup(db, actor, customer_id, payload)


@router.patch("/followups/{followup_id}")
async def update_followup(
    followup_id: str,
    payload: FollowUpCreate,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await service.update_followup(db, actor, followup_id, payload)


@router.delete("/followups/{followup_id}")
async def delete_followup(
    followup_id: str,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await service.delete_followup(db, actor, followup_id)


@router.post("/customers/{customer_id}/opportunities")
async def add_opportunity(
    customer_id: str,
    payload: OpportunityCreate,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await service.add_opportunity(db, actor, customer_id, payload)


@router.patch("/opportunities/{opportunity_id}")
async def update_opportunity(
    opportunity_id: str,
    payload: OpportunityUpdate,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await service.update_opportunity(db, actor, opportunity_id, payload)


@router.delete("/opportunities/{opportunity_id}")
async def delete_opportunity(
    opportunity_id: str,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await service.delete_opportunity(db, actor, opportunity_id)


@router.get("/tasks")
async def list_tasks(
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
    status: str = Query(default=""),
) -> dict:
    return await service.list_tasks(db, actor, status=status)


@router.post("/tasks")
async def create_task(
    payload: TaskCreate,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await service.create_task(db, actor, payload)


@router.patch("/tasks/{task_id}")
async def update_task(
    task_id: str,
    payload: TaskUpdate,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await service.update_task(db, actor, task_id, payload)


@router.delete("/tasks/{task_id}")
async def delete_task(
    task_id: str,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await service.delete_task(db, actor, task_id)


@router.get("/stats")
async def stats(actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.stats(db, actor)
