from __future__ import annotations

from datetime import datetime
from uuid import uuid4

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.core.utils import utcnow


def new_id() -> str:
    return uuid4().hex


class MailAccount(Base):
    __tablename__ = "mail_accounts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("iam_users.id"), index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    email: Mapped[str] = mapped_column(String(320), nullable=False)
    protocol: Mapped[str] = mapped_column(String(16), default="imap", nullable=False)  # imap/pop3/exchange
    username: Mapped[str] = mapped_column(String(320), default="", nullable=False)
    host: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    port: Mapped[int] = mapped_column(Integer, default=993, nullable=False)
    use_ssl: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    smtp_host: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    smtp_port: Mapped[int] = mapped_column(Integer, default=465, nullable=False)
    smtp_security: Mapped[str] = mapped_column(String(16), default="ssl", nullable=False)  # ssl/starttls/none
    secret_enc: Mapped[str] = mapped_column(Text, default="", nullable=False)
    client_id: Mapped[str] = mapped_column(String(128), default="", nullable=False)
    tenant: Mapped[str] = mapped_column(String(128), default="common", nullable=False)
    access_token_enc: Mapped[str] = mapped_column(Text, default="", nullable=False)
    refresh_token_enc: Mapped[str] = mapped_column(Text, default="", nullable=False)
    token_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    syncing: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    last_sync_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str] = mapped_column(String(1000), default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class MailFolder(Base):
    __tablename__ = "mail_folders"
    __table_args__ = (UniqueConstraint("account_id", "parent_id", "name", name="uq_mail_folder_sibling"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    account_id: Mapped[str] = mapped_column(ForeignKey("mail_accounts.id"), index=True, nullable=False)
    user_id: Mapped[str] = mapped_column(ForeignKey("iam_users.id"), index=True, nullable=False)
    parent_id: Mapped[str | None] = mapped_column(ForeignKey("mail_folders.id"), nullable=True, index=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    kind: Mapped[str] = mapped_column(String(16), default="custom", nullable=False)
    remote_name: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class MailMessage(Base):
    __tablename__ = "mail_messages"
    __table_args__ = (UniqueConstraint("account_id", "folder_id", "remote_id", name="uq_mail_remote_message"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    account_id: Mapped[str] = mapped_column(ForeignKey("mail_accounts.id"), index=True, nullable=False)
    user_id: Mapped[str] = mapped_column(ForeignKey("iam_users.id"), index=True, nullable=False)
    folder_id: Mapped[str] = mapped_column(ForeignKey("mail_folders.id"), index=True, nullable=False)
    remote_id: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    internet_message_id: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    subject: Mapped[str] = mapped_column(String(1000), default="", nullable=False)
    from_address: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    from_name: Mapped[str] = mapped_column(String(300), default="", nullable=False)
    to_addresses: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    cc_addresses: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    bcc_addresses: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    text_body: Mapped[str] = mapped_column(Text, default="", nullable=False)
    html_body: Mapped[str] = mapped_column(Text, default="", nullable=False)
    snippet: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    is_read: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_starred: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_draft: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    allow_external_model: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    has_attachments: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    size: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    rule_names: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class MailAttachment(Base):
    __tablename__ = "mail_attachments"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    message_id: Mapped[str] = mapped_column(ForeignKey("mail_messages.id"), index=True, nullable=False)
    user_id: Mapped[str] = mapped_column(ForeignKey("iam_users.id"), index=True, nullable=False)
    original_name: Mapped[str] = mapped_column(String(300), nullable=False)
    stored_path: Mapped[str] = mapped_column(String(1000), nullable=False)
    content_type: Mapped[str] = mapped_column(String(150), default="application/octet-stream", nullable=False)
    size: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class MailRule(Base):
    __tablename__ = "mail_rules"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    account_id: Mapped[str] = mapped_column(ForeignKey("mail_accounts.id"), index=True, nullable=False)
    user_id: Mapped[str] = mapped_column(ForeignKey("iam_users.id"), index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    priority: Mapped[int] = mapped_column(Integer, default=100, nullable=False)
    conditions: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    actions: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
