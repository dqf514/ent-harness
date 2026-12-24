"""SMTP 配置与真实发送；配置保存后可直接做连接测试。"""
from __future__ import annotations

import asyncio
import smtplib
from email.message import EmailMessage

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.crypto import decrypt_secret, encrypt_secret, mask_secret
from app.core.errors import AppError
from app.core.settings_store import get_value, set_value


def public_smtp_config(config: dict) -> dict:
    return {
        "host": config.get("host", ""),
        "port": config.get("port", 587),
        "security": config.get("security", "starttls"),
        "username": config.get("username", ""),
        "from_email": config.get("from_email", ""),
        "from_name": config.get("from_name", ""),
        "password_set": bool(config.get("password_enc")),
        "password_masked": mask_secret(config.get("password_enc", "")),
    }


async def get_smtp_config(db: AsyncSession) -> dict:
    return public_smtp_config(await get_value(db, "smtp", {}))


async def save_smtp_config(db: AsyncSession, payload: dict) -> dict:
    security = payload.get("security", "starttls")
    if security not in ("starttls", "ssl", "none"):
        raise AppError("validation_error", "SMTP 加密方式仅支持 starttls / ssl / none", 422)
    try:
        port = int(payload.get("port") or 587)
    except (TypeError, ValueError) as exc:
        raise AppError("validation_error", "SMTP 端口必须是数字", 422) from exc
    if not 1 <= port <= 65535:
        raise AppError("validation_error", "SMTP 端口无效", 422)
    host = str(payload.get("host") or "").strip()
    from_email = str(payload.get("from_email") or "").strip()
    if host and "@" not in from_email:
        raise AppError("validation_error", "发件邮箱格式不正确", 422)
    config = {
        "host": host,
        "port": port,
        "security": security,
        "username": str(payload.get("username") or "").strip(),
        "password_enc": payload.get("password_enc", ""),
        "from_email": from_email,
        "from_name": str(payload.get("from_name") or "").strip(),
    }
    if payload.get("password"):
        config["password_enc"] = encrypt_secret(str(payload["password"]))
    await set_value(db, "smtp", config)
    await db.commit()
    return public_smtp_config(config)


def _send_sync(config: dict, recipient: str | None, subject: str, body: str) -> None:
    host = config.get("host")
    if not host:
        raise AppError("smtp_not_configured", "请先填写 SMTP 服务器地址", 422)
    password = decrypt_secret(config.get("password_enc", ""))
    username = config.get("username", "")
    security = config.get("security", "starttls")
    if security == "ssl":
        server = smtplib.SMTP_SSL(host, int(config.get("port", 465)), timeout=12)
    else:
        server = smtplib.SMTP(host, int(config.get("port", 587)), timeout=12)
    try:
        server.ehlo()
        if security == "starttls":
            server.starttls()
            server.ehlo()
        if username:
            server.login(username, password)
        if recipient:
            message = EmailMessage()
            message["Subject"] = subject
            message["From"] = f"{config.get('from_name') or 'Ent Harness'} <{config.get('from_email')}>"
            message["To"] = recipient
            message.set_content(body, subtype="plain", charset="utf-8")
            server.send_message(message)
    finally:
        try:
            server.quit()
        except Exception:
            server.close()


async def _branded_config(db: AsyncSession) -> tuple[dict, dict]:
    config = dict(await get_value(db, "smtp", {}))
    brand = await get_value(db, "brand", {})
    if not config.get("from_name"):
        config["from_name"] = brand.get("app_name") or "Ent Harness"
    return config, brand


async def test_smtp(db: AsyncSession, recipient: str | None = None) -> dict:
    config, brand = await _branded_config(db)
    app_name = brand.get("app_name") or "Ent Harness"
    recipient = recipient or config.get("from_email") or None
    try:
        await asyncio.to_thread(
            _send_sync,
            config,
            recipient,
            f"{app_name} SMTP 测试邮件",
            f"这是一封来自 {app_name} 的 SMTP 配置测试邮件。\n\n系统邮箱已可用于邀请、审批提醒和身份验证码。",
        )
    except AppError:
        raise
    except (smtplib.SMTPException, OSError, ValueError) as exc:
        raise AppError("smtp_test_failed", f"SMTP 测试失败：{exc}", 502) from exc
    return {"ok": True, "recipient": recipient, "message": "SMTP 连接测试成功" if not recipient else f"测试邮件已发送至 {recipient}"}


async def send_notification_email(db: AsyncSession, recipient: str, subject: str, body: str) -> None:
    config, _brand = await _branded_config(db)
    if not recipient:
        return
    try:
        await asyncio.to_thread(_send_sync, config, recipient, subject, body)
    except AppError:
        raise
    except (smtplib.SMTPException, OSError, ValueError) as exc:
        raise AppError("smtp_send_failed", f"邮件发送失败：{exc}", 502) from exc
