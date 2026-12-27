from __future__ import annotations

from datetime import datetime
from uuid import uuid4

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.core.utils import utcnow


class Attachment(Base):
    __tablename__ = "core_attachments"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: uuid4().hex)
    resource_type: Mapped[str] = mapped_column(String(48), index=True, nullable=False)
    resource_id: Mapped[str] = mapped_column(String(36), index=True, nullable=False)
    category: Mapped[str] = mapped_column(String(48), default="general", nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    original_name: Mapped[str] = mapped_column(String(300), nullable=False)
    stored_path: Mapped[str] = mapped_column(String(600), nullable=False)
    content_type: Mapped[str] = mapped_column(String(120), default="application/octet-stream", nullable=False)
    text_content: Mapped[str] = mapped_column(Text, default="", nullable=False)
    parse_status: Mapped[str] = mapped_column(String(20), default="pending", nullable=False)
    extraction_method: Mapped[str] = mapped_column(String(32), default="", nullable=False)
    parse_message: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    visibility: Mapped[str] = mapped_column(String(16), default="resource", nullable=False)
    ai_index: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    allow_external_model: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    size: Mapped[int] = mapped_column(Integer, nullable=False)
    uploaded_by: Mapped[str] = mapped_column(String(36), index=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


class AttachmentChunk(Base):
    __tablename__ = "core_attachment_chunks"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: uuid4().hex)
    attachment_id: Mapped[str] = mapped_column(ForeignKey("core_attachments.id"), index=True, nullable=False)
    idx: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
