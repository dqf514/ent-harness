"""个人邮件账号、文件夹、消息、草稿、附件与自动整理规则。"""
from __future__ import annotations

import asyncio
import mimetypes
import re
import shutil
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from sqlalchemy import case, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.actor import Actor
from app.core.config import settings
from app.core.crypto import decrypt_secret, encrypt_secret
from app.core.db import session_scope
from app.core.errors import AppError, Forbidden
from app.core.security import create_file_token
from app.core.utils import utcnow
from app.modules.mail.exchange import complete_device_code, fetch_exchange_messages, send_exchange_message, start_device_code
from app.modules.mail.html_safety import sanitize_mail_html, text_to_mail_html
from app.modules.mail.models import MailAccount, MailAttachment, MailFolder, MailMessage, MailRule
from app.modules.mail.protocols import fetch_imap_messages, fetch_pop3_messages, send_smtp_message, test_imap_pop3
from app.modules.mail.schemas import DraftCreate, DraftUpdate, FolderCreate, FolderUpdate, MailAccountCreate, MailAccountUpdate, MessageAction, RuleCreate, RuleUpdate
from app.modules.platform.audit import record_audit

SYSTEM_FOLDERS = (
    ("inbox", "收件箱", 10), ("drafts", "草稿", 20), ("sent", "已发送", 30),
    ("archive", "归档", 40), ("junk", "垃圾邮件", 50), ("trash", "已删除", 60),
)
_sync_tasks: dict[str, asyncio.Task] = {}


def _require(actor: Actor, level: str = "read") -> None:
    if not actor.can("mail.personal", level):
        raise Forbidden("mail.personal")


def _account_out(row: MailAccount) -> dict:
    return {
        "id": row.id, "name": row.name, "email": row.email, "protocol": row.protocol,
        "username": row.username, "host": row.host, "port": row.port, "use_ssl": row.use_ssl,
        "smtp_host": row.smtp_host, "smtp_port": row.smtp_port, "smtp_security": row.smtp_security,
        "client_id": row.client_id, "tenant": row.tenant, "enabled": row.enabled,
        "has_secret": bool(row.secret_enc or row.refresh_token_enc), "exchange_connected": bool(row.access_token_enc or row.refresh_token_enc),
        "syncing": row.syncing, "last_sync_at": row.last_sync_at.isoformat() if row.last_sync_at else None,
        "last_error": row.last_error,
    }


def _folder_out(row: MailFolder, count: int = 0, unread: int = 0) -> dict:
    return {"id": row.id, "account_id": row.account_id, "parent_id": row.parent_id, "name": row.name, "kind": row.kind, "remote_name": row.remote_name, "sort_order": row.sort_order, "message_count": count, "unread_count": unread}


def _message_brief(row: MailMessage) -> dict:
    return {
        "id": row.id, "account_id": row.account_id, "folder_id": row.folder_id,
        "subject": row.subject or "（无主题）", "from_address": row.from_address, "from_name": row.from_name,
        "to": row.to_addresses or [], "cc": row.cc_addresses or [], "snippet": row.snippet,
        "is_read": row.is_read, "is_starred": row.is_starred, "is_draft": row.is_draft,
        "allow_external_model": row.allow_external_model,
        "has_attachments": row.has_attachments, "size": row.size,
        "received_at": row.received_at.isoformat() if row.received_at else None,
        "sent_at": row.sent_at.isoformat() if row.sent_at else None,
    }


def _attachment_out(row: MailAttachment, actor: Actor) -> dict:
    return {
        "id": row.id, "name": row.original_name, "content_type": row.content_type, "size": row.size,
        "url": f"{settings.api_prefix}/mail/attachments/{row.id}/file?t={create_file_token(actor.user_id, session_version=actor.session_version)}",
    }


def _message_detail(row: MailMessage, actor: Actor, attachments: list[MailAttachment]) -> dict:
    return {
        **_message_brief(row), "internet_message_id": row.internet_message_id,
        "text_body": row.text_body, "html_body": sanitize_mail_html(row.html_body) if row.html_body else text_to_mail_html(row.text_body),
        "bcc": row.bcc_addresses or [], "rule_names": row.rule_names or [],
        "attachments": [_attachment_out(item, actor) for item in attachments],
    }


def _rule_out(row: MailRule) -> dict:
    return {"id": row.id, "account_id": row.account_id, "name": row.name, "enabled": row.enabled, "priority": row.priority, "conditions": row.conditions or {}, "actions": row.actions or {}, "updated_at": row.updated_at.isoformat() if row.updated_at else None}


def _valid_email(value: str) -> str:
    value = value.strip()
    if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", value):
        raise AppError("validation_error", "邮箱地址格式无效", 422)
    return value


