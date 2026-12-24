from __future__ import annotations

import secrets
from datetime import datetime

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.actor import Actor
from app.core.errors import AppError, Forbidden
from app.core.security import hash_password, verify_password
from app.core.utils import utcnow
from app.modules.meeting import lk
from app.modules.meeting.models import Meeting, MeetingInvitation, Recording


def _require(actor: Actor, perm: str, level: str = "read") -> None:
    if not actor.can(perm, level):
        raise Forbidden(perm)


def _meeting_out(m: Meeting) -> dict:
    return {
        "id": m.id,
        "meeting_code": m.meeting_code,
        "title": m.title,
        "description": m.description,
        "owner_id": m.owner_id,
        "status": m.status,
        "scheduled_at": m.scheduled_at,
        "duration_minutes": m.duration_minutes,
        "room_name": m.room_name,
        "has_password": bool(m.password_hash),
        "allow_guest": m.allow_guest,
        "recording_enabled": m.recording_enabled,
        "created_at": m.created_at.isoformat() if m.created_at else None,
        "ended_at": m.ended_at.isoformat() if m.ended_at else None,
    }


def _recording_out(r: Recording) -> dict:
    return {
        "id": r.id,
        "meeting_id": r.meeting_id,
        "title": r.title,
        "file_url": r.file_url,
        "duration_seconds": r.duration_seconds,
        "status": r.status,
        "transcript": r.transcript,
        "summary": r.summary,
        "ai_status": r.ai_status,
        "created_at": r.created_at.isoformat() if r.created_at else None,
    }


async def _can_access(db: AsyncSession, actor: Actor, meeting: Meeting) -> bool:
    if actor.is_system_admin or meeting.owner_id == actor.user_id:
        return True
    if actor.can("meeting.manage", "read"):
        return True
    invited = (
        await db.execute(
            select(MeetingInvitation).where(
                MeetingInvitation.meeting_id == meeting.id,
                MeetingInvitation.user_id == actor.user_id,
            )
        )
    ).first()
    return invited is not None


async def _ensure_access(db: AsyncSession, actor: Actor, meeting: Meeting | None) -> Meeting:
    if meeting is None:
        raise AppError("not_found", "会议不存在", 404)
    if not await _can_access(db, actor, meeting):
        raise AppError("forbidden", "无权访问该会议", 403)
    return meeting


async def _new_meeting_code(db: AsyncSession) -> str:
    for _ in range(20):
        code = str(secrets.randbelow(900_000_000) + 100_000_000)
        exists = (await db.execute(select(Meeting).where(Meeting.meeting_code == code))).scalar_one_or_none()
        if exists is None:
            return code
    raise AppError("code_exhausted", "无法生成会议号，请重试", 500)


async def list_meetings(db: AsyncSession, actor: Actor) -> dict:
    _require(actor, "meeting.join")
    stmt = select(Meeting)
    if not (actor.is_system_admin or actor.can("meeting.manage", "read")):
        invited_ids = (
            await db.execute(select(MeetingInvitation.meeting_id).where(MeetingInvitation.user_id == actor.user_id))
        ).scalars().all()
        stmt = stmt.where(or_(Meeting.owner_id == actor.user_id, Meeting.id.in_(list(invited_ids))))
    rows = (await db.execute(stmt.order_by(Meeting.created_at.desc()).limit(100))).scalars().all()
    return {"items": [_meeting_out(m) for m in rows]}


async def create_meeting(db: AsyncSession, actor: Actor, payload) -> dict:
    _require(actor, "meeting.manage", "edit")
    code = await _new_meeting_code(db)
    meeting = Meeting(
        meeting_code=code,
        title=payload.title.strip(),
        description=payload.description,
        owner_id=actor.user_id,
        status="scheduled",
        scheduled_at=payload.scheduled_at,
        duration_minutes=payload.duration_minutes,
        room_name=f"ent-{code}",
        password_hash=hash_password(payload.password) if payload.password else "",
        allow_guest=payload.allow_guest,
        recording_enabled=payload.recording_enabled,
        settings={},
    )
    db.add(meeting)
    await db.flush()
    for user_id in payload.invite_user_ids:
        db.add(MeetingInvitation(meeting_id=meeting.id, user_id=user_id))
    await db.commit()
    await db.refresh(meeting)
    return _meeting_out(meeting)


async def get_meeting(db: AsyncSession, actor: Actor, meeting_id: str) -> dict:
    _require(actor, "meeting.join")
    meeting = await _ensure_access(db, actor, await db.get(Meeting, meeting_id))
    recordings = (
        await db.execute(select(Recording).where(Recording.meeting_id == meeting.id).order_by(Recording.created_at.desc()))
    ).scalars().all()
    invitations = (
        await db.execute(select(MeetingInvitation).where(MeetingInvitation.meeting_id == meeting.id))
    ).scalars().all()
    return {
        "meeting": _meeting_out(meeting),
        "recordings": [_recording_out(r) for r in recordings],
        "invitations": [{"id": i.id, "user_id": i.user_id, "email": i.email} for i in invitations],
    }


