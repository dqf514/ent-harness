from __future__ import annotations

import asyncio
import re
from io import BytesIO
from pathlib import Path
from uuid import uuid4

from fastapi import UploadFile
from PIL import Image, ImageOps, UnidentifiedImageError
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.actor import Actor
from app.core.config import settings
from app.core.crypto import decrypt_secret, encrypt_secret
from app.core.errors import AppError
from app.core.security import create_file_token
from app.modules.iam.models import Role, User, UserBankAccount, UserEmergencyContact, UserRole
from app.modules.iam.profile_schemas import ProfileUpdate
from app.modules.people.models import Employee


def _avatar_root() -> Path:
    return (Path(settings.upload_dir) / "avatars").resolve()


def _avatar_url(user: User, actor: Actor) -> str:
    if not user.avatar_path:
        return ""
    token = create_file_token(actor.user_id, session_version=actor.session_version)
    version = Path(user.avatar_path).stem[-12:]
    return f"{settings.api_prefix}/iam/avatars/{user.id}?t={token}&v={version}"


def _unlink_avatar(stored_path: str) -> None:
    if not stored_path:
        return
    try:
        path = Path(stored_path).resolve()
        root = _avatar_root()
        if path.parent != root and root in path.parents:
            path.unlink(missing_ok=True)
    except OSError:
        pass


def _encode_avatar(raw: bytes) -> bytes:
    if len(raw) > 8 * 1024 * 1024:
        raise AppError("avatar_too_large", "头像原图不能超过 8MB", 422)
    try:
        with Image.open(BytesIO(raw)) as source:
            if source.format not in ("JPEG", "PNG", "WEBP"):
                raise AppError("invalid_avatar", "仅支持 JPG、PNG 或 WebP 头像图片", 422)
            if source.width * source.height > 40_000_000:
                raise AppError("avatar_too_large", "头像图片像素尺寸过大，请裁剪后重试", 422)
            source.load()
            image = ImageOps.exif_transpose(source).convert("RGB")
    except AppError:
        raise
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError) as exc:
        raise AppError("invalid_avatar", "上传内容不是有效的头像图片", 422) from exc
    side = min(image.width, image.height)
    left, top = (image.width - side) // 2, (image.height - side) // 2
    cropped = image.crop((left, top, left + side, top + side)).resize((512, 512), Image.Resampling.LANCZOS)
    output = BytesIO()
    cropped.save(output, format="JPEG", quality=88, optimize=True)
    return output.getvalue()


async def upload_avatar(db: AsyncSession, actor: Actor, file: UploadFile) -> dict:
    user = await db.get(User, actor.user_id)
    if user is None:
        raise AppError("not_found", "用户不存在", 404)
    raw = await file.read(8 * 1024 * 1024 + 1)
    content = await asyncio.to_thread(_encode_avatar, raw)
    target_dir = _avatar_root() / user.id
    await asyncio.to_thread(target_dir.mkdir, parents=True, exist_ok=True)
    target = (target_dir / f"{uuid4().hex}.jpg").resolve()
    if _avatar_root() not in target.parents:
        raise AppError("forbidden", "头像路径无效", 400)
    await asyncio.to_thread(target.write_bytes, content)
    previous = user.avatar_path
    user.avatar_path = str(target)
    from app.modules.platform.audit import record_audit

    await record_audit(db, actor, "iam.profile.avatar.update", "iam_user", user.id, user.display_name, after={"avatar_updated": True})
    await db.commit()
    if previous != str(target):
        await asyncio.to_thread(_unlink_avatar, previous)
    return await get_profile(db, actor)


async def delete_avatar(db: AsyncSession, actor: Actor) -> dict:
    user = await db.get(User, actor.user_id)
    if user is None:
        raise AppError("not_found", "用户不存在", 404)
    previous = user.avatar_path
    user.avatar_path = ""
    await db.commit()
    await asyncio.to_thread(_unlink_avatar, previous)
    return await get_profile(db, actor)


def _phone(value: str, label: str) -> str:
    value = value.strip()
    if value and not re.fullmatch(r"\+?[0-9][0-9 -]{4,30}", value):
        raise AppError("validation_error", f"{label}格式无效", 422)
    return value


def _bank_number(value: str) -> str:
    normalized = re.sub(r"[ -]", "", value)
    if not re.fullmatch(r"[0-9]{6,32}", normalized):
        raise AppError("validation_error", "银行账号需为 6–32 位数字", 422)
    return normalized