def _recipients(values: list[str]) -> list[str]:
    if len(values) > 100:
        raise AppError("validation_error", "单封邮件收件人不能超过 100 个", 422)
    return list(dict.fromkeys(_valid_email(item) for item in values if item.strip()))


async def _account(db: AsyncSession, actor: Actor, account_id: str) -> MailAccount:
    row = await db.get(MailAccount, account_id)
    if row is None or row.user_id != actor.user_id:
        raise AppError("not_found", "邮件账号不存在", 404)
    return row


async def _folder(db: AsyncSession, actor: Actor, folder_id: str) -> MailFolder:
    row = await db.get(MailFolder, folder_id)
    if row is None or row.user_id != actor.user_id:
        raise AppError("not_found", "邮件文件夹不存在", 404)
    return row


async def _message(db: AsyncSession, actor: Actor, message_id: str) -> MailMessage:
    row = await db.get(MailMessage, message_id)
    if row is None or row.user_id != actor.user_id:
        raise AppError("not_found", "邮件不存在", 404)
    return row


async def _rule(db: AsyncSession, actor: Actor, rule_id: str) -> MailRule:
    row = await db.get(MailRule, rule_id)
    if row is None or row.user_id != actor.user_id:
        raise AppError("not_found", "邮件规则不存在", 404)
    return row


async def _system_folder(db: AsyncSession, account_id: str, kind: str) -> MailFolder:
    row = (await db.execute(select(MailFolder).where(MailFolder.account_id == account_id, MailFolder.kind == kind))).scalar_one_or_none()
    if row is None:
        raise AppError("not_found", "系统邮件文件夹不存在", 404)
    return row


async def list_accounts(db: AsyncSession, actor: Actor) -> dict:
    _require(actor)
    rows = (await db.execute(select(MailAccount).where(MailAccount.user_id == actor.user_id).order_by(MailAccount.created_at))).scalars().all()
    return {"items": [_account_out(row) for row in rows]}


async def create_account(db: AsyncSession, actor: Actor, payload: MailAccountCreate) -> dict:
    _require(actor, "edit")
    if payload.protocol not in ("imap", "pop3", "exchange"):
        raise AppError("validation_error", "邮件协议仅支持 IMAP、POP3 和 Exchange", 422)
    if payload.protocol != "exchange" and (not payload.host.strip() or not payload.smtp_host.strip()):
        raise AppError("validation_error", "IMAP/POP3 需要接收服务器和 SMTP 发信服务器", 422)
    if payload.smtp_security not in ("ssl", "starttls", "none"):
        raise AppError("validation_error", "SMTP 安全模式无效", 422)
    row = MailAccount(
        user_id=actor.user_id, name=payload.name.strip(), email=_valid_email(payload.email), protocol=payload.protocol,
        username=payload.username.strip() or payload.email.strip(), host=payload.host.strip(), port=payload.port,
        use_ssl=payload.use_ssl, smtp_host=payload.smtp_host.strip(), smtp_port=payload.smtp_port,
        smtp_security=payload.smtp_security, secret_enc=encrypt_secret(payload.password) if payload.password else "",
        client_id=payload.client_id.strip(), tenant=payload.tenant.strip() or "common", enabled=payload.enabled,
    )
    db.add(row)
    await db.flush()
    for kind, name, order in SYSTEM_FOLDERS:
        db.add(MailFolder(account_id=row.id, user_id=actor.user_id, name=name, kind=kind, remote_name="INBOX" if kind == "inbox" else kind, sort_order=order))
    await record_audit(db, actor, "mail.account.create", "mail_account", row.id, row.email, after={"protocol": row.protocol, "host": row.host})
    await db.commit()
    await db.refresh(row)
    return _account_out(row)


async def update_account(db: AsyncSession, actor: Actor, account_id: str, payload: MailAccountUpdate) -> dict:
    _require(actor, "edit")
    row = await _account(db, actor, account_id)
    data = payload.model_dump(exclude_unset=True)
    previous_protocol = row.protocol
    protocol = data.get("protocol", row.protocol)
    if protocol not in ("imap", "pop3", "exchange"):
        raise AppError("validation_error", "邮件协议无效", 422)
    if protocol != "exchange" and (not str(data.get("host", row.host)).strip() or not str(data.get("smtp_host", row.smtp_host)).strip()):
        raise AppError("validation_error", "接收服务器和 SMTP 发信服务器不能为空", 422)
    password = data.pop("password", None)
    for field, value in data.items():
        if field == "email" and value is not None:
            value = _valid_email(value)
        setattr(row, field, value.strip() if isinstance(value, str) else value)
    if password is not None:
        row.secret_enc = encrypt_secret(password) if password else ""
    if protocol == "exchange" and (previous_protocol != protocol or "client_id" in data or "tenant" in data):
        row.access_token_enc = row.refresh_token_enc = ""
        row.token_expires_at = None
    await record_audit(db, actor, "mail.account.update", "mail_account", row.id, row.email, after={"changed_fields": sorted(data), "protocol": row.protocol, "enabled": row.enabled})
    await db.commit()
    await db.refresh(row)
    return _account_out(row)


