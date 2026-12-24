from __future__ import annotations

from pydantic import BaseModel, Field


class TableCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str = ""
    fields: list[dict] = Field(default_factory=list)


class TableUpdate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str = ""
    fields: list[dict] = Field(default_factory=list)


class RecordCreate(BaseModel):
    data: dict = Field(default_factory=dict)


class RecordUpdate(BaseModel):
    data: dict = Field(default_factory=dict)
