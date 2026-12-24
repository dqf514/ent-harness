"""组织与公司/部门/任职的可编辑服务。

组织模型保持“公司 → 部门树 → 用户任职”，删除采用保护式校验而不是级联清库。
"""
from __future__ import annotations

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.actor import Actor
from app.core.errors import AppError, Forbidden
from app.modules.iam.models import Company, Department, Membership, User


def _can(actor: Actor, level: str = "read") -> None:
    if not actor.can("iam.org", level):
        raise Forbidden("iam.org")


def company_out(company: Company) -> dict:
    return {
        "id": company.id,
        "code": company.code,
        "name": company.name,
        "is_active": company.is_active,
        "created_at": company.created_at.isoformat() if company.created_at else None,
    }


def dept_out(dept: Department) -> dict:
    return {
        "id": dept.id,
        "company_id": dept.company_id,
        "parent_id": dept.parent_id,
        "name": dept.name,
        "sort_order": dept.sort_order,
        "is_active": dept.is_active,
    }


async def list_org(db: AsyncSession, actor: Actor) -> dict:
    _can(actor)
    companies = (await db.execute(select(Company).order_by(Company.name))).scalars().all()
    departments = (
        await db.execute(select(Department).order_by(Department.company_id, Department.sort_order, Department.id))
    ).scalars().all()
    memberships = (await db.execute(select(Membership))).scalars().all()
    users = (await db.execute(select(User))).scalars().all()
    user_map = {u.id: u for u in users}
    member_out = [
        {
            "id": m.id,
            "user_id": m.user_id,
            "user_name": user_map[m.user_id].display_name if m.user_id in user_map else "",
            "username": user_map[m.user_id].username if m.user_id in user_map else "",
            "company_id": m.company_id,
            "department_id": m.department_id,
            "is_primary": m.is_primary,
        }
        for m in memberships
    ]
    return {
        "companies": [
            {
                **company_out(c),
                "departments": [dept_out(d) for d in departments if d.company_id == c.id],
            }
            for c in companies
        ],
        "memberships": member_out,
    }


async def create_company(db: AsyncSession, actor: Actor, name: str, code: str) -> dict:
    _can(actor, "edit")
    name = name.strip()
    if not name:
        raise AppError("validation_error", "公司名称不能为空", 422)
    company = Company(code=code.strip() or None, name=name)
    db.add(company)
    await db.commit()
    await db.refresh(company)
    return company_out(company)


async def update_company(db: AsyncSession, actor: Actor, company_id: str, name: str, code: str, is_active: bool) -> dict:
    _can(actor, "edit")
    company = await db.get(Company, company_id)
    if company is None:
        raise AppError("not_found", "公司不存在", 404)
    if not name.strip():
        raise AppError("validation_error", "公司名称不能为空", 422)
    company.name = name.strip()
    company.code = code.strip() or None
    company.is_active = is_active
    await db.commit()
    await db.refresh(company)
    return company_out(company)


async def delete_company(db: AsyncSession, actor: Actor, company_id: str) -> dict:
    _can(actor, "edit")
    company = await db.get(Company, company_id)
    if company is None:
        raise AppError("not_found", "公司不存在", 404)
    departments = (await db.execute(select(Department).where(Department.company_id == company_id))).scalars().all()
    if departments:
        raise AppError("org_has_children", "请先处理公司下的部门与人员，再删除公司", 409)
    members = (await db.execute(select(Membership).where(Membership.company_id == company_id))).scalars().all()
    if members:
        raise AppError("org_has_members", "公司下仍有任职记录，请先移除", 409)
    await db.delete(company)
    await db.commit()
    return {"deleted": True}


async def _assert_valid_parent(db: AsyncSession, dept: Department, parent_id: str | None) -> None:
    if not parent_id:
        return
    if parent_id == dept.id:
        raise AppError("org_cycle", "部门不能把自己设为父部门", 422)
    visited: set[str] = set()
    current = parent_id
    while current:
        if current == dept.id or current in visited:
            raise AppError("org_cycle", "不能形成部门循环层级", 422)
        visited.add(current)
        parent = await db.get(Department, current)
        if parent is None:
            raise AppError("not_found", "父部门不存在", 404)
        if parent.company_id != dept.company_id:
            raise AppError("org_cross_company", "父部门必须属于同一家公司", 422)
        current = parent.parent_id