async def delete_account(db: AsyncSession, actor: Actor, account_id: str) -> dict:
    _require(actor, "edit")
    row = await _account(db, actor, account_id)
    messages = (await db.execute(select(MailMessage).where(MailMessage.account_id == account_id))).scalars().all()
    for message in messages:
        attachments = (await db.execute(select(MailAttachment).where(MailAttachment.message_id == message.id))).scalars().all()
        for item in attachments:
            await db.delete(item)
        await db.delete(message)
    for model in (MailFolder, MailRule):
        rows = (await db.execute(select(model).where(model.account_id == account_id))).scalars().all()
        for item in rows:
            await db.delete(item)
    await record_audit(db, actor, "mail.account.delete", "mail_account", row.id, row.email, before={"protocol": row.protocol, "message_count": len(messages)})
    await db.delete(row)
    await db.commit()
    root = (Path(settings.upload_dir) / "mail" / actor.user_id / account_id).resolve()
    if root.exists():
        shutil.rmtree(root, ignore_errors=True)
    return {"deleted": True}


async def test_account(db: AsyncSession, actor: Actor, account_id: str) -> dict:
    _require(actor, "edit")
    row = await _account(db, actor, account_id)
    try:
        if row.protocol == "exchange":
            from app.modules.mail.exchange import graph_request

            await graph_request(db, row, "GET", "/me")
        else:
            row._sync_secret = decrypt_secret(row.secret_enc) if row.secret_enc else ""
            await asyncio.to_thread(test_imap_pop3, row)
    except Exception as exc:  # noqa: BLE001 — 返回脱敏连接错误，不写密码
        message = str(exc)[:500]
        row.last_error = message
        await db.commit()
        raise AppError("mail_connection_failed", f"连接失败：{message}", 502) from exc
    row.last_error = ""
    await record_audit(db, actor, "mail.account.test", "mail_account", row.id, row.email, after={"success": True})
    await db.commit()
    return {"success": True, "message": "连接成功"}


async def exchange_device_start(db: AsyncSession, actor: Actor, account_id: str) -> dict:
    _require(actor, "edit")
    row = await _account(db, actor, account_id)
    if row.protocol != "exchange":
        raise AppError("validation_error", "该账号不是 Exchange", 422)
    return await start_device_code(row)


async def exchange_device_complete(db: AsyncSession, actor: Actor, account_id: str, device_code: str) -> dict:
    _require(actor, "edit")
    row = await _account(db, actor, account_id)
    return await complete_device_code(db, row, device_code)


async def list_folders(db: AsyncSession, actor: Actor, account_id: str) -> dict:
    _require(actor)
    await _account(db, actor, account_id)
    rows = (await db.execute(select(MailFolder).where(MailFolder.account_id == account_id).order_by(MailFolder.sort_order, MailFolder.name))).scalars().all()
    counts = (await db.execute(select(MailMessage.folder_id, func.count(MailMessage.id), func.coalesce(func.sum(case((MailMessage.is_read.is_(False), 1), else_=0)), 0)).where(MailMessage.account_id == account_id).group_by(MailMessage.folder_id))).all()
    values = {folder_id: (count, unread) for folder_id, count, unread in counts}
    return {"items": [_folder_out(row, *values.get(row.id, (0, 0))) for row in rows]}


async def create_folder(db: AsyncSession, actor: Actor, account_id: str, payload: FolderCreate) -> dict:
    _require(actor, "edit")
    await _account(db, actor, account_id)
    if payload.parent_id:
        parent = await _folder(db, actor, payload.parent_id)
        if parent.account_id != account_id:
            raise AppError("validation_error", "父文件夹不属于当前账号", 422)
    duplicate = select(MailFolder).where(MailFolder.account_id == account_id, func.lower(MailFolder.name) == payload.name.strip().lower())
    duplicate = duplicate.where(MailFolder.parent_id.is_(None) if payload.parent_id is None else MailFolder.parent_id == payload.parent_id)
    if (await db.execute(duplicate.limit(1))).first():
        raise AppError("folder_exists", "同一层级已存在同名文件夹", 409)
    row = MailFolder(account_id=account_id, user_id=actor.user_id, parent_id=payload.parent_id, name=payload.name.strip(), kind="custom", sort_order=100)
    db.add(row)
    await db.flush()
    await record_audit(db, actor, "mail.folder.create", "mail_folder", row.id, row.name, after={"parent_id": row.parent_id})
    await db.commit()
    await db.refresh(row)
    return _folder_out(row)


