from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.actor import Actor
from app.core.db import get_db
from app.modules.iam.deps import get_actor
from app.modules.iam.profile_schemas import ProfileUpdate
from app.modules.iam import profile_service

router = APIRouter(prefix="/iam", tags=["iam-profile"])


@router.get("/profile")
async def get_profile(actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await profile_service.get_profile(db, actor)


@router.put("/profile")
async def save_profile(
    payload: ProfileUpdate,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await profile_service.save_profile(db, actor, payload)
