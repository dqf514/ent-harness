"""Microsoft Exchange Online / Graph 设备代码登录与邮件 API。"""
from __future__ import annotations

import base64
import re
from datetime import timedelta

import httpx

from app.core.crypto import decrypt_secret, encrypt_secret
from app.core.errors import AppError
from app.core.utils import utcnow
from app.modules.mail.models import MailAccount

GRAPH_SCOPE = "offline_access Mail.Read Mail.ReadWrite Mail.Send User.Read"


def _tenant(account: MailAccount) -> str:
    value = (account.tenant or "common").strip()
    if not re.fullmatch(r"[A-Za-z0-9.-]{1,128}", value):
        raise AppError("validation_error", "Exchange 租户格式无效", 422)
    return value


def _client_id(account: MailAccount) -> str:
    value = account.client_id.strip()
    if not re.fullmatch(r"[A-Za-z0-9-]{20,128}", value):
        raise AppError("exchange_client_id_required", "请填写企业 Entra ID 公共客户端的 Application (client) ID", 422)
    return value


def _endpoint(account: MailAccount, path: str) -> str:
    return f"https://login.microsoftonline.com/{_tenant(account)}/oauth2/v2.0/{path}"


async def start_device_code(account: MailAccount) -> dict:
    async with httpx.AsyncClient(timeout=20, trust_env=False) as client:
        response = await client.post(_endpoint(account, "devicecode"), data={"client_id": _client_id(account), "scope": GRAPH_SCOPE})
    data = response.json()
    if response.status_code >= 400:
        raise AppError("exchange_device_code_failed", f"Exchange 设备登录创建失败：{data.get('error_description') or data.get('error') or response.status_code}", 502)
    return {
        "device_code": data["device_code"], "user_code": data["user_code"],
        "verification_uri": data.get("verification_uri") or data.get("verification_url"),
        "message": data.get("message") or "请打开验证页面并输入代码", "expires_in": data.get("expires_in", 900),
        "interval": data.get("interval", 5),
    }


async def complete_device_code(db, account: MailAccount, device_code: str) -> dict:
    async with httpx.AsyncClient(timeout=25, trust_env=False) as client:
        response = await client.post(_endpoint(account, "token"), data={
            "client_id": _client_id(account), "grant_type": "urn:ietf:params:oauth:grant-type:device_code", "device_code": device_code,
        })
    data = response.json()
    if response.status_code >= 400:
        code = data.get("error") or "exchange_auth_failed"
        if code in ("authorization_pending", "slow_down"):
            return {"status": "pending", "message": "尚未完成网页登录，请稍后重试"}
        raise AppError(code, f"Exchange 登录未完成：{data.get('error_description') or code}", 400)
    account.access_token_enc = encrypt_secret(data["access_token"])
    account.refresh_token_enc = encrypt_secret(data.get("refresh_token") or decrypt_secret(account.refresh_token_enc) if account.refresh_token_enc else data.get("refresh_token", ""))
    account.token_expires_at = utcnow() + timedelta(seconds=int(data.get("expires_in") or 3600))
    await db.commit()
    return {"status": "connected", "message": "Exchange 已连接"}


async def _access_token(db, account: MailAccount) -> str:
    if account.access_token_enc and account.token_expires_at and account.token_expires_at > utcnow() + timedelta(minutes=5):
        return decrypt_secret(account.access_token_enc)
    if not account.refresh_token_enc:
        raise AppError("exchange_auth_required", "请先完成 Exchange 设备登录", 409)
    async with httpx.AsyncClient(timeout=25, trust_env=False) as client:
        response = await client.post(_endpoint(account, "token"), data={
            "client_id": _client_id(account), "grant_type": "refresh_token",
            "refresh_token": decrypt_secret(account.refresh_token_enc), "scope": GRAPH_SCOPE,
        })
    data = response.json()
    if response.status_code >= 400:
        account.access_token_enc = ""
        await db.commit()
        raise AppError("exchange_reauth_required", "Exchange 登录已失效，请重新完成设备登录", 401)
    account.access_token_enc = encrypt_secret(data["access_token"])
    if data.get("refresh_token"):
        account.refresh_token_enc = encrypt_secret(data["refresh_token"])
    account.token_expires_at = utcnow() + timedelta(seconds=int(data.get("expires_in") or 3600))
    await db.commit()
    return data["access_token"]


async def graph_request(db, account: MailAccount, method: str, path: str, **kwargs) -> httpx.Response:
    token = await _access_token(db, account)
    url = path if path.startswith("https://graph.microsoft.com/") else f"https://graph.microsoft.com/v1.0{path}"
    async with httpx.AsyncClient(timeout=35, trust_env=False) as client:
        response = await client.request(method, url, headers={"Authorization": f"Bearer {token}"}, **kwargs)
    if response.status_code >= 400:
        try:
            message = response.json().get("error", {}).get("message") or response.text[:300]
        except ValueError:
            message = response.text[:300]
        raise AppError("exchange_api_failed", f"Exchange 请求失败（{response.status_code}）：{message}", 502)
    return response


def _addresses(items: list[dict]) -> list[str]:
    return [str((item.get("emailAddress") or {}).get("address") or "") for item in items or [] if (item.get("emailAddress") or {}).get("address")]


async def fetch_exchange_messages(db, account: MailAccount) -> list[dict]:
    response = await graph_request(db, account, "GET", "/me/mailFolders/inbox/messages", params={
        "$top": 50, "$orderby": "receivedDateTime desc",
        "$select": "id,internetMessageId,subject,bodyPreview,body,from,toRecipients,ccRecipients,isRead,hasAttachments,receivedDateTime",
    })
    result = []
    for item in response.json().get("value", []):
        body = item.get("body") or {}
        sender = (item.get("from") or {}).get("emailAddress") or {}
        result.append({
            "remote_id": item["id"], "internet_message_id": item.get("internetMessageId") or "",
            "subject": item.get("subject") or "", "snippet": item.get("bodyPreview") or "",
            "from_address": sender.get("address") or "", "from_name": sender.get("name") or "",
            "to": _addresses(item.get("toRecipients") or []), "cc": _addresses(item.get("ccRecipients") or []),
            "text_body": body.get("content") or "" if body.get("contentType") == "text" else "",
            "html_body": body.get("content") or "" if body.get("contentType") == "html" else "",
            "is_read": bool(item.get("isRead")), "has_attachments": bool(item.get("hasAttachments")),
            "received_at": item.get("receivedDateTime") or "",
        })
    return result


async def send_exchange_message(db, account: MailAccount, message: dict) -> None:
    def recipients(values):
        return [{"emailAddress": {"address": value}} for value in values]
    body = {
        "message": {
            "subject": message["subject"],
            "body": {"contentType": "html" if message.get("html_body") else "text", "content": message.get("html_body") or message["text_body"]},
            "toRecipients": recipients(message["to"]),
            "ccRecipients": recipients(message.get("cc") or []),
            "bccRecipients": recipients(message.get("bcc") or []),
            "attachments": [{
                "@odata.type": "#microsoft.graph.fileAttachment", "name": item["name"],
                "contentType": item["content_type"], "contentBytes": base64.b64encode(item["content"]).decode("ascii"),
            } for item in message.get("attachments") or []],
        },
        "saveToSentItems": True,
    }
    await graph_request(db, account, "POST", "/me/sendMail", json=body)