async def update_folder(db: AsyncSession, actor: Actor, folder_id: str, payload: FolderUpdate) -> dict:
    _require(actor, "edit")
    row = await _folder(db, actor, folder_id)
    if row.kind != "custom":
        raise AppError("system_folder_locked", "系统文件夹不能重命名、移动或删除", 409)
    data = payload.model_dump(exclude_unset=True)
    if "parent_id" in data and data["parent_id"]:
        parent = await _folder(db, actor, data["parent_id"])
        if parent.account_id != row.account_id:
            raise AppError("validation_error", "父文件夹不属于当前账号", 422)
        current = parent
        while current:
            if current.id == row.id:
                raise AppError("folder_cycle", "不能把文件夹移动到自己的子层级中", 422)
            current = await db.get(MailFolder, current.parent_id) if current.parent_id else None
    for field, value in data.items():
        setattr(row, field, value.strip() if field == "name" and isinstance(value, str) else value)
    sibling_name = data.get("name", row.name)
    sibling_parent = data.get("parent_id", row.parent_id)
    duplicate = select(MailFolder).where(MailFolder.account_id == row.account_id, MailFolder.id != row.id, func.lower(MailFolder.name) == sibling_name.strip().lower())
    duplicate = duplicate.where(MailFolder.parent_id.is_(None) if sibling_parent is None else MailFolder.parent_id == sibling_parent)
    if (await db.execute(duplicate.limit(1))).first():
        raise AppError("folder_exists", "同一层级已存在同名文件夹", 409)
    await record_audit(db, actor, "mail.folder.update", "mail_folder", row.id, row.name, after={"parent_id": row.parent_id, "changed_fields": sorted(data)})
    await db.commit()
    await db.refresh(row)
    return _folder_out(row)


async def delete_folder(db: AsyncSession, actor: Actor, folder_id: str) -> dict:
    _require(actor, "edit")
    row = await _folder(db, actor, folder_id)
    if row.kind != "custom":
        raise AppError("system_folder_locked", "系统文件夹不能删除", 409)
    if (await db.execute(select(MailFolder.id).where(MailFolder.parent_id == folder_id).limit(1))).first():
        raise AppError("folder_has_children", "请先移动或删除子文件夹", 409)
    if (await db.execute(select(MailMessage.id).where(MailMessage.folder_id == folder_id).limit(1))).first():
        raise AppError("folder_not_empty", "文件夹内仍有邮件，请先移动后再删除", 409)
    await record_audit(db, actor, "mail.folder.delete", "mail_folder", row.id, row.name, before={"parent_id": row.parent_id})
    await db.delete(row)
    await db.commit()
    return {"deleted": True}


async def list_messages(db: AsyncSession, actor: Actor, account_id: str = "", folder_id: str = "", q: str = "", unread: bool = False, starred: bool = False, limit: int = 50, offset: int = 0, include_drafts: bool = False, model_egress: str = "local") -> dict:
    _require(actor)
    stmt = select(MailMessage).where(MailMessage.user_id == actor.user_id)
    if model_egress == "external":
        stmt = stmt.where(MailMessage.allow_external_model.is_(True))
    if not include_drafts and not folder_id:
        stmt = stmt.where(MailMessage.is_draft.is_(False))
    if account_id:
        await _account(db, actor, account_id)
        stmt = stmt.where(MailMessage.account_id == account_id)
    if folder_id:
        await _folder(db, actor, folder_id)
        stmt = stmt.where(MailMessage.folder_id == folder_id)
    if q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(MailMessage.subject.ilike(like), MailMessage.from_address.ilike(like), MailMessage.from_name.ilike(like), MailMessage.snippet.ilike(like), MailMessage.text_body.ilike(like)))
    if unread:
        stmt = stmt.where(MailMessage.is_read.is_(False))
    if starred:
        stmt = stmt.where(MailMessage.is_starred.is_(True))
    total = await db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = (await db.execute(stmt.order_by(MailMessage.received_at.desc()).limit(min(max(limit, 1), 100)).offset(offset))).scalars().all()
    return {"items": [_message_brief(row) for row in rows], "total": int(total or 0), "limit": limit, "offset": offset}


async def get_message(db: AsyncSession, actor: Actor, message_id: str, model_egress: str = "local") -> dict:
    _require(actor)
    row = await _message(db, actor, message_id)
    if model_egress == "external" and not row.allow_external_model:
        raise AppError("mail_egress_denied", "该邮件未允许提供给外部模型，请在邮件详情中单独授权", 403)
    attachments = (await db.execute(select(MailAttachment).where(MailAttachment.message_id == row.id).order_by(MailAttachment.created_at))).scalars().all()
    return _message_detail(row, actor, attachments)


