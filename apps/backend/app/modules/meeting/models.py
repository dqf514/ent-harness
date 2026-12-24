from __future__ import annotations

from datetime import datetime
from uuid import uuid4

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.core.utils import utcnow


def new_id() -> str:
    return uuid4().hex


class Meeting(Base):
    __tablename__ = "meeting_meetings"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    meeting_code: Mapped[str] = mapped_column(String(16), unique=True, index=True, nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    owner_id: Mapped[str] = mapped_column(ForeignKey("iam_users.id"), index=True, nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="scheduled", index=True, nullable=False)  # scheduled/active/ended
    scheduled_at: Mapped[str] = mapped_column(String(32), default="", nullable=False)
    duration_minutes: Mapped[int] = mapped_column(Integer, default=60, nullable=False)
    room_name: Mapped[str] = mapped_column(String(64), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    allow_guest: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    recording_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    settings: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class MeetingInvitation(Base):
    __tablename__ = "meeting_invitations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    meeting_id: Mapped[str] = mapped_column(ForeignKey("meeting_meetings.id"), index=True, nullable=False)
    user_id: Mapped[str | None] = mapped_column(ForeignKey("iam_users.id"), nullable=True)
    email: Mapped[str] = mapped_column(String(320), default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Recording(Base):
    __tablename__ = "meeting_recordings"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    meeting_id: Mapped[str] = mapped_column(ForeignKey("meeting_meetings.id"), index=True, nullable=False)
    title: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    file_url: Mapped[str] = mapped_column(String(512), default="", nullable=False)
    duration_seconds: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="ready", nullable=False)  # recording/processing/ready/failed
    transcript: Mapped[str] = mapped_column(Text, default="", nullable=False)
    summary: Mapped[str] = mapped_column(Text, default="", nullable=False)
    ai_status: Mapped[str] = mapped_column(String(16), default="idle", nullable=False)  # idle/pending/done/failed
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
