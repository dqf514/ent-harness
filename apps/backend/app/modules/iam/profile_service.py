from __future__ import annotations

import re

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.actor import Actor
from app.core.crypto import decrypt_secret, encrypt_secret
from app.core.errors import AppError
from app.modules.iam.models import Role, User, UserBankAccount, UserEmergencyContact, UserRole
from app.modules.iam.profile_schemas import ProfileUpdate
from app.modules.people.models import Employee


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