async def mark_message(db: AsyncSession, actor: Actor, message_id: str, payload: MessageAction) -> dict:
    _require(actor, "edit")
    row = await _message(db, actor, message_id)
    data = payload.model_dump(exclude_unset=True)
    for field, value in data.items():
        setattr(row, field, value)
    await record_audit(db, actor, "mail.message.mark", "mail_message", row.id, row.subject, after=data)
    await db.commit()
    return _message_brief(row)


async def set_message_egress(db: AsyncSession, actor: Actor, message_id: str, allow: bool) -> dict:
    _require(actor, "edit")
    row = await _message(db, actor, message_id)
    row.allow_external_model = allow
    await record_audit(db, actor, "mail.message.egress", "mail_message", row.id, row.subject, after={"allow_external_model": allow})
    await db.commit()
    return _message_brief(row)


async def move_message(db: AsyncSession, actor: Actor, message_id: str, folder_id: str) -> dict:
    _require(actor, "edit")
    row = await _message(db, actor, message_id)
    folder = await _folder(db, actor, folder_id)
    if folder.account_id != row.account_id:
        raise AppError("validation_error", "不能移动到其他邮件账号的文件夹", 422)
    row.folder_id = folder.id
    if folder.kind != "trash":
        row.is_draft = False
    await record_audit(db, actor, "mail.message.move", "mail_message", row.id, row.subject, after={"folder_id": folder.id, "folder_kind": folder.kind})
    await db.commit()
    return _message_brief(row)


async def delete_message(db: AsyncSession, actor: Actor, message_id: str) -> dict:
    _require(actor, "edit")
    row = await _message(db, actor, message_id)
    folder = await _folder(db, actor, row.folder_id)
    if folder.kind != "trash":
        trash = await _system_folder(db, row.account_id, "trash")
        row.folder_id = trash.id
        row.is_draft = False
        await record_audit(db, actor, "mail.message.trash", "mail_message", row.id, row.subject, after={"folder_id": trash.id})
        await db.commit()
        return {"deleted": False, "trashed": True}
    attachments = (await db.execute(select(MailAttachment).where(MailAttachment.message_id == row.id))).scalars().all()
    for item in attachments:
        await db.delete(item)
    await record_audit(db, actor, "mail.message.delete", "mail_message", row.id, row.subject, before={"folder_id": folder.id, "attachment_count": len(attachments)})
    await db.delete(row)
    await db.commit()
    return {"deleted": True}


def _message_matches(row: MailMessage, conditions: dict) -> bool:
    if conditions.get("unread_only", True) and row.is_read:
        return False
    if conditions.get("has_attachments") and not row.has_attachments:
        return False
    from_value = f"{row.from_name} {row.from_address}".lower()
    subject = row.subject.lower()
    body = f"{subject} {row.snippet}".lower()
    if conditions.get("from_contains") and str(conditions["from_contains"]).lower() not in from_value:
        return False
    if conditions.get("subject_contains") and str(conditions["subject_contains"]).lower() not in subject:
        return False
    if conditions.get("contains") and str(conditions["contains"]).lower() not in body:
        return False
    return True


async def _apply_rules(db: AsyncSession, row: MailMessage) -> None:
    rules = (await db.execute(select(MailRule).where(MailRule.account_id == row.account_id, MailRule.enabled.is_(True)).order_by(MailRule.priority, MailRule.created_at))).scalars().all()
    for rule in rules:
        if not _message_matches(row, rule.conditions or {}):
            continue
        actions = rule.actions or {}
        if actions.get("mark_read"):
            row.is_read = True
        if actions.get("star"):
            row.is_starred = True
        if actions.get("move_folder_id"):
            folder = await db.get(MailFolder, actions["move_folder_id"])
            if folder and folder.account_id == row.account_id:
                row.folder_id = folder.id
        row.rule_names = [*(row.rule_names or []), rule.name]


async def _save_attachments(db: AsyncSession, row: MailMessage, items: list[dict]) -> None:
    for item in items:
        content = item.get("content") or b""
        if not content or len(content) > 25 * 1024 * 1024:
            continue
        attachment = MailAttachment(message_id=row.id, user_id=row.user_id, original_name=Path(item.get("name") or "attachment.bin").name[:300], stored_path="", content_type=item.get("content_type") or "application/octet-stream", size=len(content))
        db.add(attachment)
        await db.flush()
        directory = Path(settings.upload_dir) / "mail" / row.user_id / row.account_id / row.id
        directory.mkdir(parents=True, exist_ok=True)
        target = directory / f"{attachment.id}-{attachment.original_name}"
        target.write_bytes(content)
        attachment.stored_path = str(target)


