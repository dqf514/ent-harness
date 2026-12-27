from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.actor import Actor
from app.core.db import get_db
from app.modules.iam.deps import get_actor
from app.modules.reports import service

router = APIRouter(prefix="/reports", tags=["reports"])


@router.get("/executive")
async def executive(actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.executive_report(db, actor)


@router.get("/executive/brief")
async def brief(actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    report = await service.executive_report(db, actor)
    return {"report": report, "text": service.management_brief(report)}
