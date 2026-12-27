from __future__ import annotations

from pydantic import BaseModel, Field


class KBCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str = ""
    is_private: bool = False
    visibility: str = "team"
    allow_external_model: bool = False


class DocumentCreate(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    content: str = Field(min_length=1)
    filename: str = ""
    content_type: str = "text/plain"
    ai_index: bool = True
    allow_external_model: bool = False


class KBUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = None
    visibility: str | None = None
    allow_external_model: bool | None = None


class DocumentUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=300)
    content: str | None = Field(default=None, min_length=1)
    ai_index: bool | None = None
    allow_external_model: bool | None = None
