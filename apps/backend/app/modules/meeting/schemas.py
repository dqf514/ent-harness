from __future__ import annotations

from pydantic import BaseModel, Field


class MeetingCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str = ""
    scheduled_at: str = ""
    duration_minutes: int = 60
    password: str = ""
    allow_guest: bool = True
    recording_enabled: bool = False
    invite_user_ids: list[str] = Field(default_factory=list)


class MeetingUpdate(BaseModel):
    title: str | None = None
    description: str | None = None
    scheduled_at: str | None = None
    duration_minutes: int | None = None
    password: str | None = None
    allow_guest: bool | None = None
    recording_enabled: bool | None = None
    status: str | None = None


class JoinRequest(BaseModel):
    password: str = ""


class JoinByCodeRequest(BaseModel):
    meeting_code: str = Field(min_length=6, max_length=16)
    password: str = ""


class RecordingCreate(BaseModel):
    title: str = ""
    file_url: str = ""
    duration_seconds: int = 0
    status: str = "ready"
    transcript: str = ""


class MinutesRequest(BaseModel):
    summary: str
