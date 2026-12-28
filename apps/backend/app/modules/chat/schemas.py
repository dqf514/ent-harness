from __future__ import annotations

from pydantic import BaseModel, Field


class DirectCreate(BaseModel):
    user_id: str


class GroupCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str = ""
    member_ids: list[str] = Field(default_factory=list)


class GroupUpdate(BaseModel):
    name: str | None = None
    description: str | None = None


class MembersAdd(BaseModel):
    user_ids: list[str] = Field(min_length=1)


class MessageCreate(BaseModel):
    content: str = ""
    content_type: str = "text"
    reply_to_id: str | None = None
    mentions: list[str] = Field(default_factory=list)
    attachments: list[dict] = Field(default_factory=list)


class MessageUpdate(BaseModel):
    content: str = Field(min_length=1)


class PinUpdate(BaseModel):
    pinned: bool