async def update_meeting(db: AsyncSession, actor: Actor, meeting_id: str, payload) -> dict:
    _require(actor, "meeting.manage", "edit")
    meeting = await _ensure_access(db, actor, await db.get(Meeting, meeting_id))
    if meeting.owner_id != actor.user_id and not actor.is_system_admin:
        raise AppError("forbidden", "只有主持人可以修改会议", 403)
    data = payload.model_dump(exclude_unset=True)
    for field in ("title", "description", "scheduled_at", "duration_minutes", "allow_guest", "recording_enabled", "status"):
        if field in data and data[field] is not None:
            setattr(meeting, field, data[field])
    if "password" in data and data["password"]:
        meeting.password_hash = hash_password(data["password"])
    await db.commit()
    await db.refresh(meeting)
    return _meeting_out(meeting)


async def end_meeting(db: AsyncSession, actor: Actor, meeting_id: str) -> dict:
    _require(actor, "meeting.manage", "edit")
    meeting = await _ensure_access(db, actor, await db.get(Meeting, meeting_id))
    if meeting.owner_id != actor.user_id and not actor.is_system_admin:
        raise AppError("forbidden", "只有主持人可以结束会议", 403)
    meeting.status = "ended"
    meeting.ended_at = utcnow()
    await db.commit()
    return _meeting_out(meeting)


async def join_meeting(db: AsyncSession, actor: Actor, meeting_id: str, password: str = "") -> dict:
    _require(actor, "meeting.join")
    meeting = await _ensure_access(db, actor, await db.get(Meeting, meeting_id))
    if meeting.status == "ended":
        raise AppError("meeting_ended", "会议已结束", 400)
    if meeting.password_hash and not verify_password(password, meeting.password_hash):
        raise AppError("password_required", "会议密码错误或未填写", 403)
    if meeting.status == "scheduled":
        meeting.status = "active"
        await db.commit()
    role = "host" if meeting.owner_id == actor.user_id else "participant"
    token: str | None = None
    configured = bool(settings_livekit_ready())
    if configured:
        try:
            token = await lk.issue_token_async(
                identity=actor.user_id,
                name=actor.display_name,
                room=meeting.room_name,
                role=role,
                meeting_code=meeting.meeting_code,
            )
        except Exception as exc:  # noqa: BLE001
            raise AppError("livekit_error", f"签发会议令牌失败：{exc}", 502) from exc
    return {
        "meeting": _meeting_out(meeting),
        "role": role,
        "livekit_url": settings_livekit_public_url(),
        "room_name": meeting.room_name,
        "token": token,
        "livekit_configured": configured,
    }


def settings_livekit_ready() -> bool:
    from app.core.config import settings

    return bool(settings.livekit_api_key and settings.livekit_api_secret)


def settings_livekit_public_url() -> str:
    from app.core.config import settings

    return settings.livekit_public_url


async def list_recordings(db: AsyncSession, actor: Actor, meeting_id: str) -> dict:
    _require(actor, "meeting.join")
    await _ensure_access(db, actor, await db.get(Meeting, meeting_id))
    rows = (
        await db.execute(select(Recording).where(Recording.meeting_id == meeting_id).order_by(Recording.created_at.desc()))
    ).scalars().all()
    return {"items": [_recording_out(r) for r in rows]}


async def add_recording(db: AsyncSession, actor: Actor, meeting_id: str, payload) -> dict:
    _require(actor, "meeting.manage", "edit")
    await _ensure_access(db, actor, await db.get(Meeting, meeting_id))
    recording = Recording(
        meeting_id=meeting_id,
        title=payload.title or "会议录制",
        file_url=payload.file_url,
        duration_seconds=payload.duration_seconds,
        status=payload.status,
        transcript=payload.transcript,
    )
    db.add(recording)
    await db.commit()
    await db.refresh(recording)
    return _recording_out(recording)


async def get_recording(db: AsyncSession, actor: Actor, recording_id: str) -> dict:
    _require(actor, "meeting.join")
    recording = await db.get(Recording, recording_id)
    if recording is None:
        raise AppError("not_found", "录制不存在", 404)
    await _ensure_access(db, actor, await db.get(Meeting, recording.meeting_id))
    return _recording_out(recording)


async def request_ai_minutes(db: AsyncSession, actor: Actor, recording_id: str) -> dict:
    """创建 AI 纪要任务（由 dsh 会议分析 Agent 消费，见 agent 工具 meeting_get_recording_context）。"""
    _require(actor, "meeting.manage", "edit")
    recording = await db.get(Recording, recording_id)
    if recording is None:
        raise AppError("not_found", "录制不存在", 404)
    await _ensure_access(db, actor, await db.get(Meeting, recording.meeting_id))
    if not recording.transcript.strip():
        raise AppError("no_transcript", "该录制还没有转写文本，无法生成纪要", 400)
    recording.ai_status = "pending"
    await db.commit()
    await db.refresh(recording)
    return _recording_out(recording)


async def save_minutes(db: AsyncSession, actor: Actor, recording_id: str, summary: str) -> dict:
    _require(actor, "meeting.manage", "edit")
    recording = await db.get(Recording, recording_id)
    if recording is None:
        raise AppError("not_found", "录制不存在", 404)
    recording.summary = summary
    recording.ai_status = "done"
    await db.commit()
    await db.refresh(recording)
    return _recording_out(recording)
