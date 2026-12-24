from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.actor import Actor
from app.core.db import get_db
from app.modules.iam import org_service
from app.modules.iam.deps import get_actor

router = APIRouter(tags=["iam-org"])


class CompanyPayload(BaseModel):
    name: str = Field(min_length=1)
    code: str = ""
    is_active: bool = True


class DepartmentPayload(BaseModel):
    company_id: str
    name: str = Field(min_length=1)
    parent_id: str | None = None
    sort_order: int = 0
    is_active: bool = True


class DepartmentUpdatePayload(BaseModel):
    name: str = Field(min_length=1)
    parent_id: str | None = None
    sort_order: int = 0
    is_active: bool = True


class MembershipPayload(BaseModel):
    company_id: str
    department_id: str
    user_id: str
    is_primary: bool = False


@router.get("/iam/org")
async def list_org(
    actor: Annotated[Actor, Depends(get_actor)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict:
    return await org_service.list_org(db, actor)


@router.post("/iam/org/companies")
async def create_company(
    payload: CompanyPayload,
    actor: Annotated[Actor, Depends(get_actor)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict:
    return await org_service.create_company(db, actor, payload.name, payload.code)


@router.put("/iam/org/companies/{company_id}")
async def update_company(
    company_id: str,
    payload: CompanyPayload,
    actor: Annotated[Actor, Depends(get_actor)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict:
    return await org_service.update_company(db, actor, company_id, payload.name, payload.code, payload.is_active)


@router.delete("/iam/org/companies/{company_id}")
async def delete_company(
    company_id: str,
    actor: Annotated[Actor, Depends(get_actor)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict:
    return await org_service.delete_company(db, actor, company_id)


@router.post("/iam/org/departments")
async def create_department(
    payload: DepartmentPayload,
    actor: Annotated[Actor, Depends(get_actor)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict:
    return await org_service.create_department(
        db, actor, payload.company_id, payload.name, payload.parent_id, payload.sort_order
    )


@router.put("/iam/org/departments/{dept_id}")
async def update_department(
    dept_id: str,
    payload: DepartmentUpdatePayload,
    actor: Annotated[Actor, Depends(get_actor)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict:
    return await org_service.update_department(
        db, actor, dept_id, payload.name, payload.parent_id, payload.sort_order, payload.is_active
    )


@router.delete("/iam/org/departments/{dept_id}")
async def delete_department(
    dept_id: str,
    actor: Annotated[Actor, Depends(get_actor)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict:
    return await org_service.delete_department(db, actor, dept_id)


@router.post("/iam/org/memberships")
async def assign_member(
    payload: MembershipPayload,
    actor: Annotated[Actor, Depends(get_actor)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict:
    return await org_service.assign_member(
        db, actor, payload.company_id, payload.department_id, payload.user_id, payload.is_primary
    )


@router.delete("/iam/org/memberships/{membership_id}")
async def remove_membership(
    membership_id: str,
    actor: Annotated[Actor, Depends(get_actor)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict:
    return await org_service.remove_membership(db, actor, membership_id)


@router.put("/iam/org/memberships/{membership_id}/primary")
async def set_primary(
    membership_id: str,
    actor: Annotated[Actor, Depends(get_actor)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict:
    return await org_service.set_primary_membership(db, actor, membership_id)