async def _upsert_remote(db: AsyncSession, actor: Actor, account: MailAccount, data: dict) -> None:
    inbox = await _system_folder(db, account.id, "inbox")
    remote_id = str(data.get("remote_id") or data.get("internet_message_id") or uuid4().hex)
    existing = (await db.execute(select(MailMessage).where(MailMessage.account_id == account.id, MailMessage.remote_id == remote_id))).scalar_one_or_none()
    received_at = datetime.fromisoformat(str(data.get("received_at") or "").replace("Z", "+00:00")).replace(tzinfo=None) if data.get("received_at") else utcnow()
    if existing:
        for field in ("subject", "snippet", "text_body", "html_body"):
            if data.get(field):
                setattr(existing, field, data[field])
        existing.has_attachments = existing.has_attachments or bool(data.get("has_attachments"))
        existing.updated_at = utcnow()
        return
    row = MailMessage(
        account_id=account.id, user_id=actor.user_id, folder_id=inbox.id, remote_id=remote_id,
        internet_message_id=str(data.get("internet_message_id") or "")[:500], subject=str(data.get("subject") or "")[:1000],
        from_address=str(data.get("from_address") or "")[:500], from_name=str(data.get("from_name") or "")[:300],
        to_addresses=data.get("to") or [], cc_addresses=data.get("cc") or [], bcc_addresses=data.get("bcc") or [],
        text_body=data.get("text_body") or "", html_body=data.get("html_body") or "", snippet=str(data.get("snippet") or "")[:500],
        is_read=bool(data.get("is_read")), has_attachments=bool(data.get("has_attachments")), size=int(data.get("size") or 0), received_at=received_at,
    )
    db.add(row)
    await db.flush()
    await _save_attachments(db, row, data.get("attachments") or [])
    await _apply_rules(db, row)


async def sync_account(db: AsyncSession, actor: Actor, account_id: str) -> dict:
    _require(actor, "edit")
    account = await _account(db, actor, account_id)
    if not account.enabled:
        raise AppError("account_disabled", "邮件账号已停用", 409)
    if account.protocol == "exchange":
        messages = await fetch_exchange_messages(db, account)
    else:
        account._sync_secret = decrypt_secret(account.secret_enc) if account.secret_enc else ""
        fetch = fetch_imap_messages if account.protocol == "imap" else fetch_pop3_messages
        messages = await asyncio.to_thread(fetch, account)
    for data in messages:
        await _upsert_remote(db, actor, account, data)
    account.last_sync_at = utcnow()
    account.last_error = ""
    account.syncing = False
    await record_audit(db, actor, "mail.account.sync", "mail_account", account.id, account.email, after={"fetched_count": len(messages)})
    await db.commit()
    return {"synced": len(messages), "last_sync_at": account.last_sync_at.isoformat()}


async def _sync_finish(account_id: str, user_id: str) -> None:
    async with session_scope() as db:
        try:
            from app.modules.iam.service import build_actor

            identity = await build_actor(db, user_id)
            if identity:
                await sync_account(db, identity, account_id)
        except Exception as exc:  # noqa: BLE001
            account = await db.get(MailAccount, account_id)
            if account:
                account.syncing = False
                account.last_error = str(exc)[:1000]
                await db.commit()


async def recover_sync_states(db: AsyncSession) -> None:
    from sqlalchemy import update

    await db.execute(update(MailAccount).where(MailAccount.syncing.is_(True)).values(syncing=False, last_error="服务重启导致同步中断，请重新同步"))


async def start_sync(db: AsyncSession, actor: Actor, account_id: str) -> dict:
    _require(actor, "edit")
    account = await _account(db, actor, account_id)
    if account.syncing:
        return {"status": "running", "message": "该账号正在同步"}
    account.syncing = True
    account.last_error = ""
    await db.commit()
    task = asyncio.create_task(_sync_finish(account_id, actor.user_id))
    _sync_tasks[account_id] = task
    task.add_done_callback(lambda _task: _sync_tasks.pop(account_id, None))
    return {"status": "running", "message": "后台同步已开始"}


