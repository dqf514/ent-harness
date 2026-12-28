from __future__ import annotations

import hashlib
import secrets
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.actor import Actor, max_level
from app.core.config import settings
from app.core.errors import AppError, Forbidden
from app.core.security import hash_password, verify_password
from app.core.utils import utcnow
from app.modules.iam.models import (
    Company,
    ClientHandoff,
    Department,
    EmailVerificationCode,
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


async def reset_user_password(db: AsyncSession, actor: Actor, user_id: str, new_password: str | None = None) -> dict:
    """系统管理员为其他用户签发一次性临时密码，并撤销旧会话与凭证。"""
    if not actor.is_system_admin:
        raise Forbidden("iam.users.reset_password")
    if user_id == actor.user_id:
        raise AppError("cannot_reset_self", "请通过个人菜单修改自己的密码", 400)
    user = await db.get(User, user_id)
    if user is None:
        raise AppError("not_found", "用户不存在", 404)
    if not user.is_active:
        raise AppError("user_inactive", "已停用账号不能重置密码", 409)
    generated = new_password is None
    password = f"Ws{secrets.token_urlsafe(12)}A7" if generated else str(new_password)
    validate_new_password(password)
    now = utcnow()
    was_must_change = user.must_change_password
    user.password_hash = hash_password(password)
    user.must_change_password = True
    user.password_changed_at = now
    user.session_version += 1

    personal_tokens = (await db.execute(select(PersonalToken).where(
        PersonalToken.user_id == user.id, PersonalToken.revoked_at.is_(None),
    ))).scalars().all()
    for token in personal_tokens:
        token.revoked_at = now
    handoffs = (await db.execute(select(ClientHandoff).where(
        ClientHandoff.user_id == user.id, ClientHandoff.consumed_at.is_(None),
    ))).scalars().all()
    for handoff in handoffs:
        handoff.consumed_at = now
    verification_codes = (await db.execute(select(EmailVerificationCode).where(
        EmailVerificationCode.user_id == user.id, EmailVerificationCode.consumed_at.is_(None),
    ))).scalars().all()
    for code in verification_codes:
        code.consumed_at = now

    from app.modules.platform.audit import record_audit

    await record_audit(
        db, actor, "iam.user.password_reset", "iam_user", user.id, user.display_name or user.username,
        before={"must_change_password": was_must_change},
        after={
            "must_change_password": True,
            "session_version_incremented": True,
            "revoked_personal_tokens": len(personal_tokens),
            "revoked_client_handoffs": len(handoffs),
            "revoked_verification_codes": len(verification_codes),
        },
    )
    await db.commit()
    return {
        "reset": True,
        "generated": generated,
        "temporary_password": password if generated else None,
        "must_change_password": True,
        "revoked_personal_tokens": len(personal_tokens),
    }


async def authenticate(db: AsyncSession, username: str, password: str, login_mode: str = "username") -> User | None:
    if login_mode == "email":
        users = (
            await db.execute(select(User).where(func.lower(User.email) == username.lower()).limit(2))
        ).scalars().all()
        user = users[0] if len(users) == 1 else None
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
        rows = (await db.execute(select(Role).where(Role.id.in_(role_ids), Role.is_active.is_(True)))).scalars().all()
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
        session_version=user.session_version,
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
        ("cashier", "出纳", "办理收付款、资金流水与销售收款", {
            "finance.cash": "edit", "finance.vouchers": "read", "finance.reports": "read",
            "sales.receipts": "edit", "sales.invoices": "read", "crm.customer": "read", "agent.chat": "edit",
        }),
        ("accountant", "会计", "审核、过账、报表与期间结账", {
            "finance.vouchers": "owner", "finance.review": "owner", "finance.post": "owner",
            "finance.reports": "read", "finance.period": "edit", "finance.cash": "read",
            "sales.invoices": "owner", "sales.receipts": "read", "agent.chat": "edit",
        }),
        ("internal_auditor", "内审", "只读检查审计证据、流程与财务业务", {
            "platform.audit": "read", "finance.vouchers": "read", "finance.reports": "read",
            "finance.cash": "read", "workflow.monitor": "read", "people.employees": "read",
            "sales.contracts": "read", "sales.invoices": "read", "sales.receipts": "read", "crm.customer": "read",
        }),
        ("hr_specialist", "人事专员", "维护员工档案、合同与日常入转调", {
            "people.employees": "edit", "people.contracts": "edit", "iam.org": "read", "agent.chat": "edit",
        }),
        ("customer_service", "客服专员", "处理客户跟进、服务任务与合同执行查询", {
            "crm.customer": "read", "crm.task": "edit", "sales.contracts": "read", "kb.knowledge": "read", "agent.chat": "edit",
        }),
        ("salesperson", "销售专员", "负责客户、商机、合同制单与执行跟进", {
            "crm.customer": "edit", "crm.opportunity": "edit", "crm.task": "edit", "sales.contracts": "edit",
            "sales.invoices": "read", "sales.receipts": "read", "kb.knowledge": "read", "agent.chat": "edit",
        }),
        ("sales_director", "销售总监", "管理销售团队、合同与经营分析", {
            "crm.customer": "owner", "crm.opportunity": "owner", "crm.task": "owner",
            "sales.contracts": "owner", "sales.invoices": "read", "sales.receipts": "read", "reports.executive": "read", "agent.chat": "edit",
        }),
        ("executive", "总经理", "查看企业经营、现金流、组织与风险报告", {
            "reports.executive": "read", "crm.customer": "read", "finance.reports": "read", "finance.cash": "read",
            "sales.contracts": "read", "sales.invoices": "read", "sales.receipts": "read", "people.employees": "read",
            "workflow.monitor": "read", "platform.audit": "read", "agent.chat": "edit",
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
        # 存量库幂等回填新权限，不覆盖企业自行提高或降低过的其他权限。
        additions = {
            "member": {"chat.use": "edit", "ai.gateway": "edit", "mail.personal": "edit"},
            "finance_manager": {
                "finance.review": "owner", "finance.post": "owner", "finance.period": "owner", "finance.cash": "owner",
            },
            "accountant": {"sales.invoices": "owner"},
            "hr_manager": {"people.contracts": "owner", "people.offboard": "owner", "iam.org": "owner"},
            "crm_manager": {"sales.contracts": "owner", "sales.invoices": "read", "sales.receipts": "read", "reports.executive": "read"},
        }
        for code, permissions in additions.items():
            role = (await db.execute(select(Role).where(Role.code == code))).scalar_one_or_none()
            if role is not None:
                levels = dict(role.levels or {})
                for key, level in permissions.items():
                    levels.setdefault(key, level)
                role.levels = levels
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
            "mail.personal": "edit",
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
            levels={
                "finance.vouchers": "owner", "finance.review": "owner", "finance.post": "owner",
                "finance.reports": "read", "finance.period": "owner", "finance.cash": "owner", "agent.chat": "edit",
            },
        ),
        Role(
            code="hr_manager",
            name="人事主管",
            description="管理组织与人员",
            levels={"people.employees": "owner", "people.contracts": "owner", "people.offboard": "owner", "iam.org": "owner", "agent.chat": "edit"},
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
        "app_name": "WorkSpace",
        "public_base_url": "",
    })
