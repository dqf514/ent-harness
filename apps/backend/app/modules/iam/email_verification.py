"""基于统一 SMTP 的邮箱身份验证码，当前用于自助找回密码。"""
from __future__ import annotations

import hashlib
import secrets
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.core.settings_store import get_value
from app.core.utils import utcnow
from app.modules.iam.models import EmailVerificationCode, User
from app.modules.iam.service import validate_new_password
from app.modules.iam.service import hash_password
from app.modules.platform.mailer import send_notification_email

PASSWORD_RESET = "password_reset"
GENERIC_MESSAGE = "如果该邮箱已绑定可用账号，验证码将发送到邮箱，请查收。"


def _naive(value):
    return value.replace(tzinfo=None) if value.tzinfo else value


def _code_hash(user_id: str, purpose: str, code: str) -> str:
    return hashlib.sha256(f"{user_id}:{purpose}:{code}".encode("utf-8")).hexdigest()


async def request_password_reset(db: AsyncSession, email: str) -> dict:
    email = email.strip().lower()
    if "@" not in email:
        raise AppError("validation_error", "请输入有效邮箱地址", 422)
    smtp = await get_value(db, "smtp", {})
    if not smtp.get("host") or not smtp.get("from_email"):
        raise AppError("smtp_not_configured", "系统邮箱尚未配置，请联系管理员", 503)

    user = (
        await db.execute(select(User).where(func.lower(User.email) == email, User.is_active.is_(True)))
    ).scalar_one_or_none()
    if user is None:
        return {"ok": True, "message": GENERIC_MESSAGE}

    latest = (
        await db.execute(
            select(EmailVerificationCode)
            .where(EmailVerificationCode.user_id == user.id, EmailVerificationCode.purpose == PASSWORD_RESET)
            .order_by(EmailVerificationCode.created_at.desc())
        )
    ).scalars().first()
    if latest is not None and _naive(latest.created_at) > _naive(utcnow()) - timedelta(seconds=60):
        return {"ok": True, "message": GENERIC_MESSAGE}

    active = (
        await db.execute(
            select(EmailVerificationCode).where(
                EmailVerificationCode.user_id == user.id,
                EmailVerificationCode.purpose == PASSWORD_RESET,
                EmailVerificationCode.consumed_at.is_(None),
            )
        )
    ).scalars().all()
    now = utcnow()
    for row in active:
        row.consumed_at = now
    code = f"{secrets.randbelow(900000) + 100000:06d}"
    row = EmailVerificationCode(
        user_id=user.id,
        purpose=PASSWORD_RESET,
        code_hash=_code_hash(user.id, PASSWORD_RESET, code),
        expires_at=now + timedelta(minutes=10),
    )
    db.add(row)
    brand = await get_value(db, "brand", {})
    app_name = brand.get("app_name") or "WorkSpace"
    await send_notification_email(
        db,
        user.email or email,
        f"{app_name} 密码重置验证码",
        f"您好，{user.display_name or user.username}：\n\n"
        f"您正在重置 {app_name} 账号密码，验证码为：{code}\n\n"
        "验证码 10 分钟内有效，仅可使用一次。若非本人操作，请忽略此邮件并联系管理员。",
    )
    await db.commit()
    return {"ok": True, "message": GENERIC_MESSAGE, "expires_in": 600}


async def confirm_password_reset(db: AsyncSession, email: str, code: str, new_password: str) -> dict:
    email = email.strip().lower()
    validate_new_password(new_password)
    user = (
        await db.execute(select(User).where(func.lower(User.email) == email, User.is_active.is_(True)))
    ).scalar_one_or_none()
    row = None
    if user is not None:
        row = (
            await db.execute(
                select(EmailVerificationCode)
                .where(
                    EmailVerificationCode.user_id == user.id,
                    EmailVerificationCode.purpose == PASSWORD_RESET,
                    EmailVerificationCode.consumed_at.is_(None),
                )
                .order_by(EmailVerificationCode.created_at.desc())
            )
        ).scalars().first()
    now = utcnow()
    if (
        user is None
        or row is None
        or _naive(row.expires_at) < _naive(now)
        or row.attempts >= 5
    ):
        raise AppError("invalid_email_code", "验证码无效或已过期，请重新获取", 422)
    row.attempts += 1
    if row.code_hash != _code_hash(user.id, PASSWORD_RESET, code.strip()):
        await db.commit()
        raise AppError("invalid_email_code", "验证码不正确，请重新输入", 422)

    active = (
        await db.execute(
            select(EmailVerificationCode).where(
                EmailVerificationCode.user_id == user.id,
                EmailVerificationCode.purpose == PASSWORD_RESET,
                EmailVerificationCode.consumed_at.is_(None),
            )
        )
    ).scalars().all()
    for item in active:
        item.consumed_at = now
    user.password_hash = hash_password(new_password)
    user.must_change_password = False
    user.password_changed_at = now
    user.session_version += 1
    await db.commit()
    return {"ok": True, "message": "密码已重置，请使用新密码登录"}
