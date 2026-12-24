from __future__ import annotations

import hashlib
import secrets
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.actor import Actor, max_level
from app.core.config import settings
from app.core.errors import AppError
from app.core.security import hash_password, verify_password
from app.core.utils import utcnow
from app.modules.iam.models import (
    Company,
    Department,
    Membership,
    PersonalToken,
    Role,
    User,
    UserRole,
)


def validate_new_password(password: str) -> None:
    if not 8 <= len(password) <= 128 or not any(c.isalpha() for c in password) or not any(c.isdigit() for c in password):
        raise AppError("weak_password", "新密码需为 8–128 位，并同时包含字母和数字", 422)


async def change_password(db: AsyncSession, user_id: str, current_password: str, new_password: str) -> None:
    user = await db.get(User, user_id)
    if user is None or not user.is_active:
        raise AppError("unauthorized", "用户不存在或已停用", 401)
    if not verify_password(current_password, user.password_hash):
        raise AppError("invalid_password", "当前密码不正确", 422)
    validate_new_password(new_password)
    if verify_password(new_password, user.password_hash):
        raise AppError("password_reused", "新密码不能与当前密码相同", 422)
    user.password_hash = hash_password(new_password)
    user.must_change_password = False
    user.password_changed_at = utcnow()
    await db.commit()


async def authenticate(db: AsyncSession, username: str, password: str, login_mode: str = "username") -> User | None:
    if login_mode == "email":
        user = (
            await db.execute(select(User).where(func.lower(User.email) == username.lower()))
        ).scalar_one_or_none()
    else:
        user = (
            await db.execute(select(User).where(User.username == username))
        ).scalar_one_or_none()
    if user is None or not user.is_active:
        return None
    if not verify_password(password, user.password_hash):
        return None
    return user


def _assignment_in_scope(assignment: UserRole, company_ids: set[str], department_ids: set[str]) -> bool:
    if assignment.scope_type == "global":
        return True
    if assignment.scope_type == "company":
        return assignment.scope_id in company_ids
    if assignment.scope_type == "department":
        return assignment.scope_id in department_ids
    return False


async def build_actor(db: AsyncSession, user_id: str) -> Actor | None:
    user = await db.get(User, user_id)
    if user is None or not user.is_active:
        return None

    memberships = (
        await db.execute(select(Membership).where(Membership.user_id == user_id))
    ).scalars().all()
    company_ids = {m.company_id for m in memberships}
    department_ids = {m.department_id for m in memberships}

    assignments = (
        await db.execute(select(UserRole).where(UserRole.user_id == user_id))
    ).scalars().all()
    role_ids = {a.role_id for a in assignments}
    roles: dict[str, Role] = {}
    if role_ids:
        rows = (await db.execute(select(Role).where(Role.id.in_(role_ids)))).scalars().all()
        roles = {r.id: r for r in rows}

    permissions: dict[str, str] = {}
    role_codes: set[str] = set()
    for assignment in assignments:
        role = roles.get(assignment.role_id)
        if role is None:
            continue
        if not _assignment_in_scope(assignment, company_ids, department_ids):
            continue
        role_codes.add(role.code)
        for key, level in (role.levels or {}).items():
            permissions[key] = max_level(permissions.get(key, "none"), level)

    return Actor(
        user_id=user.id,
        username=user.username,
        display_name=user.display_name or user.username,
        is_system_admin=user.is_system_admin,
        company_ids=frozenset(company_ids),
        department_ids=frozenset(department_ids),
        role_codes=frozenset(role_codes),
        permissions=permissions,
        must_change_password=user.must_change_password,
    )


# ---------------- personal access tokens ----------------

