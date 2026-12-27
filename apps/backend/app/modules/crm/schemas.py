from __future__ import annotations

from pydantic import BaseModel, Field


class CustomerCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    industry: str = ""
    contact_name: str = ""
    contact_phone: str = ""
    contact_email: str = ""
    status: str = "lead"
    is_private: bool = False
    tags: list[str] = Field(default_factory=list)
    notes: str = ""


class CustomerUpdate(BaseModel):
    name: str | None = None
    industry: str | None = None
    contact_name: str | None = None
    contact_phone: str | None = None
    contact_email: str | None = None
    status: str | None = None
    is_private: bool | None = None
    tags: list[str] | None = None
    notes: str | None = None


class FollowUpCreate(BaseModel):
    content: str = Field(min_length=1)
    next_step: str = ""
    contact_id: str | None = None


class OpportunityCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    amount: float = Field(default=0.0, ge=0)
    stage: str = "lead"
    expected_close_date: str = ""


class OpportunityUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    amount: float | None = Field(default=None, ge=0)
    stage: str | None = None
    expected_close_date: str | None = None


class TaskCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str = ""
    due_date: str = ""
    customer_id: str | None = None
    assignee_id: str | None = None


class TaskUpdate(BaseModel):
    title: str | None = None
    description: str | None = None
    due_date: str | None = None
    status: str | None = None
    assignee_id: str | None = None
