from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.actor import Actor
from app.core.db import get_db
from app.modules.iam.client_auth import exchange_client_handoff, issue_client_handoff, register_company
from app.modules.iam.deps import get_actor

router = APIRouter(tags=["client-auth"])


class CompanyRegisterRequest(BaseModel):
    company_name: str = Field(min_length=2, max_length=128)
    display_name: str = Field(min_length=1, max_length=128)
    email: str = Field(min_length=5, max_length=255)
    password: str = Field(min_length=8, max_length=128)


class HandoffExchangeRequest(BaseModel):
    ticket: str = Field(min_length=20, max_length=256)


@router.post("/public/register")
async def public_register(
    payload: CompanyRegisterRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict:
    return await register_company(db, payload.model_dump())


@router.post("/auth/client-handoff")
async def client_handoff(
    actor: Annotated[Actor, Depends(get_actor)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict:
    return await issue_client_handoff(db, actor)


@router.post("/auth/client-handoff/exchange")
async def client_handoff_exchange(
    payload: HandoffExchangeRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict:
    return await exchange_client_handoff(db, payload.ticket)
