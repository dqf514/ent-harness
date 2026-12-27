"""企业首次初始化服务：公司、组织、用户和账套的实际落库流程。"""
from __future__ import annotations

import re
import secrets
from urllib.parse import urlparse
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.actor import Actor
from app.core.errors import AppError, Forbidden
from app.core.security import hash_password
from app.core.settings_store import get_value, update_dict
from app.core.utils import utcnow
from app.modules.finance.models import AccountSet
from app.modules.finance.schemas import AccountSetCreate
from app.modules.finance.service import activate_account_set, create_account_set, current_account_set, seed_defaults as seed_finance_defaults
from app.modules.iam.models import Company, Department, Membership, Role, User, UserRole
from app.modules.iam.service import validate_new_password
from app.modules.platform.mailer import send_notification_email


def _admin(actor: Actor) -> None:
    if not actor.is_system_admin:
        raise Forbidden("platform.settings")


def _validate_url(value: str) -> str:
    value = value.strip().rstrip("/")
    parsed = urlparse(value)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise AppError("validation_error", "请填写完整的可用域名，例如 https://ent.example.com", 422)
    if parsed.query or parsed.fragment:
        raise AppError("validation_error", "域名不能包含查询参数或锚点", 422)
    return value


def _validate_timezone(value: str) -> str:
    value = value or "Asia/Shanghai"
    try:
        ZoneInfo(value)
    except ZoneInfoNotFoundError as exc:
        raise AppError("validation_error", "企业时区设置无效", 422) from exc
    return value


async def setup_status(db: AsyncSession, actor: Actor) -> dict:
    brand = await get_value(db, "brand", {})
    smtp = await get_value(db, "smtp", {})
    companies = (await db.execute(select(Company).order_by(Company.created_at))).scalars().all()
    departments = (await db.execute(select(func.count(Department.id)))).scalar_one()
    users_count = (await db.execute(select(func.count(User.id)))).scalar_one()
    account_set = await current_account_set(db)
    # 兼容旧库：未保存过 setup_completed 时按已有公司判定为已完成，避免强制老用户重新初始化
    completed = brand.get("setup_completed")
    if completed is None:
        completed = bool(companies)
    steps = {
        "company": bool(brand.get("public_base_url") and companies),
        "smtp": bool(smtp.get("host") and smtp.get("from_email")),
        "organization": departments > 0,
        "finance": account_set is not None,
    }
    return {
        "setup_completed": bool(completed),
        "is_admin": actor.is_system_admin,
        "steps": steps,
        "company": {
            "id": brand.get("company_id") or (companies[0].id if companies else None),
            "name": companies[0].name if companies else brand.get("company_name", ""),
            "code": companies[0].code if companies else "",
            "app_name": brand.get("app_name", "WorkSpace"),
            "public_base_url": brand.get("public_base_url", ""),
            "timezone": brand.get("timezone", "Asia/Shanghai"),
        },
        "smtp_configured": steps["smtp"],
        "department_count": departments,
        "user_count": users_count,
        "account_set": None if account_set is None else {
            "id": account_set.id,
            "name": account_set.name,
            "code": account_set.code,
            "currency": account_set.currency,
            "voucher_prefix": account_set.voucher_prefix,
        },
    }


async def save_company(db: AsyncSession, actor: Actor, payload: dict) -> dict:
    _admin(actor)
    name = str(payload.get("name") or "").strip()
    if not name:
        raise AppError("validation_error", "企业名称不能为空", 422)
    code = re.sub(r"[^A-Za-z0-9_-]", "", str(payload.get("code") or "").upper()) or "ENT"
    public_url = _validate_url(str(payload.get("public_base_url") or ""))
    timezone = _validate_timezone(str(payload.get("timezone") or "Asia/Shanghai"))
    companies = (await db.execute(select(Company).order_by(Company.created_at))).scalars().all()
    company = companies[0] if companies else Company(code=code, name=name)
    company.name = name
    company.code = code
    company.is_active = True
    if not companies:
        db.add(company)
    await db.flush()

    admin_user = await db.get(User, actor.user_id)
    if admin_user is None:
        raise AppError("not_found", "当前管理员不存在", 404)
    if payload.get("display_name"):
        admin_user.display_name = str(payload["display_name"]).strip()
    if payload.get("email"):
        email = str(payload["email"]).strip()
        if "@" not in email:
            raise AppError("validation_error", "管理员邮箱格式不正确", 422)
        email_owner = (await db.execute(select(User).where(func.lower(User.email) == email.lower(), User.id != admin_user.id))).first()
        if email_owner:
            raise AppError("email_exists", "管理员邮箱已被其他用户使用", 409)
        admin_user.email = email
    if payload.get("new_password"):
        password = str(payload["new_password"])
        validate_new_password(password)
        admin_user.password_hash = hash_password(password)
        admin_user.must_change_password = False
        admin_user.password_changed_at = utcnow()

    brand = await update_dict(
        db,
        "brand",
        {
            "company_id": company.id,
            "company_name": name,
            "app_name": str(payload.get("app_name") or "WorkSpace").strip() or "WorkSpace",
            "public_base_url": public_url,
            "timezone": timezone,
        },
    )
    await db.commit()
    return {"company": brand, "status": await setup_status(db, actor)}


