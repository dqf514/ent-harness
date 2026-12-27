"""有界的 IMAP / POP3 / SMTP 实现，所有网络操作均在线程中执行。"""
from __future__ import annotations

import imaplib
import poplib
import smtplib
import ssl
from email import policy
from email.header import make_header, decode_header
from email.message import EmailMessage
from email.parser import BytesParser
from email.utils import getaddresses, parsedate_to_datetime

from app.core.errors import AppError
from app.modules.mail.models import MailAccount

MAX_MESSAGE_BYTES = 5 * 1024 * 1024
MAX_ATTACHMENT_BYTES = 25 * 1024 * 1024
MAX_SYNC_MESSAGES = 50


def _decode(value) -> str:
    if value is None:
        return ""
    try:
        return str(make_header(decode_header(str(value))))
    except Exception:  # noqa: BLE001 — 非标准邮件头保留可读文本
        return str(value)


def _addresses(message, name: str) -> list[str]:
    values = message.get_all(name) or []
    return [address for _, address in getaddresses(values) if address]


def parse_message(remote_id: str, raw: bytes) -> dict:
    message = BytesParser(policy=policy.default).parsebytes(raw)
    text_parts, html_parts, attachments = [], [], []
    if message.is_multipart():
        parts = message.walk()
    else:
        parts = [message]
    for part in parts:
        if part.get_content_maintype() == "multipart":
            continue
        disposition = part.get_content_disposition()
        filename = _decode(part.get_filename() or "")
        content_type = part.get_content_type()
        if disposition == "attachment" or filename:
            payload = part.get_payload(decode=True) or b""
            if len(payload) <= MAX_ATTACHMENT_BYTES:
                attachments.append({"name": filename or "attachment.bin", "content_type": content_type, "content": payload})
            continue
        if content_type not in ("text/plain", "text/html"):
            continue
        try:
            content = part.get_content()
        except (UnicodeDecodeError, LookupError):
            content = (part.get_payload(decode=True) or b"").decode(part.get_content_charset() or "utf-8", errors="replace")
        if content_type == "text/plain":
            text_parts.append(content)
        else:
            html_parts.append(content)
    try:
        received = parsedate_to_datetime(message.get("Date"))
        received_at = received.isoformat() if received else ""
    except (TypeError, ValueError):
        received_at = ""
    text_body = "\n\n".join(text_parts)
    html_body = "\n".join(html_parts)
    snippet = " ".join(text_body.split())[:500] or "（HTML 邮件，打开查看）"
    sender_name, sender_address = next(iter(getaddresses([message.get("From", "")])), ("", ""))
    return {
        "remote_id": remote_id, "internet_message_id": str(message.get("Message-ID") or ""),
        "subject": _decode(message.get("Subject")), "snippet": snippet,
        "from_address": sender_address, "from_name": _decode(sender_name),
        "to": _addresses(message, "To"), "cc": _addresses(message, "Cc"), "bcc": _addresses(message, "Bcc"),
        "text_body": text_body, "html_body": html_body, "is_read": False,
        "has_attachments": bool(attachments), "attachments": attachments, "received_at": received_at,
        "size": len(raw),
    }


def _imap(account: MailAccount):
    if account.use_ssl:
        return imaplib.IMAP4_SSL(account.host, account.port, timeout=20, ssl_context=ssl.create_default_context())
    return imaplib.IMAP4(account.host, account.port, timeout=20)


def fetch_imap_messages(account: MailAccount) -> list[dict]:
    client = _imap(account)
    try:
        client.login(account.username or account.email, account._sync_secret)
        status, _ = client.select("INBOX", readonly=True)
        if status != "OK":
            raise AppError("mail_folder_unavailable", "无法打开服务器收件箱", 502)
        status, data = client.uid("search", None, "ALL")
        if status != "OK":
            raise AppError("mail_sync_failed", "IMAP 邮件编号查询失败", 502)
        ids = data[0].split()[-MAX_SYNC_MESSAGES:]
        result = []
        for uid in reversed(ids):
            status, size_data = client.uid("fetch", uid, "(RFC822.SIZE FLAGS)")
            if status != "OK" or not size_data or not size_data[0]:
                continue
            try:
                size = int(size_data[0].rsplit(b" ", 1)[-1].rstrip(b")"))
            except (ValueError, TypeError):
                size = 0
            if size > MAX_MESSAGE_BYTES:
                continue
            status, fetched = client.uid("fetch", uid, "(BODY.PEEK[])")
            if status != "OK" or not fetched:
                continue
            raw = next((item[1] for item in fetched if isinstance(item, tuple)), None)
            if raw:
                parsed = parse_message(uid.decode(), raw)
                parsed["is_read"] = any(b"\\Seen" in item for item in size_data if isinstance(item, bytes))
                result.append(parsed)
        return result
    finally:
        try:
            client.logout()
        except Exception:  # noqa: BLE001
            pass


def fetch_pop3_messages(account: MailAccount) -> list[dict]:
    cls = poplib.POP3_SSL if account.use_ssl else poplib.POP3
    client = cls(account.host, account.port, timeout=20)
    try:
        client.user(account.username or account.email)
        client.pass_(account._sync_secret)
        count = len(client.list()[1])
        result = []
        for index in range(count, max(0, count - MAX_SYNC_MESSAGES), -1):
            if int(client.list(index)[1]) > MAX_MESSAGE_BYTES:
                continue
            raw = b"\r\n".join(client.retr(index)[1])
            unique_id = client.uidl(index).decode(errors="replace")
            result.append(parse_message(unique_id, raw))
        return result
    finally:
        try:
            client.quit()
        except Exception:  # noqa: BLE001
            pass


def test_imap_pop3(account: MailAccount) -> None:
    if account.protocol == "imap":
        client = _imap(account)
        try:
            client.login(account.username or account.email, account._sync_secret)
        finally:
            try:
                client.logout()
            except Exception:  # noqa: BLE001
                pass
    else:
        cls = poplib.POP3_SSL if account.use_ssl else poplib.POP3
        client = cls(account.host, account.port, timeout=20)
        try:
            client.user(account.username or account.email)
            client.pass_(account._sync_secret)
        finally:
            client.quit()


def send_smtp_message(account: MailAccount, message: dict) -> None:
    email = EmailMessage()
    email["From"] = account.email
    email["To"] = ", ".join(message["to"])
    if message.get("cc"):
        email["Cc"] = ", ".join(message["cc"])
    email["Subject"] = message["subject"]
    email.set_content(message["text_body"])
    if message.get("html_body"):
        email.add_alternative(message["html_body"], subtype="html")
    for item in message.get("attachments") or []:
        maintype, _, subtype = item["content_type"].partition("/")
        email.add_attachment(item["content"], maintype=maintype or "application", subtype=subtype or "octet-stream", filename=item["name"])
    if account.smtp_security == "ssl":
        client = smtplib.SMTP_SSL(account.smtp_host, account.smtp_port, timeout=25, context=ssl.create_default_context())
    else:
        client = smtplib.SMTP(account.smtp_host, account.smtp_port, timeout=25)
    try:
        client.ehlo()
        if account.smtp_security == "starttls":
            client.starttls(context=ssl.create_default_context())
            client.ehlo()
        if account._sync_secret:
            client.login(account.username or account.email, account._sync_secret)
        client.send_message(email, from_addr=account.email, to_addrs=message["to"] + (message.get("cc") or []) + (message.get("bcc") or []))
    finally:
        try:
            client.quit()
        except Exception:  # noqa: BLE001
            pass
