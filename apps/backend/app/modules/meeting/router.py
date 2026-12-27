from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.actor import Actor
from app.core.db import get_db
from app.modules.iam.deps import get_actor
from app.modules.meeting import service
from app.modules.meeting.schemas import (
    JoinRequest,
    JoinByCodeRequest,
    MeetingCreate,
    MeetingUpdate,
    MinutesRequest,
    RecordingCreate,
)

router = APIRouter(prefix="/meeting", tags=["meeting"])


@router.get("/sso/ticket")
async def issue_sso_ticket(actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.issue_meeting_sso_ticket(db, actor)


@router.get("/health")
async def meeting_health(actor: Actor = Depends(get_actor)) -> dict:
    return await service.livekit_status(actor)


@router.post("/join-code")
async def join_by_code(
    payload: JoinByCodeRequest,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await service.join_meeting_by_code(db, actor, payload.meeting_code, payload.password)


@router.get("/meetings")
async def list_meetings(actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.list_meetings(db, actor)


@router.post("/meetings")
async def create_meeting(
    payload: MeetingCreate,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await service.create_meeting(db, actor, payload)


@router.get("/meetings/{meeting_id}")
async def get_meeting(
    meeting_id: str,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await service.get_meeting(db, actor, meeting_id)


@router.patch("/meetings/{meeting_id}")
async def update_meeting(
    meeting_id: str,
    payload: MeetingUpdate,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await service.update_meeting(db, actor, meeting_id, payload)


@router.post("/meetings/{meeting_id}/end")
async def end_meeting(
    meeting_id: str,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await service.end_meeting(db, actor, meeting_id)


@router.post("/meetings/{meeting_id}/join")
async def join_meeting(
    meeting_id: str,
    payload: JoinRequest,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await service.join_meeting(db, actor, meeting_id, payload.password)


@router.get("/meetings/{meeting_id}/recordings")
async def list_recordings(
    meeting_id: str,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await service.list_recordings(db, actor, meeting_id)


@router.post("/meetings/{meeting_id}/recordings")
async def add_recording(
    meeting_id: str,
    payload: RecordingCreate,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await service.add_recording(db, actor, meeting_id, payload)


@router.get("/recordings/{recording_id}")
async def get_recording(
    recording_id: str,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await service.get_recording(db, actor, recording_id)


@router.post("/recordings/{recording_id}/ai")
async def request_ai_minutes(
    recording_id: str,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await service.request_ai_minutes(db, actor, recording_id)


@router.put("/recordings/{recording_id}/minutes")
async def save_minutes(
    recording_id: str,
    payload: MinutesRequest,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await service.save_minutes(db, actor, recording_id, payload.summary)
