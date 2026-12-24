from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.actor import Actor
from app.core.db import get_db
from app.modules.iam.deps import get_actor
from app.modules.platform import mailer, setup_service

router = APIRouter(tags=["platform-setup"])


class CompanySetupPayload(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    code: str = ""
    app_name: str = "Ent Harness"
    public_base_url: str
    display_name: str = ""
    email: str = ""
    new_password: str = ""


class DepartmentPayload(BaseModel):
    name: str = Field(min_length=1, max_length=128)


class SetupUserPayload(BaseModel):
    username: str
    display_name: str = ""
    email: str = ""
    password: str = ""
    send_invite: bool = False


class OrganizationSetupPayload(BaseModel):
    departments: list[DepartmentPayload] = Field(default_factory=list)
    users: list[SetupUserPayload] = Field(default_factory=list)


class FinanceSetupPayload(BaseModel):
    name: str = "默认账套"
    code: str = "DEFAULT"
    currency: str = "CNY"
    fiscal_year_start_month: int = Field(default=1, ge=1, le=12)
    voucher_prefix: str = "记"


class SmtpPayload(BaseModel):
    host: str = ""
    port: int = 587
    security: str = "starttls"
    username: str = ""
    password: str = ""
    from_email: str = ""
    from_name: str = ""


class SmtpTestPayload(BaseModel):
    recipient: str = ""


@router.get("/platform/setup/status")
async def setup_status(
    actor: Annotated[Actor, Depends(get_actor)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict:
    return await setup_service.setup_status(db, actor)


@router.post("/platform/setup/company")
async def setup_company(
    payload: CompanySetupPayload,
    actor: Annotated[Actor, Depends(get_actor)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict:
    return await setup_service.save_company(db, actor, payload.model_dump())


@router.post("/platform/setup/organization")
async def setup_organization(
    payload: OrganizationSetupPayload,
    actor: Annotated[Actor, Depends(get_actor)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict:
    return await setup_service.save_organization(db, actor, payload.model_dump())


@router.post("/platform/setup/finance")
async def setup_finance(
    payload: FinanceSetupPayload,
    actor: Annotated[Actor, Depends(get_actor)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict:
    return await setup_service.save_finance_setup(db, actor, payload.model_dump())


@router.post("/platform/setup/complete")
async def setup_complete(
    actor: Annotated[Actor, Depends(get_actor)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict:
    return await setup_service.complete_setup(db, actor)


@router.post("/platform/setup/reset")
async def setup_reset(
    actor: Annotated[Actor, Depends(get_actor)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict:
    return await setup_service.reset_setup(db, actor)


@router.get("/platform/settings/smtp")
async def get_smtp(
    actor: Annotated[Actor, Depends(get_actor)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict:
    setup_service._admin(actor)
    return await mailer.get_smtp_config(db)


@router.put("/platform/settings/smtp")
async def save_smtp(
    payload: SmtpPayload,
    actor: Annotated[Actor, Depends(get_actor)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict:
    setup_service._admin(actor)
    return await mailer.save_smtp_config(db, payload.model_dump(exclude_unset=True))


@router.post("/platform/settings/smtp/test")
async def test_smtp(
    payload: SmtpTestPayload,
    actor: Annotated[Actor, Depends(get_actor)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict:
    setup_service._admin(actor)
    return await mailer.test_smtp(db, payload.recipient.strip() or None)
