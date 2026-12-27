"""官网首次注册与网页到桌面客户端的安全登录交接。"""
from __future__ import annotations

import hashlib
import re
import secrets
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.actor import Actor
from app.core.errors import AppError
from app.core.security import create_access_token, hash_password
from app.core.settings_store import SystemSetting, get_value, update_dict
from app.core.utils import utcnow
from app.modules.iam.models import ClientHandoff, Company, Department, Membership, Role, User, UserRole
from app.modules.iam.service import build_actor, validate_new_password


def _naive(value):
    return value.replace(tzinfo=None) if value.tzinfo else value


def _hash_ticket(ticket: str) -> str:
    return hashlib.sha256(ticket.encode("utf-8")).hexdigest()


async def registration_available(db: AsyncSession) -> bool:
    brand = await get_value(db, "brand", {})
    completed = brand.get("setup_completed")
    if completed is None:
        completed = (await db.execute(select(Company.id))).first() is not None
    return not bool(completed) and not bool(brand.get("registration_completed"))


async def register_company(db: AsyncSession, payload: dict) -> dict:
    """首个官网账号成为企业管理员；每个部署仅允许一次公开注册。"""
    if not await registration_available(db):
        raise AppError("registration_closed", "当前企业已完成初始化，请联系管理员邀请成员", 403)
    # PostgreSQL 下锁定品牌配置行，避免两个并发首注都创建管理员。
    locked_brand = await db.get(SystemSetting, "brand", with_for_update=True)
    if locked_brand is not None and (
        locked_brand.value.get("registration_completed") or locked_brand.value.get("setup_completed")
    ):
        raise AppError("registration_closed", "企业管理员已注册，请直接登录", 403)
    company_name = str(payload.get("company_name") or "").strip()
    display_name = str(payload.get("display_name") or "").strip()
    email = str(payload.get("email") or "").strip().lower()
    password = str(payload.get("password") or "")
    if not 2 <= len(company_name) <= 128:
        raise AppError("validation_error", "企业名称需为 2–128 个字符", 422)
    if not display_name or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise AppError("validation_error", "请填写姓名和有效邮箱地址", 422)
    validate_new_password(password)

    if (await db.execute(select(User.id).where(func.lower(User.email) == email))).first() is not None:
        raise AppError("email_exists", "该邮箱已注册，请直接登录", 409)
    base_username = re.sub(r"[^A-Za-z0-9_.-]", "", email.split("@", 1)[0])[:48] or "owner"
    if len(base_username) < 2:
        base_username = f"owner_{base_username}"
    username = base_username
    suffix = 1
    while (await db.execute(select(User.id).where(User.username == username))).first() is not None:
        suffix += 1
        username = f"{base_username}_{suffix}"

    company = (await db.execute(select(Company).order_by(Company.created_at))).scalars().first()
    if company is None:
        company = Company(code="ENT", name=company_name)
        db.add(company)
        await db.flush()
    company.name = company_name
    department = (
        await db.execute(select(Department).where(Department.company_id == company.id).order_by(Department.sort_order))
    ).scalars().first()
    if department is None:
        department = Department(company_id=company.id, name="总部")
        db.add(department)
        await db.flush()
    role = (await db.execute(select(Role).where(Role.code == "system_admin"))).scalar_one_or_none()
    if role is None:
        raise AppError("configuration_error", "系统管理员角色尚未初始化", 503)

    user = User(
        username=username,
        display_name=display_name,
        email=email,
        password_hash=hash_password(password),
        password_changed_at=utcnow(),
        must_change_password=False,
        is_system_admin=True,
        is_active=True,
    )
    db.add(user)
    await db.flush()
    db.add(Membership(user_id=user.id, company_id=company.id, department_id=department.id, is_primary=True))
    db.add(UserRole(user_id=user.id, role_id=role.id, scope_type="global"))

    # 官网注册替代全新安装的引导管理员，避免默认账号继续有效。
    bootstrap_users = (
        await db.execute(select(User).where(User.username.in_(["admin", "demo"]), User.id != user.id))
    ).scalars().all()
    for bootstrap in bootstrap_users:
        if bootstrap.username == "demo" or bootstrap.must_change_password:
            bootstrap.is_active = False
    await update_dict(db, "brand", {
        "company_id": company.id,
        "company_name": company_name,
        "registration_completed": True,
        "registered_at": utcnow().isoformat(),
    })
    await db.commit()
    actor = await build_actor(db, user.id)
    if actor is None:
        raise AppError("configuration_error", "企业账号创建失败", 500)
    return {
        "access_token": create_access_token(user.id, ttl_minutes=60 * 24 * 30, session_version=user.session_version),
        "token_type": "bearer",
        "remember_me": True,
        "actor": actor.to_dict(),
    }


async def issue_client_handoff(db: AsyncSession, actor: Actor) -> dict:
    active = (
        await db.execute(select(ClientHandoff).where(
            ClientHandoff.user_id == actor.user_id,
            ClientHandoff.consumed_at.is_(None),
        ))
    ).scalars().all()
    now = utcnow()
    for row in active:
        row.consumed_at = now
    ticket = "ent_connect_" + secrets.token_urlsafe(32)
    db.add(ClientHandoff(
        user_id=actor.user_id,
        code_hash=_hash_ticket(ticket),
        expires_at=now + timedelta(minutes=2),
    ))
    await db.commit()
    return {"ticket": ticket, "expires_in": 120}


async def exchange_client_handoff(db: AsyncSession, ticket: str) -> dict:
    if not ticket.startswith("ent_connect_"):
        raise AppError("invalid_handoff", "客户端登录凭证无效，请回到官网重试", 422)
    row = (
        await db.execute(
            select(ClientHandoff).where(ClientHandoff.code_hash == _hash_ticket(ticket)).with_for_update()
        )
    ).scalar_one_or_none()
    now = utcnow()
    if row is None or row.consumed_at is not None or _naive(row.expires_at) < _naive(now):
        raise AppError("handoff_expired", "客户端登录凭证已失效，请回到官网重新打开", 422)
    actor = await build_actor(db, row.user_id)
    if actor is None:
        raise AppError("handoff_expired", "账号不可用，请联系管理员", 422)
    row.consumed_at = now
    await db.commit()
    return {
        "access_token": create_access_token(actor.user_id, ttl_minutes=60 * 24 * 30, session_version=actor.session_version),
        "token_type": "bearer",
        "remember_me": True,
        "actor": actor.to_dict(),
    }
