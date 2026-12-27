from __future__ import annotations

import re
import secrets
from datetime import date, timedelta

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.actor import Actor
from app.core.errors import AppError, Forbidden
from app.core.security import hash_password
from app.core.time import business_today
from app.core.utils import utcnow
from app.modules.iam.models import Department, Membership, PersonalToken, Role, User, UserRole
from app.modules.iam.service import validate_new_password
from app.modules.people.models import Employee, EmployeeContract, EmployeeEvent
from app.modules.people.schemas import (
    ContractTerminate,
    EmployeeContractCreate,
    EmployeeCreate,
    EmployeeOffboard,
    EmployeeProbationPass,
    EmployeeTransfer,
    EmployeeUpdate,
)


def _require(actor: Actor, permission: str, level: str = "read") -> None:
    if not actor.can(permission, level):
        raise Forbidden(permission)


def _date(value: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise AppError("validation_error", "日期必须为有效的 YYYY-MM-DD", 422) from exc


def _employee_out(row: Employee, department_name: str = "", user: User | None = None) -> dict:
    return {
        "id": row.id, "employee_no": row.employee_no, "user_id": row.user_id,
        "company_id": row.company_id, "department_id": row.department_id,
        "department_name": department_name, "name": row.name, "email": row.email,
        "phone": row.phone, "job_title": row.job_title, "employment_type": row.employment_type,
        "status": row.status, "hire_date": row.hire_date, "probation_end_date": row.probation_end_date,
        "termination_date": row.termination_date, "termination_reason": row.termination_reason,
        "account_active": user.is_active if user else None,
        "username": user.username if user else "",
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


def _contract_out(row: EmployeeContract, today: date | None = None) -> dict:
    today = today or date.today()
    display_status = row.status
    if row.status == "active" and _date(row.end_date) < today:
        display_status = "expired"
    return {
        "id": row.id, "employee_id": row.employee_id, "contract_no": row.contract_no,
        "contract_type": row.contract_type, "start_date": row.start_date, "end_date": row.end_date,
        "signed_date": row.signed_date, "status": row.status, "display_status": display_status,
        "notes": row.notes, "created_at": row.created_at.isoformat() if row.created_at else None,
    }


def _event_out(row: EmployeeEvent) -> dict:
    return {
        "id": row.id, "employee_id": row.employee_id, "event_type": row.event_type,
        "effective_date": row.effective_date, "from_department_id": row.from_department_id,
        "to_department_id": row.to_department_id, "from_job_title": row.from_job_title,
        "to_job_title": row.to_job_title, "reason": row.reason, "payload": row.payload,
        "actor_id": row.actor_id, "created_at": row.created_at.isoformat() if row.created_at else None,
    }


async def _employee(db: AsyncSession, employee_id: str) -> Employee:
    row = await db.get(Employee, employee_id)
    if row is None:
        raise AppError("not_found", "员工不存在", 404)
    return row


def _event(db: AsyncSession, actor: Actor, employee: Employee, event_type: str, effective_date: str, reason: str = "", *, before: dict | None = None, payload: dict | None = None) -> None:
    db.add(EmployeeEvent(
        employee_id=employee.id, event_type=event_type, effective_date=effective_date,
        from_department_id=(before or {}).get("department_id"),
        to_department_id=employee.department_id,
        from_job_title=(before or {}).get("job_title", ""),
        to_job_title=employee.job_title,
        reason=reason, payload=payload or {}, actor_id=actor.user_id,
    ))


async def list_employees(db: AsyncSession, actor: Actor, *, q: str = "", status: str = "", department_id: str = "") -> dict:
    _require(actor, "people.employees")
    stmt = select(Employee)
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(Employee.name.ilike(like), Employee.employee_no.ilike(like), Employee.job_title.ilike(like)))
    if status:
        stmt = stmt.where(Employee.status == status)
    if department_id:
        stmt = stmt.where(Employee.department_id == department_id)
    rows = (await db.execute(stmt.order_by(Employee.status, Employee.employee_no).limit(500))).scalars().all()
    department_ids = {row.department_id for row in rows}
    user_ids = {row.user_id for row in rows if row.user_id}
    departments = (await db.execute(select(Department).where(Department.id.in_(department_ids)))).scalars().all() if department_ids else []
    users = (await db.execute(select(User).where(User.id.in_(user_ids)))).scalars().all() if user_ids else []
    dept_map = {row.id: row.name for row in departments}
    user_map = {row.id: row for row in users}
    return {"items": [_employee_out(row, dept_map.get(row.department_id, ""), user_map.get(row.user_id)) for row in rows]}


async def get_employee(db: AsyncSession, actor: Actor, employee_id: str) -> dict:
    _require(actor, "people.employees")
    row = await _employee(db, employee_id)
    department = await db.get(Department, row.department_id)
    user = await db.get(User, row.user_id) if row.user_id else None
    contracts = (await db.execute(select(EmployeeContract).where(EmployeeContract.employee_id == row.id).order_by(EmployeeContract.start_date.desc()))).scalars().all()
    events = (await db.execute(select(EmployeeEvent).where(EmployeeEvent.employee_id == row.id).order_by(EmployeeEvent.created_at.desc()))).scalars().all()
    today = await business_today(db)
    return {"employee": _employee_out(row, department.name if department else "", user), "contracts": [_contract_out(item, today) for item in contracts], "events": [_event_out(item) for item in events]}


async def create_employee(db: AsyncSession, actor: Actor, payload: EmployeeCreate) -> dict:
    _require(actor, "people.employees", "edit")
    _date(payload.hire_date)
    if payload.probation_end_date:
        probation_end = _date(payload.probation_end_date)
        if probation_end < _date(payload.hire_date):
            raise AppError("validation_error", "试用期结束日期不能早于入职日期", 422)
    if payload.employment_type not in ("full_time", "part_time", "intern", "contractor"):
        raise AppError("validation_error", "用工类型无效", 422)
    department = await db.get(Department, payload.department_id)
    if department is None or department.company_id != payload.company_id:
        raise AppError("not_found", "部门不存在或不属于该公司", 404)
    if payload.email and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", payload.email):
        raise AppError("validation_error", "员工邮箱格式无效", 422)

    user = await db.get(User, payload.user_id) if payload.user_id else None
    if payload.user_id and user is None:
        raise AppError("not_found", "关联用户不存在", 404)
    if user and (await db.execute(select(Employee).where(Employee.user_id == user.id))).scalar_one_or_none():
        raise AppError("employee_exists", "该用户已关联员工档案", 409)
    if user and payload.email and (await db.execute(select(User).where(func.lower(User.email) == payload.email.lower(), User.id != user.id))).first():
        raise AppError("email_exists", "员工邮箱已被其他用户使用", 409)
    generated_password = None
    if payload.create_account:
        if user is not None:
            raise AppError("validation_error", "关联已有用户时不能再创建账号", 422)
        username = payload.username.strip()
        if not re.fullmatch(r"[A-Za-z0-9_.-]{2,64}", username):
            raise AppError("validation_error", "登录用户名需为 2–64 位字母、数字、点、下划线或短横线", 422)
        if (await db.execute(select(User).where(User.username == username))).scalar_one_or_none():
            raise AppError("user_exists", "登录用户名已存在", 409)
        if payload.email and (await db.execute(select(User).where(func.lower(User.email) == payload.email.lower()))).first():
            raise AppError("email_exists", "登录邮箱已被使用", 409)
        generated_password = payload.password or secrets.token_urlsafe(10)
        validate_new_password(generated_password)
        user = User(
            username=username, display_name=payload.name.strip(), email=payload.email or None,
            phone=payload.phone or None,
            password_hash=hash_password(generated_password), must_change_password=True,
            is_active=True, is_system_admin=False,
        )
        db.add(user)
        await db.flush()
        member_role = (await db.execute(select(Role).where(Role.code == "member"))).scalar_one_or_none()
        if member_role:
            db.add(UserRole(user_id=user.id, role_id=member_role.id, scope_type="global"))
    if user is not None:
        user.job_title = payload.job_title
        user.phone = payload.phone or None
        if payload.email:
            user.email = payload.email
        await db.execute(Membership.__table__.update().where(Membership.user_id == user.id).values(is_primary=False))
        membership = (await db.execute(select(Membership).where(
            Membership.user_id == user.id, Membership.company_id == payload.company_id,
            Membership.department_id == payload.department_id,
        ))).scalar_one_or_none()
        if membership is None:
            db.add(Membership(user_id=user.id, company_id=payload.company_id, department_id=payload.department_id, is_primary=True))
        else:
            membership.is_primary = True

    today = await business_today(db)
    employee_no = payload.employee_no.strip() or f"E{today:%Y%m}-{(await db.execute(select(func.count(Employee.id)))).scalar_one() + 1:04d}"
    if (await db.execute(select(Employee).where(Employee.employee_no == employee_no))).scalar_one_or_none():
        raise AppError("employee_no_exists", "员工编号已存在", 409)
    status = "probation" if payload.probation_end_date and _date(payload.probation_end_date) >= today else "active"
    row = Employee(
        employee_no=employee_no, user_id=user.id if user else None, company_id=payload.company_id,
        department_id=payload.department_id, name=payload.name.strip(), email=payload.email,
        phone=payload.phone, job_title=payload.job_title, employment_type=payload.employment_type,
        status=status, hire_date=payload.hire_date, probation_end_date=payload.probation_end_date,
        created_by=actor.user_id,
    )
    db.add(row)
    await db.flush()
    _event(db, actor, row, "onboard", payload.hire_date, "员工入职", payload={"account_created": payload.create_account})
    from app.modules.platform.audit import record_audit

    await record_audit(db, actor, "people.employee.onboard", "people_employee", row.id, row.name, after={"employee_no": row.employee_no, "department_id": row.department_id, "status": row.status, "user_id": row.user_id})
    await db.commit()
    result = await get_employee(db, actor, row.id)
    result["initial_password"] = generated_password if not payload.password else None
    return result


async def update_employee(db: AsyncSession, actor: Actor, employee_id: str, payload: EmployeeUpdate) -> dict:
    _require(actor, "people.employees", "edit")
    row = await _employee(db, employee_id)
    if row.status == "offboarded":
        raise AppError("employee_offboarded", "已离职员工档案只能查看，不能修改", 400)
    data = payload.model_dump(exclude_unset=True)
    if data.get("email"):
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", data["email"]):
            raise AppError("validation_error", "员工邮箱格式无效", 422)
        if row.user_id and (await db.execute(select(User).where(func.lower(User.email) == data["email"].lower(), User.id != row.user_id))).first():
            raise AppError("email_exists", "员工邮箱已被其他用户使用", 409)
    if data.get("employment_type") and data["employment_type"] not in ("full_time", "part_time", "intern", "contractor"):
        raise AppError("validation_error", "用工类型无效", 422)
    if data.get("probation_end_date"):
        _date(data["probation_end_date"])
    before = {key: getattr(row, key) for key in data}
    for key, value in data.items():
        setattr(row, key, value.strip() if isinstance(value, str) else value)
    user = await db.get(User, row.user_id) if row.user_id else None
    if user:
        if "name" in data:
            user.display_name = row.name
        if "email" in data:
            user.email = row.email or None
        if "job_title" in data:
            user.job_title = row.job_title
        if "phone" in data:
            user.phone = row.phone or None
    from app.modules.platform.audit import record_audit

    await record_audit(db, actor, "people.employee.update", "people_employee", row.id, row.name, before=before, after=data)
    await db.commit()
    return await get_employee(db, actor, row.id)


async def transfer_employee(db: AsyncSession, actor: Actor, employee_id: str, payload: EmployeeTransfer) -> dict:
    _require(actor, "people.employees", "edit")
    row = await _employee(db, employee_id)
    if row.status == "offboarded":
        raise AppError("employee_offboarded", "已离职员工不能调岗", 400)
    department = await db.get(Department, payload.department_id)
    if department is None or department.company_id != row.company_id:
        raise AppError("not_found", "目标部门不存在或跨公司调岗", 404)
    _date(payload.effective_date)
    before = {"department_id": row.department_id, "job_title": row.job_title}
    row.department_id = department.id
    row.job_title = payload.job_title.strip() or row.job_title
    if row.user_id:
        membership = (await db.execute(select(Membership).where(Membership.user_id == row.user_id, Membership.is_primary.is_(True)))).scalar_one_or_none()
        if membership:
            membership.department_id = department.id
            membership.company_id = row.company_id
        user = await db.get(User, row.user_id)
        if user:
            user.job_title = row.job_title
    _event(db, actor, row, "transfer", payload.effective_date, payload.reason, before=before)
    from app.modules.platform.audit import record_audit

    await record_audit(db, actor, "people.employee.transfer", "people_employee", row.id, row.name, before=before, after={"department_id": row.department_id, "job_title": row.job_title, "reason": payload.reason})
    await db.commit()
    return await get_employee(db, actor, row.id)


async def pass_probation(db: AsyncSession, actor: Actor, employee_id: str, payload: EmployeeProbationPass) -> dict:
    _require(actor, "people.employees", "edit")
    row = await _employee(db, employee_id)
    if row.status != "probation":
        raise AppError("not_on_probation", "该员工当前不在试用期", 400)
    _date(payload.effective_date)
    row.status = "active"
    _event(db, actor, row, "probation_pass", payload.effective_date, payload.reason or "试用期转正")
    from app.modules.platform.audit import record_audit

    await record_audit(db, actor, "people.employee.probation_pass", "people_employee", row.id, row.name, before={"status": "probation"}, after={"status": "active"})
    await db.commit()
    return await get_employee(db, actor, row.id)


async def offboard_employee(db: AsyncSession, actor: Actor, employee_id: str, payload: EmployeeOffboard) -> dict:
    _require(actor, "people.offboard", "edit")
    row = await _employee(db, employee_id)
    if row.status == "offboarded":
        raise AppError("employee_offboarded", "该员工已经离职", 400)
    if row.user_id == actor.user_id:
        raise AppError("cannot_offboard_self", "不能通过离职操作停用当前账号", 409)
    _date(payload.effective_date)
    user = await db.get(User, row.user_id) if row.user_id else None
    if user and user.is_system_admin:
        admins = int((await db.execute(select(func.count(User.id)).where(User.is_system_admin.is_(True), User.is_active.is_(True)))).scalar_one() or 0)
        if admins <= 1:
            raise AppError("last_admin", "不能停用企业最后一位系统管理员", 409)
    before_status = row.status
    row.status = "offboarded"
    row.termination_date = payload.effective_date
    row.termination_reason = payload.reason
    revoked_tokens = 0
    if user:
        user.is_active = False
        tokens = (await db.execute(select(PersonalToken).where(PersonalToken.user_id == user.id, PersonalToken.revoked_at.is_(None)))).scalars().all()
        for token in tokens:
            token.revoked_at = utcnow()
            revoked_tokens += 1
    contracts = (await db.execute(select(EmployeeContract).where(EmployeeContract.employee_id == row.id, EmployeeContract.status == "active"))).scalars().all()
    for contract in contracts:
        contract.status = "terminated"
    _event(db, actor, row, "offboard", payload.effective_date, payload.reason, payload={"revoked_tokens": revoked_tokens})
    from app.modules.platform.audit import record_audit

    await record_audit(db, actor, "people.employee.offboard", "people_employee", row.id, row.name, before={"status": before_status}, after={"status": "offboarded", "account_active": False, "revoked_tokens": revoked_tokens, "reason": payload.reason})
    await db.commit()
    return await get_employee(db, actor, row.id)


async def rehire_employee(db: AsyncSession, actor: Actor, employee_id: str, payload: EmployeeOffboard) -> dict:
    _require(actor, "people.offboard", "owner")
    row = await _employee(db, employee_id)
    if row.status != "offboarded":
        raise AppError("not_offboarded", "只有已离职员工可以办理重新入职", 400)
    _date(payload.effective_date)
    row.status = "active"
    row.termination_date = row.termination_reason = ""
    user = await db.get(User, row.user_id) if row.user_id else None
    if user:
        user.is_active = True
    _event(db, actor, row, "rehire", payload.effective_date, payload.reason)
    from app.modules.platform.audit import record_audit

    await record_audit(db, actor, "people.employee.rehire", "people_employee", row.id, row.name, before={"status": "offboarded"}, after={"status": "active"})
    await db.commit()
    return await get_employee(db, actor, row.id)


async def create_contract(db: AsyncSession, actor: Actor, employee_id: str, payload: EmployeeContractCreate) -> dict:
    _require(actor, "people.contracts", "edit")
    employee = await _employee(db, employee_id)
    if employee.status == "offboarded":
        raise AppError("employee_offboarded", "已离职员工不能新签合同", 400)
    if _date(payload.start_date) > _date(payload.end_date):
        raise AppError("validation_error", "合同开始日期不能晚于结束日期", 422)
    if payload.signed_date:
        _date(payload.signed_date)
    if payload.contract_type not in ("labor", "service", "internship"):
        raise AppError("validation_error", "合同类型无效", 422)
    if (await db.execute(select(EmployeeContract).where(EmployeeContract.contract_no == payload.contract_no))).scalar_one_or_none():
        raise AppError("contract_exists", "合同编号已存在", 409)
    row = EmployeeContract(employee_id=employee.id, created_by=actor.user_id, **payload.model_dump())
    db.add(row)
    await db.flush()
    _event(db, actor, employee, "contract_signed", payload.signed_date or payload.start_date, f"签订合同 {row.contract_no}")
    from app.modules.platform.audit import record_audit

    await record_audit(db, actor, "people.contract.create", "people_contract", row.id, row.contract_no, after={"employee_id": employee.id, "start_date": row.start_date, "end_date": row.end_date})
    await db.commit()
    return _contract_out(row)


async def list_contracts(db: AsyncSession, actor: Actor, *, expiring_days: int = 0) -> dict:
    _require(actor, "people.contracts")
    stmt = select(EmployeeContract)
    today = await business_today(db)
    if expiring_days:
        stmt = stmt.where(EmployeeContract.status == "active", EmployeeContract.end_date >= today.isoformat(), EmployeeContract.end_date <= (today + timedelta(days=expiring_days)).isoformat())
    rows = (await db.execute(stmt.order_by(EmployeeContract.end_date).limit(500))).scalars().all()
    return {"items": [_contract_out(row, today) for row in rows]}


async def terminate_contract(db: AsyncSession, actor: Actor, contract_id: str, payload: ContractTerminate) -> dict:
    _require(actor, "people.contracts", "owner")
    row = await db.get(EmployeeContract, contract_id)
    if row is None:
        raise AppError("not_found", "合同不存在", 404)
    if row.status != "active":
        raise AppError("contract_not_active", "只有有效合同可以终止", 400)
    _date(payload.effective_date)
    row.status = "terminated"
    employee = await _employee(db, row.employee_id)
    _event(db, actor, employee, "contract_terminated", payload.effective_date, payload.reason, payload={"contract_no": row.contract_no})
    from app.modules.platform.audit import record_audit

    await record_audit(db, actor, "people.contract.terminate", "people_contract", row.id, row.contract_no, before={"status": "active"}, after={"status": "terminated", "reason": payload.reason})
    await db.commit()
    return _contract_out(row)


async def people_stats(db: AsyncSession, actor: Actor) -> dict:
    _require(actor, "people.employees")
    today = await business_today(db)
    total = int((await db.execute(select(func.count(Employee.id)).where(Employee.status != "offboarded"))).scalar_one() or 0)
    probation = int((await db.execute(select(func.count(Employee.id)).where(Employee.status == "probation"))).scalar_one() or 0)
    offboarded = int((await db.execute(select(func.count(Employee.id)).where(Employee.status == "offboarded", Employee.termination_date.like(f"{today:%Y-%m}%")))).scalar_one() or 0)
    expiring = int((await db.execute(select(func.count(EmployeeContract.id)).where(EmployeeContract.status == "active", EmployeeContract.end_date >= today.isoformat(), EmployeeContract.end_date <= (today + timedelta(days=30)).isoformat()))).scalar_one() or 0)
    return {"active_employees": total, "probation": probation, "offboarded_this_month": offboarded, "contracts_expiring_30d": expiring}
