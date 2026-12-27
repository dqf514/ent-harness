from __future__ import annotations

from datetime import datetime
from uuid import uuid4

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.core.utils import utcnow


def new_id() -> str:
    return uuid4().hex


class WorkflowDefinition(Base):
    __tablename__ = "wf_definitions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    category: Mapped[str] = mapped_column(String(64), default="通用", nullable=False)
    graph: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    form_schema: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    settings: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="draft", index=True, nullable=False)  # draft/published/archived
    owner_id: Mapped[str] = mapped_column(ForeignKey("iam_users.id"), index=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class WorkflowInstance(Base):
    __tablename__ = "wf_instances"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    display_no: Mapped[str] = mapped_column(String(32), unique=True, index=True, nullable=False)
    definition_id: Mapped[str] = mapped_column(ForeignKey("wf_definitions.id"), index=True, nullable=False)
    definition_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    definition_snapshot: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    form_schema_snapshot: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    definition_settings: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    form_data: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    variables: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="running", index=True, nullable=False)  # running/approved/rejected/cancelled
    current_node_ids: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    created_by: Mapped[str] = mapped_column(ForeignKey("iam_users.id"), index=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class WorkflowTask(Base):
    __tablename__ = "wf_tasks"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    instance_id: Mapped[str] = mapped_column(ForeignKey("wf_instances.id"), index=True, nullable=False)
    node_id: Mapped[str] = mapped_column(String(64), nullable=False)
    node_name: Mapped[str] = mapped_column(String(128), default="", nullable=False)
    assignee_id: Mapped[str] = mapped_column(ForeignKey("iam_users.id"), index=True, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="pending", index=True, nullable=False)  # pending/done/skipped
    decision: Mapped[str] = mapped_column(String(20), default="", nullable=False)  # approved/rejected
    comment: Mapped[str] = mapped_column(Text, default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class WorkflowTimeline(Base):
    __tablename__ = "wf_timeline"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    instance_id: Mapped[str] = mapped_column(ForeignKey("wf_instances.id"), index=True, nullable=False)
    node_id: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    node_name: Mapped[str] = mapped_column(String(128), default="", nullable=False)
    action: Mapped[str] = mapped_column(String(32), nullable=False)
    actor_id: Mapped[str] = mapped_column(ForeignKey("iam_users.id"), nullable=False)
    comment: Mapped[str] = mapped_column(Text, default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
