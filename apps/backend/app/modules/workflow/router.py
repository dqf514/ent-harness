from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.actor import Actor
from app.core.db import get_db
from app.modules.iam.deps import get_actor
from app.modules.workflow import service
from app.modules.workflow.schemas import DefinitionCreate, DefinitionUpdate, InstanceCancel, InstanceStart, TaskDecision

router = APIRouter(prefix="/workflow", tags=["workflow"])


class TemplateInstantiateRequest(BaseModel):
    name: str = ""


class AddSignRequest(BaseModel):
    user_id: str
    mode: str = "before"


class ResubmitRequest(BaseModel):
    title: str = ""
    form_data: dict | None = None


@router.get("/templates/catalog")
async def template_catalog(actor: Actor = Depends(get_actor)) -> dict:
    from app.modules.workflow.templates import catalog

    return {"items": catalog()}


@router.post("/templates/{template_id}/create")
async def instantiate_template(
    template_id: str,
    payload: TemplateInstantiateRequest,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    from app.modules.workflow.templates import instantiate

    return await instantiate(db, actor, template_id, payload.name)


@router.post("/data-options")
async def form_data_options(
    schema: list[dict],
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await service.data_options(db, actor, schema)


@router.get("/definitions")
async def list_definitions(actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.list_definitions(db, actor)


@router.post("/definitions")
async def create_definition(
    payload: DefinitionCreate,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await service.create_definition(db, actor, payload)


@router.get("/definitions/{definition_id}")
async def get_definition(
    definition_id: str,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await service.get_definition(db, actor, definition_id)


@router.put("/definitions/{definition_id}")
async def update_definition(
    definition_id: str,
    payload: DefinitionUpdate,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await service.update_definition(db, actor, definition_id, payload)


@router.post("/instances")
async def start_instance(
    payload: InstanceStart,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await service.start_instance(db, actor, payload)


@router.get("/instances")
async def list_instances(
    scope: str = Query(default="mine"),
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await service.list_instances(db, actor, scope=scope)


@router.get("/instances/{instance_id}")
async def get_instance(
    instance_id: str,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await service.get_instance(db, actor, instance_id)


@router.get("/tasks")
async def list_tasks(
    status: str = Query(default="pending"),
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await service.list_tasks(db, actor, status=status)


@router.post("/tasks/{task_id}/decide")
async def decide_task(
    task_id: str,
    payload: TaskDecision,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await service.decide_task(db, actor, task_id, payload)


@router.post("/tasks/{task_id}/add-sign")
async def add_sign(
    task_id: str,
    payload: AddSignRequest,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await service.add_sign(db, actor, task_id, payload.user_id, payload.mode)


@router.post("/instances/{instance_id}/resubmit")
async def resubmit_instance(
    instance_id: str,
    payload: ResubmitRequest,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await service.resubmit_instance(db, actor, instance_id, payload.title, payload.form_data)


@router.get("/assignee-options")
async def assignee_options(actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.list_assignee_options(db, actor)


@router.get("/assignable-users")
async def assignable_users(actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.list_assignable_users(db, actor)


@router.post("/instances/{instance_id}/cancel")
async def cancel_instance(
    instance_id: str,
    payload: InstanceCancel,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await service.cancel_instance(db, actor, instance_id, payload.reason)


@router.get("/stats")
async def stats(actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.workflow_stats(db, actor)