def _primary_index(items: list) -> int:
    return next((index for index, item in enumerate(items) if item.is_primary), 0)


def _decrypt_account(value: str) -> str:
    try:
        return decrypt_secret(value)
    except ValueError as exc:
        raise AppError("profile_data_unavailable", "银行账号暂时无法读取，请检查系统密钥配置", 503) from exc


async def get_profile(db: AsyncSession, actor: Actor) -> dict:
    user = await db.get(User, actor.user_id)
    if user is None:
        raise AppError("not_found", "用户不存在", 404)
    employee = (await db.execute(select(Employee).where(Employee.user_id == actor.user_id))).scalar_one_or_none()
    role_rows = (await db.execute(
        select(UserRole, Role).join(Role, Role.id == UserRole.role_id)
        .where(UserRole.user_id == actor.user_id).order_by(Role.code)
    )).all()
    banks = (await db.execute(
        select(UserBankAccount).where(UserBankAccount.user_id == actor.user_id)
        .order_by(UserBankAccount.is_primary.desc(), UserBankAccount.created_at)
    )).scalars().all()
    contacts = (await db.execute(
        select(UserEmergencyContact).where(UserEmergencyContact.user_id == actor.user_id)
        .order_by(UserEmergencyContact.is_primary.desc(), UserEmergencyContact.created_at)
    )).scalars().all()
    return {
        "avatar_url": _avatar_url(user, actor),
        "display_name": user.display_name or (employee.name if employee else user.username),
        "phone": user.phone or (employee.phone if employee else ""),
        "username": user.username,
        "email": user.email or "",
        "is_system_admin": user.is_system_admin,
        "employee_linked": employee is not None,
        "roles": [
            {"code": role.code, "name": role.name, "scope_type": assignment.scope_type, "scope_id": assignment.scope_id}
            for assignment, role in role_rows
        ],
        "bank_accounts": [
            {
                "id": row.id, "label": row.label, "bank_name": row.bank_name,
                "account_name": row.account_name, "account_number": _decrypt_account(row.account_number_enc),
                "is_primary": row.is_primary,
            }
            for row in banks
        ],
        "emergency_contacts": [
            {
                "id": row.id, "name": row.name, "relationship": row.relationship,
                "phone": row.phone, "is_primary": row.is_primary,
            }
            for row in contacts
        ],
    }


async def save_profile(db: AsyncSession, actor: Actor, payload: ProfileUpdate) -> dict:
    user = await db.get(User, actor.user_id)
    if user is None:
        raise AppError("not_found", "用户不存在", 404)
    display_name = payload.display_name.strip()
    if not display_name:
        raise AppError("validation_error", "姓名不能为空", 422)
    phone = _phone(payload.phone, "手机号")
    before = {
        "display_name_changed": user.display_name != display_name,
        "phone_changed": (user.phone or "") != phone,
        "bank_account_count": len((await db.execute(select(UserBankAccount.id).where(UserBankAccount.user_id == actor.user_id))).scalars().all()),
        "emergency_contact_count": len((await db.execute(select(UserEmergencyContact.id).where(UserEmergencyContact.user_id == actor.user_id))).scalars().all()),
    }

    user.display_name = display_name
    user.phone = phone or None
    employee = (await db.execute(select(Employee).where(Employee.user_id == actor.user_id))).scalar_one_or_none()
    if employee is not None:
        employee.name = display_name
        employee.phone = phone

    bank_primary = _primary_index(payload.bank_accounts)
    contact_primary = _primary_index(payload.emergency_contacts)
    await db.execute(delete(UserBankAccount).where(UserBankAccount.user_id == actor.user_id))
    await db.execute(delete(UserEmergencyContact).where(UserEmergencyContact.user_id == actor.user_id))
    for index, item in enumerate(payload.bank_accounts):
        bank_name = item.bank_name.strip()
        if not bank_name:
            raise AppError("validation_error", "银行名称不能为空", 422)
        db.add(UserBankAccount(
            user_id=actor.user_id,
            label=item.label.strip() or ("默认账户" if index == bank_primary else "银行账户"),
            bank_name=bank_name,
            account_name=item.account_name.strip() or display_name,
            account_number_enc=encrypt_secret(_bank_number(item.account_number)),
            is_primary=index == bank_primary,
        ))
    for index, item in enumerate(payload.emergency_contacts):
        name = item.name.strip()
        if not name:
            raise AppError("validation_error", "紧急联系人姓名不能为空", 422)
        db.add(UserEmergencyContact(
            user_id=actor.user_id,
            name=name,
            relationship=item.relationship.strip(),
            phone=_phone(item.phone, "紧急联系人手机号"),
            is_primary=index == contact_primary,
        ))

    from app.modules.platform.audit import record_audit

    await record_audit(
        db, actor, "iam.profile.update", "iam_user", actor.user_id, display_name,
        before=before,
        after={
            "display_name_changed": before["display_name_changed"],
            "phone_changed": before["phone_changed"],
            "bank_account_count": len(payload.bank_accounts),
            "emergency_contact_count": len(payload.emergency_contacts),
        },
    )
    await db.commit()
    return await get_profile(db, actor)