def hash_token(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


async def create_personal_token(
    db: AsyncSession, user_id: str, name: str, expires_days: int | None
) -> tuple[PersonalToken, str]:
    raw = "ent_" + secrets.token_urlsafe(32)
    row = PersonalToken(
        user_id=user_id,
        name=name.strip() or "未命名令牌",
        prefix=raw[:12],
        token_hash=hash_token(raw),
        scopes=[],
        expires_at=utcnow() + timedelta(days=expires_days) if expires_days else None,
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return row, raw


async def authenticate_personal_token(db: AsyncSession, raw: str) -> Actor | None:
    row = (
        await db.execute(select(PersonalToken).where(PersonalToken.token_hash == hash_token(raw)))
    ).scalar_one_or_none()
    if row is None or row.revoked_at is not None:
        return None
    if row.expires_at is not None and row.expires_at.replace(tzinfo=None) < utcnow().replace(tzinfo=None):
        return None
    actor = await build_actor(db, row.user_id)
    if actor is None:
        return None
    row.last_used_at = utcnow()
    await db.commit()
    return actor


async def _ensure_operational_roles(db: AsyncSession) -> None:
    """为新企业补齐可直接分配的岗位角色，也为存量开发库幂等回填。"""
    templates = (
        ("workflow_admin", "流程管理员", "设计、发布流程并监控全部流程实例", {
            "workflow.self": "owner", "workflow.design": "owner", "workflow.monitor": "owner",
            "chat.use": "edit", "agent.chat": "edit",
        }),
        ("inventory_manager", "库存主管", "管理物料、往来单位与合同", {
            "inventory.materials": "owner", "inventory.partners": "owner", "inventory.contracts": "owner",
            "workflow.self": "edit", "chat.use": "edit", "agent.chat": "edit",
        }),
        ("meeting_manager", "会议管理员", "组织会议、管理参会人与录制", {
            "meeting.join": "edit", "meeting.manage": "owner", "chat.use": "edit", "agent.chat": "edit",
        }),
        ("data_manager", "数据表管理员", "管理业务数据表结构与记录", {
            "data.records": "owner", "data.schema": "owner", "chat.use": "edit", "agent.chat": "edit",
        }),
        ("ai_admin", "AI 管理员", "管理模型、供应商、配额与用量监控", {
            "ai.gateway": "edit", "ai.models": "owner", "ai.providers": "owner", "ai.quota": "owner",
            "ai.usage": "owner", "agent.chat": "edit", "agent.tools": "owner", "agent.approve": "owner",
        }),
    )
    existing = set((await db.execute(select(Role.code).where(Role.code.in_([item[0] for item in templates])))).scalars().all())
    for code, name, description, levels in templates:
        if code not in existing:
            db.add(Role(code=code, name=name, description=description, levels=levels, is_system=True))


async def seed_defaults(db: AsyncSession) -> None:
    """幂等种子：默认角色、示例公司/部门、admin 与 demo 账号。"""
    await _ensure_operational_roles(db)
    existing = (
        await db.execute(select(User).where(User.username == "admin"))
    ).scalar_one_or_none()
    if existing is not None:
        # 存量库回填：普通成员角色补齐新模块权限
        member_role = (await db.execute(select(Role).where(Role.code == "member"))).scalar_one_or_none()
        if member_role is not None:
            levels = dict(member_role.levels or {})
            levels.setdefault("chat.use", "edit")
            levels.setdefault("ai.gateway", "edit")
            member_role.levels = levels
        await db.commit()
        return

    system_admin_role = Role(
        code="system_admin",
        name="系统管理员",
        description="拥有全系统所有权",
        levels={},
        is_system=True,
    )
    member_role = Role(
        code="member",
        name="普通成员",
        description="日常申请与基础业务查询",
        levels={
            "workflow.self": "edit",
            "crm.customer": "read",
            "kb.knowledge": "read",
            "agent.chat": "edit",
            "meeting.join": "read",
            "chat.use": "edit",
            "ai.gateway": "edit",
        },
        is_system=True,
    )
    extra_roles = [
        Role(
            code="crm_manager",
            name="销售主管",
            description="管理客户、商机与任务",
            levels={
                "crm.customer": "owner",
                "crm.opportunity": "edit",
                "crm.task": "edit",
                "kb.knowledge": "read",
                "agent.chat": "edit",
            },
        ),
        Role(
            code="kb_editor",
            name="知识库编辑",
            description="维护知识库与文档",
            levels={"kb.knowledge": "edit", "crm.customer": "read", "agent.chat": "edit"},
        ),
        Role(
            code="finance_manager",
            name="财务主管",
            description="管理财务模块与报表",
            levels={"finance.vouchers": "owner", "finance.reports": "read", "agent.chat": "edit"},
        ),
        Role(
            code="hr_manager",
            name="人事主管",
            description="管理组织与人员",
            levels={"people.employees": "owner", "iam.org": "read", "agent.chat": "edit"},
        ),
    ]
    db.add_all([system_admin_role, member_role, *extra_roles])
    await db.flush()

    company = Company(code="ent", name="ENT 示例公司")
    db.add(company)
    await db.flush()
    dept = Department(company_id=company.id, name="总部")
    db.add(dept)
    await db.flush()

    admin = User(
        username="admin",
        display_name="系统管理员",
        email="admin@example.com",
        password_hash=hash_password("admin123"),
        must_change_password=True,
        is_system_admin=True,
    )
    demo = User(
        username="demo",
        display_name="示例成员",
        email="demo@example.com",
        password_hash=hash_password("demo1234"),
        is_system_admin=False,
    ) if settings.env == "dev" else None
    db.add(admin)
    if demo is not None:
        db.add(demo)
    await db.flush()

    db.add(Membership(user_id=admin.id, company_id=company.id, department_id=dept.id, is_primary=True))
    db.add(UserRole(user_id=admin.id, role_id=system_admin_role.id, scope_type="global"))
    if demo is not None:
        db.add(Membership(user_id=demo.id, company_id=company.id, department_id=dept.id, is_primary=True))
        db.add(UserRole(user_id=demo.id, role_id=member_role.id, scope_type="global"))
    await db.flush()

    # 全新安装必须进入企业初始化；存量库没有该键时才走兼容判断。
    from app.core.settings_store import set_value

    await set_value(db, "brand", {
        "setup_completed": False,
        "company_id": company.id,
        "company_name": company.name,
        "app_name": "Ent Harness",
        "public_base_url": "",
    })
