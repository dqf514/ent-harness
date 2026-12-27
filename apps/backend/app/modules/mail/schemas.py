from __future__ import annotations

from pydantic import BaseModel, Field


class MailAccountCreate(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    email: str = Field(min_length=3, max_length=320)
    protocol: str = "imap"
    username: str = ""
    host: str = ""
    port: int = 993
    use_ssl: bool = True
    smtp_host: str = ""
    smtp_port: int = 465
    smtp_security: str = "ssl"
    password: str = ""
    client_id: str = ""
    tenant: str = "common"
    enabled: bool = True


class MailAccountUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=128)
    email: str | None = None
    protocol: str | None = None
    username: str | None = None
    host: str | None = None
    port: int | None = None
    use_ssl: bool | None = None
    smtp_host: str | None = None
    smtp_port: int | None = None
    smtp_security: str | None = None
    password: str | None = None
    client_id: str | None = None
    tenant: str | None = None
    enabled: bool | None = None


class ExchangeDeviceCode(BaseModel):
    device_code: str = Field(min_length=1, max_length=2000)


class FolderCreate(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    parent_id: str | None = None


class FolderUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=128)
    parent_id: str | None = None


class MessageAction(BaseModel):
    is_read: bool | None = None
    is_starred: bool | None = None


class MessageEgress(BaseModel):
    allow_external_model: bool


class MessageMove(BaseModel):
    folder_id: str


class DraftCreate(BaseModel):
    account_id: str
    to: list[str] = Field(default_factory=list)
    cc: list[str] = Field(default_factory=list)
    bcc: list[str] = Field(default_factory=list)
    subject: str = Field(default="", max_length=1000)
    text_body: str = ""
    html_body: str = ""
    in_reply_to: str = ""
    forward_from: str = ""


class DraftUpdate(BaseModel):
    to: list[str] | None = None
    cc: list[str] | None = None
    bcc: list[str] | None = None
    subject: str | None = Field(default=None, max_length=1000)
    text_body: str | None = None
    html_body: str | None = None


class RuleCreate(BaseModel):
    account_id: str
    name: str = Field(min_length=1, max_length=200)
    enabled: bool = True
    priority: int = 100
    conditions: dict = Field(default_factory=dict)
    actions: dict = Field(default_factory=dict)


class RuleUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    enabled: bool | None = None
    priority: int | None = None
    conditions: dict | None = None
    actions: dict | None = None