async def create_draft(db: AsyncSession, actor: Actor, payload: DraftCreate) -> dict:
    _require(actor, "edit")
    account = await _account(db, actor, payload.account_id)
    folder = await _system_folder(db, account.id, "drafts")
    row = MailMessage(
        account_id=account.id, user_id=actor.user_id, folder_id=folder.id, remote_id=f"draft-{uuid4().hex}",
        subject=payload.subject.strip(), from_address=account.email, from_name=account.name,
        to_addresses=_recipients(payload.to), cc_addresses=_recipients(payload.cc), bcc_addresses=_recipients(payload.bcc),
        text_body=payload.text_body, html_body=sanitize_mail_html(payload.html_body) if payload.html_body else "",
        snippet=" ".join(payload.text_body.split())[:500], is_read=True, is_draft=True, received_at=utcnow(),
    )
    db.add(row)
    await db.flush()
    if payload.forward_from:
        source = await _message(db, actor, payload.forward_from)
        attachments = (await db.execute(select(MailAttachment).where(MailAttachment.message_id == source.id))).scalars().all()
        for item in attachments:
            if Path(item.stored_path).is_file():
                await _save_attachments(db, row, [{"name": item.original_name, "content_type": item.content_type, "content": Path(item.stored_path).read_bytes()}])
        row.has_attachments = bool(attachments)
    await record_audit(db, actor, "mail.draft.create", "mail_message", row.id, row.subject, after={"account_id": account.id, "recipient_count": len(row.to_addresses) + len(row.cc_addresses) + len(row.bcc_addresses)})
    await db.commit()
    return await get_message(db, actor, row.id)


async def update_draft(db: AsyncSession, actor: Actor, message_id: str, payload: DraftUpdate) -> dict:
    _require(actor, "edit")
    row = await _message(db, actor, message_id)
    if not row.is_draft:
        raise AppError("message_not_draft", "已发送邮件不能作为草稿编辑", 409)
    data = payload.model_dump(exclude_unset=True)
    for field in ("to", "cc", "bcc"):
        if field in data:
            setattr(row, f"{field}_addresses", _recipients(data[field]))
    for field in ("subject", "text_body", "html_body"):
        if field in data:
            setattr(row, field, sanitize_mail_html(data[field]) if field == "html_body" else data[field])
    row.snippet = " ".join(row.text_body.split())[:500]
    await record_audit(db, actor, "mail.draft.update", "mail_message", row.id, row.subject, after={"changed_fields": sorted(data)})
    await db.commit()
    return await get_message(db, actor, row.id)


async def send_draft(db: AsyncSession, actor: Actor, message_id: str) -> dict:
    _require(actor, "edit")
    row = await _message(db, actor, message_id)
    if not row.is_draft:
        raise AppError("message_not_draft", "该邮件不是草稿", 409)
    if not row.to_addresses:
        raise AppError("validation_error", "发送前请至少填写一个收件人", 422)
    account = await _account(db, actor, row.account_id)
    if not account.enabled:
        raise AppError("account_disabled", "邮件账号已停用", 409)
    attachments = (await db.execute(select(MailAttachment).where(MailAttachment.message_id == row.id))).scalars().all()
    payload = {
        "to": row.to_addresses, "cc": row.cc_addresses, "bcc": row.bcc_addresses,
        "subject": row.subject or "（无主题）", "text_body": row.text_body or " ",
        "html_body": row.html_body,
        "attachments": [{"name": item.original_name, "content_type": item.content_type, "content": Path(item.stored_path).read_bytes()} for item in attachments if Path(item.stored_path).is_file()],
    }
    try:
        if account.protocol == "exchange":
            await send_exchange_message(db, account, payload)
        else:
            account._sync_secret = decrypt_secret(account.secret_enc) if account.secret_enc else ""
            await asyncio.to_thread(send_smtp_message, account, payload)
    except Exception as exc:  # noqa: BLE001 — 发送失败保留草稿
        await record_audit(db, actor, "mail.draft.send_failed", "mail_message", row.id, row.subject, after={"protocol": account.protocol})
        await db.commit()
        raise AppError("mail_send_failed", f"邮件发送失败，草稿已保留：{str(exc)[:400]}", 502) from exc
    sent = await _system_folder(db, account.id, "sent")
    row.folder_id = sent.id
    row.is_draft = False
    row.sent_at = utcnow()
    row.received_at = row.sent_at
    await record_audit(db, actor, "mail.draft.send", "mail_message", row.id, row.subject, after={"recipient_count": len(row.to_addresses) + len(row.cc_addresses) + len(row.bcc_addresses), "attachment_count": len(attachments)})
    await db.commit()
    return _message_brief(row)


async def add_attachments(db: AsyncSession, actor: Actor, message_id: str, files) -> dict:
    _require(actor, "edit")
    row = await _message(db, actor, message_id)
    if len(files) > 10:
        raise AppError("validation_error", "一次最多添加 10 个附件", 422)
    items = []
    for file in files:
        content = await file.read()
        if not content or len(content) > 25 * 1024 * 1024:
            raise AppError("file_too_large", "附件不能为空且不能超过 25MB", 413)
        items.append({"name": Path(file.filename or "attachment.bin").name, "content_type": file.content_type or mimetypes.guess_type(file.filename or "")[0] or "application/octet-stream", "content": content})
    await _save_attachments(db, row, items)
    row.has_attachments = True
    await record_audit(db, actor, "mail.attachment.add", "mail_message", row.id, row.subject, after={"count": len(items), "bytes": sum(len(item["content"]) for item in items)})
    await db.commit()
    return await get_message(db, actor, row.id)


