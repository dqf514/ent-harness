from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.actor import Actor
from app.core.db import get_db
from app.modules.iam.deps import get_actor
from app.modules.platform import audit

router = APIRouter(prefix="/platform/audit", tags=["platform-audit"])


@router.get("/events")
async def events(
    actor: Annotated[Actor, Depends(get_actor)],
    db: Annotated[AsyncSession, Depends(get_db)],
    actor_id: str = Query(default=""),
    action: str = Query(default=""),
    resource_type: str = Query(default=""),
    resource_id: str = Query(default=""),
    start: str = Query(default=""),
    end: str = Query(default=""),
    limit: int = Query(default=100, ge=1, le=500),
) -> dict:
    return await audit.list_events(
        db, actor, actor_id=actor_id, action=action, resource_type=resource_type,
        resource_id=resource_id, start=start, end=end, limit=limit,
    )


@router.get("/verify")
async def verify(
    actor: Annotated[Actor, Depends(get_actor)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict:
    return await audit.verify_chain(db, actor)


@router.get("/export")
async def export_events(
    actor: Annotated[Actor, Depends(get_actor)],
    db: Annotated[AsyncSession, Depends(get_db)],
    actor_id: str = Query(default=""),
    action: str = Query(default=""),
    resource_type: str = Query(default=""),
    resource_id: str = Query(default=""),
    start: str = Query(default=""),
    end: str = Query(default=""),
) -> Response:
    content = await audit.export_csv(
        db, actor, actor_id=actor_id, action=action, resource_type=resource_type,
        resource_id=resource_id, start=start, end=end,
    )
    return Response(
        content,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": "attachment; filename=ent-audit-events.csv"},
    )