async def save_organization(db: AsyncSession, actor: Actor, payload: dict) -> dict:
    _admin(actor)
    brand = await get_value(db, "brand", {})
    company = await db.get(Company, brand.get("company_id") or "")
    if company is None:
        company = (await db.execute(select(Company).order_by(Company.created_at))).scalars().first()
    if company is None:
        raise AppError("company_required", "请先完成企业信息与域名配置", 422)

    department_names = [str(item.get("name") or "").strip() for item in payload.get("departments", [])]
    department_names = [name for name in department_names if name]
    if not department_names:
        department_names = ["总部"]
    departments: list[Department] = []
    for name in department_names:
        existing = (
            await db.execute(select(Department).where(Department.company_id == company.id, Department.name == name, Department.parent_id.is_(None)))
        ).scalar_one_or_none()
        if existing is None:
            existing = Department(company_id=company.id, name=name, parent_id=None)
            db.add(existing)
        departments.append(existing)
    await db.flush()
    first_department = departments[0]
    member_role = (await db.execute(select(Role).where(Role.code == "member"))).scalar_one_or_none()

    created_users: list[dict] = []
    for item in payload.get("users", []):
        username = str(item.get("username") or "").strip()
        display_name = str(item.get("display_name") or username).strip()
        email = str(item.get("email") or "").strip()
        if not username or not re.fullmatch(r"[A-Za-z0-9_.-]{2,64}", username):
            raise AppError("validation_error", f"用户名 {username or '(空)'} 只能包含字母、数字、点、下划线和短横线", 422)
        if email and "@" not in email:
            raise AppError("validation_error", f"用户 {username} 的邮箱格式不正确", 422)
        user = (await db.execute(select(User).where(User.username == username))).scalar_one_or_none()
        if email:
            email_owner = (await db.execute(select(User).where(func.lower(User.email) == email.lower()))).first()
            if email_owner is not None and (user is None or email_owner.id != user.id):
                raise AppError("email_exists", f"邮箱 {email} 已被其他用户使用", 409)
        generated_password = None
        if user is None:
            generated_password = str(item.get("password") or "") or secrets.token_urlsafe(10)
            user = User(
                username=username,
                display_name=display_name,
                email=email or None,
                password_hash=hash_password(generated_password),
                must_change_password=True,
                is_active=True,
                is_system_admin=False,
            )
            db.add(user)
            await db.flush()
        if member_role is not None:
            has_role = (
                await db.execute(select(UserRole).where(UserRole.user_id == user.id, UserRole.role_id == member_role.id))
            ).scalar_one_or_none()
            if has_role is None:
                db.add(UserRole(user_id=user.id, role_id=member_role.id, scope_type="global"))
        membership = (
            await db.execute(
                select(Membership).where(
                    Membership.user_id == user.id,
                    Membership.company_id == company.id,
                    Membership.department_id == first_department.id,
                )
            )
        ).scalar_one_or_none()
        if membership is None:
            db.add(Membership(user_id=user.id, company_id=company.id, department_id=first_department.id, is_primary=True))
        created_users.append({"username": username, "display_name": display_name, "email": email, "initial_password": generated_password, "send_invite": bool(item.get("send_invite"))})

    await db.commit()
    invited: list[str] = []
    skipped: list[str] = []
    for item in created_users:
        if item["email"] and item.get("send_invite"):
            try:
                await send_notification_email(
                    db,
                    item["email"],
                    f"欢迎加入 {brand.get('app_name') or 'WorkSpace'}",
                    f"{item['display_name']}，您好！\n\n管理员已为您创建账号：{item['username']}\n"
                    f"初始密码：{item['initial_password'] or '由管理员单独告知'}\n"
                    f"登录地址：{brand.get('public_base_url', '')}\n请登录后及时修改密码。",
                )
                invited.append(item["username"])
            except AppError as exc:
                skipped.append(f"{item['username']}（{exc.message}）")
        else:
            skipped.append(item["username"])
    return {
        "departments": [{"id": d.id, "name": d.name} for d in departments],
        "users": created_users,
        "invited": invited,
        "invite_skipped": skipped,
        "status": await setup_status(db, actor),
    }


async def save_finance_setup(db: AsyncSession, actor: Actor, payload: dict) -> dict:
    _admin(actor)
    name = str(payload.get("name") or "默认账套").strip()
    code = str(payload.get("code") or "DEFAULT").strip().upper()
    account_set = (await db.execute(select(AccountSet).where(AccountSet.code == code))).scalar_one_or_none()
    if account_set is None:
        created = await create_account_set(
            db,
            actor,
            AccountSetCreate(
                name=name,
                code=code,
                currency=str(payload.get("currency") or "CNY"),
                fiscal_year_start_month=int(payload.get("fiscal_year_start_month") or 1),
                voucher_prefix=str(payload.get("voucher_prefix") or "记"),
            ),
        )
        account_set_id = created["id"]
    else:
        account_set_id = account_set.id
        await activate_account_set(db, actor, account_set_id)
    await seed_finance_defaults(db)
    await db.commit()
    return {"account_set_id": account_set_id, "status": await setup_status(db, actor)}


async def complete_setup(db: AsyncSession, actor: Actor) -> dict:
    _admin(actor)
    status = await setup_status(db, actor)
    missing = [key for key in ("company", "organization", "finance") if not status["steps"][key]]
    if missing:
        raise AppError("setup_incomplete", f"请先完成以下初始化步骤：{', '.join(missing)}", 422)
    await update_dict(db, "brand", {"setup_completed": True, "setup_completed_at": utcnow().isoformat()})
    await db.commit()
    return await setup_status(db, actor)


async def reset_setup(db: AsyncSession, actor: Actor) -> dict:
    from app.core.config import settings

    _admin(actor)
    if settings.env != "dev":
        raise AppError("not_allowed", "仅开发环境支持重新演示初始化", 403)
    await update_dict(db, "brand", {"setup_completed": False, "setup_completed_at": None})
    await db.commit()
    return await setup_status(db, actor)