async def delete_attachment(db: AsyncSession, actor: Actor, attachment_id: str) -> dict:
    _require(actor, "edit")
    row = await db.get(MailAttachment, attachment_id)
    if row is None or row.user_id != actor.user_id:
        raise AppError("not_found", "邮件附件不存在", 404)
    path = Path(row.stored_path).resolve()
    root = (Path(settings.upload_dir) / "mail").resolve()
    await db.delete(row)
    message = await db.get(MailMessage, row.message_id)
    if message:
        remaining = (await db.execute(select(MailAttachment.id).where(MailAttachment.message_id == message.id, MailAttachment.id != row.id).limit(1))).first()
        message.has_attachments = remaining is not None
    await db.commit()
    if root in path.parents:
        path.unlink(missing_ok=True)
    return {"deleted": True}


async def get_attachment_file(db: AsyncSession, actor: Actor, attachment_id: str) -> tuple[Path, MailAttachment]:
    _require(actor)
    row = await db.get(MailAttachment, attachment_id)
    if row is None or row.user_id != actor.user_id:
        raise AppError("not_found", "邮件附件不存在", 404)
    path = Path(row.stored_path).resolve()
    root = (Path(settings.upload_dir) / "mail").resolve()
    if root not in path.parents or not path.is_file():
        raise AppError("not_found", "附件文件不可用", 404)
    return path, row


async def list_rules(db: AsyncSession, actor: Actor, account_id: str) -> dict:
    _require(actor)
    await _account(db, actor, account_id)
    rows = (await db.execute(select(MailRule).where(MailRule.account_id == account_id).order_by(MailRule.priority, MailRule.created_at))).scalars().all()
    return {"items": [_rule_out(row) for row in rows]}


async def create_rule(db: AsyncSession, actor: Actor, payload: RuleCreate) -> dict:
    _require(actor, "edit")
    await _account(db, actor, payload.account_id)
    if payload.actions.get("move_folder_id"):
        folder = await _folder(db, actor, payload.actions["move_folder_id"])
        if folder.account_id != payload.account_id:
            raise AppError("validation_error", "目标文件夹不属于当前账号", 422)
    row = MailRule(account_id=payload.account_id, user_id=actor.user_id, name=payload.name.strip(), enabled=payload.enabled, priority=payload.priority, conditions=payload.conditions, actions=payload.actions)
    db.add(row)
    await db.flush()
    await record_audit(db, actor, "mail.rule.create", "mail_rule", row.id, row.name, after={"enabled": row.enabled, "priority": row.priority, "actions": row.actions})
    await db.commit()
    await db.refresh(row)
    return _rule_out(row)


async def update_rule(db: AsyncSession, actor: Actor, rule_id: str, payload: RuleUpdate) -> dict:
    _require(actor, "edit")
    row = await _rule(db, actor, rule_id)
    data = payload.model_dump(exclude_unset=True)
    if data.get("actions", {}).get("move_folder_id"):
        folder = await _folder(db, actor, data["actions"]["move_folder_id"])
        if folder.account_id != row.account_id:
            raise AppError("validation_error", "目标文件夹不属于当前账号", 422)
    for field, value in data.items():
        setattr(row, field, value)
    await record_audit(db, actor, "mail.rule.update", "mail_rule", row.id, row.name, after={"enabled": row.enabled, "priority": row.priority, "changed_fields": sorted(data)})
    await db.commit()
    await db.refresh(row)
    return _rule_out(row)


async def delete_rule(db: AsyncSession, actor: Actor, rule_id: str) -> dict:
    _require(actor, "edit")
    row = await _rule(db, actor, rule_id)
    await record_audit(db, actor, "mail.rule.delete", "mail_rule", row.id, row.name, before={"enabled": row.enabled})
    await db.delete(row)
    await db.commit()
    return {"deleted": True}


async def apply_rules_now(db: AsyncSession, actor: Actor, account_id: str) -> dict:
    _require(actor, "edit")
    await _account(db, actor, account_id)
    messages = (await db.execute(select(MailMessage).where(MailMessage.account_id == account_id, MailMessage.is_draft.is_(False)).order_by(MailMessage.received_at.desc()).limit(500))).scalars().all()
    count = 0
    for row in messages:
        before = (row.folder_id, row.is_read, row.is_starred, len(row.rule_names or []))
        await _apply_rules(db, row)
        if before != (row.folder_id, row.is_read, row.is_starred, len(row.rule_names or [])):
            count += 1
    await record_audit(db, actor, "mail.rules.apply", "mail_account", account_id, after={"matched_count": count})
    await db.commit()
    return {"matched": count}