async def create_department(
    db: AsyncSession, actor: Actor, company_id: str, name: str, parent_id: str | None, sort_order: int
) -> dict:
    _can(actor, "edit")
    company = await db.get(Company, company_id)
    if company is None:
        raise AppError("not_found", "公司不存在", 404)
    if not name.strip():
        raise AppError("validation_error", "部门名称不能为空", 422)
    dept = Department(company_id=company_id, parent_id=parent_id, name=name.strip(), sort_order=sort_order)
    await _assert_valid_parent(db, dept, parent_id)
    db.add(dept)
    await db.commit()
    await db.refresh(dept)
    return dept_out(dept)


async def update_department(
    db: AsyncSession,
    actor: Actor,
    dept_id: str,
    name: str,
    parent_id: str | None,
    sort_order: int,
    is_active: bool,
) -> dict:
    _can(actor, "edit")
    dept = await db.get(Department, dept_id)
    if dept is None:
        raise AppError("not_found", "部门不存在", 404)
    if not name.strip():
        raise AppError("validation_error", "部门名称不能为空", 422)
    dept.name = name.strip()
    dept.parent_id = parent_id
    dept.sort_order = sort_order
    dept.is_active = is_active
    await _assert_valid_parent(db, dept, parent_id)
    await db.commit()
    await db.refresh(dept)
    return dept_out(dept)


async def delete_department(db: AsyncSession, actor: Actor, dept_id: str) -> dict:
    _can(actor, "edit")
    dept = await db.get(Department, dept_id)
    if dept is None:
        raise AppError("not_found", "部门不存在", 404)
    child = (await db.execute(select(Department).where(Department.parent_id == dept_id))).first()
    if child:
        raise AppError("org_has_children", "请先移动或删除子部门", 409)
    members = (await db.execute(select(Membership).where(Membership.department_id == dept_id))).scalars().all()
    if members:
        raise AppError("org_has_members", "部门下仍有人员，请先移除", 409)
    await db.delete(dept)
    await db.commit()
    return {"deleted": True}


async def assign_member(
    db: AsyncSession, actor: Actor, company_id: str, department_id: str, user_id: str, is_primary: bool
) -> dict:
    _can(actor, "edit")
    dept = await db.get(Department, department_id)
    if dept is None or dept.company_id != company_id:
        raise AppError("not_found", "部门不存在或不属于该公司", 404)
    user = await db.get(User, user_id)
    if user is None:
        raise AppError("not_found", "用户不存在", 404)
    exists = (
        await db.execute(
            select(Membership).where(
                Membership.user_id == user_id,
                Membership.company_id == company_id,
                Membership.department_id == department_id,
            )
        )
    ).scalar_one_or_none()
    if exists is not None:
        raise AppError("membership_exists", "该用户已在此部门任职", 409)
    if is_primary:
        await db.execute(
            Membership.__table__.update().where(Membership.user_id == user_id).values(is_primary=False)
        )
    member = Membership(
        user_id=user_id, company_id=company_id, department_id=department_id, is_primary=is_primary
    )
    db.add(member)
    await db.commit()
    await db.refresh(member)
    return {"id": member.id, "user_id": user_id, "department_id": department_id, "is_primary": member.is_primary}


async def remove_membership(db: AsyncSession, actor: Actor, membership_id: str) -> dict:
    _can(actor, "edit")
    member = await db.get(Membership, membership_id)
    if member is None:
        raise AppError("not_found", "任职记录不存在", 404)
    await db.delete(member)
    await db.commit()
    return {"deleted": True}


async def set_primary_membership(db: AsyncSession, actor: Actor, membership_id: str) -> dict:
    _can(actor, "edit")
    member = await db.get(Membership, membership_id)
    if member is None:
        raise AppError("not_found", "任职记录不存在", 404)
    await db.execute(Membership.__table__.update().where(Membership.user_id == member.user_id).values(is_primary=False))
    member.is_primary = True
    await db.commit()
    return {"id": member.id, "is_primary": True}
