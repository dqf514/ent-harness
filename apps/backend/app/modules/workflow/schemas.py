from __future__ import annotations

from pydantic import BaseModel, Field


class DefinitionCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str = ""
    category: str = "通用"
    graph: dict = Field(default_factory=dict)
    form_schema: list = Field(default_factory=list)
    status: str = "draft"


class DefinitionUpdate(BaseModel):
    name: str | None = None
    description: str | None = None
    category: str | None = None
    graph: dict | None = None
    form_schema: list | None = None
    status: str | None = None


class InstanceStart(BaseModel):
    definition_id: str
    title: str = Field(min_length=1, max_length=300)
    form_data: dict = Field(default_factory=dict)


class TaskDecision(BaseModel):
    approve: bool = True
    comment: str = ""