async def list_emergency_contacts(db: AsyncSession, actor: Actor) -> dict:
    rows = (await db.execute(select(UserEmergencyContact).where(UserEmergencyContact.user_id == actor.user_id).order_by(UserEmergencyContact.is_primary.desc(), UserEmergencyContact.created_at))).scalars().all()
    return {"items": [{"id": row.id, "name": row.name, "relationship": row.relationship, "phone": row.phone, "is_primary": row.is_primary} for row in rows]}


async def add_emergency_contact(db: AsyncSession, actor: Actor, name: str, phone: str, relationship: str = "", is_primary: bool = False) -> dict:
    name = name.strip()
    if not name:
        raise AppError("validation_error", "紧急联系人姓名不能为空", 422)
    existing = (await db.execute(select(UserEmergencyContact).where(UserEmergencyContact.user_id == actor.user_id))).scalars().all()
    if len(existing) >= 10:
        raise AppError("validation_error", "最多保存 10 个紧急联系人", 422)
    if is_primary or not existing:
        for row in existing:
            row.is_primary = False
    row = UserEmergencyContact(user_id=actor.user_id, name=name, relationship=relationship.strip(), phone=_phone(phone, "紧急联系人手机号"), is_primary=is_primary or not existing)
    db.add(row)
    await db.flush()
    from app.modules.platform.audit import record_audit

    await record_audit(db, actor, "iam.profile.emergency_contact.create", "iam_user_emergency_contact", row.id, name, after={"relationship": row.relationship, "is_primary": row.is_primary})
    await db.commit()
    await db.refresh(row)
    return {"id": row.id, "name": row.name, "relationship": row.relationship, "phone": row.phone, "is_primary": row.is_primary}


async def update_emergency_contact(db: AsyncSession, actor: Actor, contact_id: str, **changes) -> dict:
    row = await db.get(UserEmergencyContact, contact_id)
    if row is None or row.user_id != actor.user_id:
        raise AppError("not_found", "紧急联系人不存在", 404)
    if "name" in changes:
        name = str(changes["name"]).strip()
        if not name:
            raise AppError("validation_error", "紧急联系人姓名不能为空", 422)
        row.name = name
    if "relationship" in changes:
        row.relationship = str(changes["relationship"] or "").strip()
    if "phone" in changes:
        row.phone = _phone(str(changes["phone"]), "紧急联系人手机号")
    if changes.get("is_primary"):
        others = (await db.execute(select(UserEmergencyContact).where(UserEmergencyContact.user_id == actor.user_id))).scalars().all()
        for other in others:
            other.is_primary = other.id == row.id
    elif "is_primary" in changes:
        row.is_primary = False
    from app.modules.platform.audit import record_audit

    await record_audit(db, actor, "iam.profile.emergency_contact.update", "iam_user_emergency_contact", row.id, row.name, after={"changed_fields": sorted(changes), "is_primary": row.is_primary})
    await db.commit()
    await db.refresh(row)
    return {"id": row.id, "name": row.name, "relationship": row.relationship, "phone": row.phone, "is_primary": row.is_primary}


async def delete_emergency_contact(db: AsyncSession, actor: Actor, contact_id: str) -> dict:
    row = await db.get(UserEmergencyContact, contact_id)
    if row is None or row.user_id != actor.user_id:
        raise AppError("not_found", "紧急联系人不存在", 404)
    from app.modules.platform.audit import record_audit

    await record_audit(db, actor, "iam.profile.emergency_contact.delete", "iam_user_emergency_contact", row.id, row.name, before={"relationship": row.relationship, "is_primary": row.is_primary})
    await db.delete(row)
    await db.commit()
    return {"deleted": True}
