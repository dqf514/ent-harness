from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Header
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.actor import Actor, LEVEL_RANK
from app.core.db import get_db
from app.core.errors import AppError
from app.core.security import create_access_token, hash_password
from app.core.utils import utcnow
from app.modules.iam.captcha import issue_captcha, verify_captcha
from app.modules.iam.deps import get_actor, require
from app.modules.iam.email_verification import confirm_password_reset, request_password_reset
from app.modules.iam.models import (
    Role,
    User,
    UserRole,
)
from app.modules.iam.service import authenticate, build_actor, change_password as change_user_password, reset_user_password

router = APIRouter(tags=["iam"])


class LoginRequest(BaseModel):
    username: str
    password: str
    login_mode: str = "username"  # username：需要图形验证码；email：邮箱登录无需验证码
    captcha_id: str | None = None
    captcha_answer: str | None = None
    remember_me: bool = False


class PasswordChangeRequest(BaseModel):
    current_password: str
    new_password: str = Field(min_length=8, max_length=128)


class PasswordResetByAdminRequest(BaseModel):
    new_password: str | None = Field(default=None, min_length=8, max_length=128)


class PasswordResetRequest(BaseModel):
    email: str = Field(min_length=3, max_length=255)


class PasswordResetConfirm(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    code: str = Field(min_length=6, max_length=6)
    new_password: str = Field(min_length=8, max_length=128)


class CreateUserRequest(BaseModel):
    username: str = Field(min_length=2, max_length=64)
    display_name: str = ""
    email: str | None = None
    password: str = Field(min_length=8, max_length=128)
    is_system_admin: bool = False


class UpdateUserRequest(BaseModel):
    display_name: str | None = None
    email: str | None = None
    job_title: str | None = None
    is_active: bool | None = None


class AssignRoleRequest(BaseModel):
    role_code: str
    scope_type: str = "global"
    scope_id: str | None = None


class RolePayload(BaseModel):
    code: str | None = None
    name: str
    description: str = ""
    levels: dict[str, str] = Field(default_factory=dict)


class UserTagPayload(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    description: str = Field(default="", max_length=512)
    is_active: bool = True
    member_ids: list[str] = Field(default_factory=list, max_length=500)


def _role_out(role: Role) -> dict:
    return {
        "id": role.id,
        "code": role.code,
        "name": role.name,
        "description": role.description,
        "levels": role.levels,
        "is_system": role.is_system,
    }


async def _assignments_for(db: AsyncSession, user_ids: list[str]) -> list[dict]:
    if not user_ids:
        return []
    rows = (
        await db.execute(
            select(UserRole, Role)
            .join(Role, Role.id == UserRole.role_id)
            .where(UserRole.user_id.in_(user_ids))
            .order_by(Role.code)
        )
    ).all()
    return [
        {
            "id": ur.id,
            "user_id": ur.user_id,
            "role_code": role.code,
            "role_name": role.name,
            "scope_type": ur.scope_type,
            "scope_id": ur.scope_id,
        }
        for ur, role in rows
    ]


@router.get("/auth/captcha")
async def get_captcha(db: Annotated[AsyncSession, Depends(get_db)]) -> dict:
    return await issue_captcha(db)


@router.post("/auth/login")
async def login(payload: LoginRequest, db: Annotated[AsyncSession, Depends(get_db)]) -> dict:
    if payload.login_mode not in ("username", "email"):
        raise AppError("validation_error", "不支持的登录方式", 422)
    if payload.login_mode == "username":
        await verify_captcha(db, payload.captcha_id or "", payload.captcha_answer or "")
    user = await authenticate(db, payload.username.strip(), payload.password, payload.login_mode)
    if user is None:
        raise AppError("invalid_credentials", "用户名或密码错误", 401)
    actor = await build_actor(db, user.id)
    if actor is None:
        raise AppError("invalid_credentials", "用户不存在或已停用", 401)
    return {
        "access_token": create_access_token(user.id, ttl_minutes=60 * 24 * 30 if payload.remember_me else None, session_version=user.session_version),
        "token_type": "bearer",
        "remember_me": payload.remember_me,
        "actor": actor.to_dict(),
    }


@router.post("/auth/change-password")
async def change_password(
    payload: PasswordChangeRequest,
    actor: Annotated[Actor, Depends(get_actor)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict:
    await change_user_password(db, actor.user_id, payload.current_password, payload.new_password)
    return {"ok": True, "message": "密码已更新"}


@router.post("/auth/password-reset/request")
async def password_reset_request(
    payload: PasswordResetRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict:
    return await request_password_reset(db, payload.email)


@router.post("/auth/password-reset/confirm")
async def password_reset_confirm(
    payload: PasswordResetConfirm,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict:
    return await confirm_password_reset(db, payload.email, payload.code, payload.new_password)


@router.get("/auth/me")
async def me(actor: Annotated[Actor, Depends(get_actor)]) -> dict:
    return {"actor": actor.to_dict()}


@router.post("/auth/sso/verify")
async def verify_meeting_sso(
    payload: dict,
    db: Annotated[AsyncSession, Depends(get_db)],
    x_api_key: str = Header(default="", alias="X-API-Key"),
) -> JSONResponse:
    from app.modules.meeting.service import verify_meeting_sso_ticket

    _status, body, http_status = await verify_meeting_sso_ticket(db, str(payload.get("ticket") or ""), x_api_key)
    return JSONResponse(body, status_code=http_status)


@router.get("/iam/roles")
async def list_roles(
    actor: Annotated[Actor, Depends(require("iam.roles", "read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict:
    roles = (await db.execute(select(Role).order_by(Role.code))).scalars().all()
    return {"items": [_role_out(r) for r in roles]}


@router.post("/iam/roles")
async def create_role(
    payload: RolePayload,
    actor: Annotated[Actor, Depends(require("iam.roles", "edit"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict:
    if not payload.code:
        raise AppError("validation_error", "角色 code 必填", 422)
    exists = (await db.execute(select(Role).where(Role.code == payload.code))).scalar_one_or_none()
    if exists is not None:
        raise AppError("role_exists", "角色 code 已存在", 409)
    _validate_levels(payload.levels)
    role = Role(
        code=payload.code,
        name=payload.name,
        description=payload.description,
        levels=payload.levels,
        is_system=False,
    )
    db.add(role)
    await db.commit()
    await db.refresh(role)
    return _role_out(role)


@router.put("/iam/roles/{role_id}")
async def update_role(
    role_id: str,
    payload: RolePayload,
    actor: Annotated[Actor, Depends(require("iam.roles", "edit"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict:
    role = await db.get(Role, role_id)
    if role is None:
        raise AppError("not_found", "角色不存在", 404)
    _validate_levels(payload.levels)
    role.name = payload.name
    role.description = payload.description
    role.levels = payload.levels
    await db.commit()
    await db.refresh(role)
    return _role_out(role)


@router.delete("/iam/roles/{role_id}")
async def delete_role(
    role_id: str,
    actor: Annotated[Actor, Depends(require("iam.roles", "edit"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict:
    role = await db.get(Role, role_id)
    if role is None:
        raise AppError("not_found", "角色不存在", 404)
    if role.is_system:
        raise AppError("role_system", "系统内置角色不可删除", 400)
    assignments = (
        await db.execute(select(UserRole).where(UserRole.role_id == role_id))
    ).scalars().all()
    if assignments:
        raise AppError("role_in_use", "角色仍有用户绑定，请先解绑", 400)
    from app.modules.workflow.assignees import reference_count

    references = await reference_count(db, "role", role.id)
    if references:
        raise AppError("role_in_use", f"仍有 {references} 个流程模板引用该角色，请先移除流程中的角色来源", 409)
    await db.delete(role)
    await db.commit()
    return {"deleted": True}


def _validate_levels(levels: dict[str, str]) -> None:
    for key, value in levels.items():
        if value not in LEVEL_RANK:
            raise AppError("validation_error", f"无效的权限级别：{key}={value}", 422)


@router.get("/iam/user-tags")
async def list_user_tags(
    actor: Annotated[Actor, Depends(require("iam.users", "read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict:
    from app.modules.iam.tag_service import list_tags

    return await list_tags(db, actor)


@router.post("/iam/user-tags")
async def create_user_tag(
    payload: UserTagPayload,
    actor: Annotated[Actor, Depends(require("iam.users", "edit"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict:
    from app.modules.iam.tag_service import create_tag

    return await create_tag(db, actor, payload.model_dump())


@router.put("/iam/user-tags/{tag_id}")
async def update_user_tag(
    tag_id: str,
    payload: UserTagPayload,
    actor: Annotated[Actor, Depends(require("iam.users", "edit"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict:
    from app.modules.iam.tag_service import update_tag

    return await update_tag(db, actor, tag_id, payload.model_dump())


@router.delete("/iam/user-tags/{tag_id}")
async def delete_user_tag(
    tag_id: str,
    actor: Annotated[Actor, Depends(require("iam.users", "edit"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict:
    from app.modules.iam.tag_service import delete_tag

    return await delete_tag(db, actor, tag_id)


@router.get("/iam/users")
async def list_users(
    actor: Annotated[Actor, Depends(require("iam.users", "read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict:
    users = (await db.execute(select(User).order_by(User.username))).scalars().all()
    assignments = await _assignments_for(db, [u.id for u in users])
    by_user: dict[str, list[dict]] = {}
    for a in assignments:
        by_user.setdefault(a.pop("user_id"), []).append(a)
    return {
        "items": [
            {
                "id": u.id,
                "username": u.username,
                "display_name": u.display_name,
                "email": u.email,
                "job_title": u.job_title,
                "is_active": u.is_active,
                "is_system_admin": u.is_system_admin,
                "must_change_password": u.must_change_password,
                "created_at": u.created_at.isoformat() if u.created_at else None,
                "roles": by_user.get(u.id, []),
            }
            for u in users
        ]
    }


@router.post("/iam/users")
async def create_user(
    payload: CreateUserRequest,
    actor: Annotated[Actor, Depends(require("iam.users", "edit"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict:
    exists = (
        await db.execute(select(User).where(User.username == payload.username))
    ).scalar_one_or_none()
    if exists is not None:
        raise AppError("user_exists", "用户名已存在", 409)
    if payload.email:
        email_exists = (
            await db.execute(select(User).where(func.lower(User.email) == payload.email.lower()))
        ).first()
        if email_exists:
            raise AppError("email_exists", "邮箱已被其他用户使用", 409)
    user = User(
        username=payload.username,
        display_name=payload.display_name or payload.username,
        email=payload.email,
        password_hash=hash_password(payload.password),
        must_change_password=True,
        is_system_admin=payload.is_system_admin,
    )
    db.add(user)
    await db.flush()
    # 新用户默认授予 member 角色（日常申请与基础查询）
    default_role = (await db.execute(select(Role).where(Role.code == "member"))).scalar_one_or_none()
    if default_role is not None:
        db.add(UserRole(user_id=user.id, role_id=default_role.id, scope_type="global"))
    await db.commit()
    await db.refresh(user)
    return {"id": user.id, "username": user.username}


@router.patch("/iam/users/{user_id}")
async def update_user(
    user_id: str,
    payload: UpdateUserRequest,
    actor: Annotated[Actor, Depends(require("iam.users", "edit"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict:
    user = await db.get(User, user_id)
    if user is None:
        raise AppError("not_found", "用户不存在", 404)
    if payload.display_name is not None:
        user.display_name = payload.display_name
    if payload.email is not None:
        if payload.email:
            email_exists = (
                await db.execute(select(User).where(func.lower(User.email) == payload.email.lower(), User.id != user.id))
            ).first()
            if email_exists:
                raise AppError("email_exists", "邮箱已被其他用户使用", 409)
        user.email = payload.email
    if payload.job_title is not None:
        user.job_title = payload.job_title
    if payload.is_active is not None:
        if user.id == actor.user_id and not payload.is_active:
            raise AppError("cannot_disable_self", "不能停用自己", 400)
        user.is_active = payload.is_active
    await db.commit()
    return {"updated": True}


@router.post("/iam/users/{user_id}/password-reset")
async def reset_password_by_admin(
    user_id: str,
    payload: PasswordResetByAdminRequest,
    actor: Annotated[Actor, Depends(get_actor)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict:
    return await reset_user_password(db, actor, user_id, payload.new_password)


@router.post("/iam/users/{user_id}/roles")
async def assign_role(
    user_id: str,
    payload: AssignRoleRequest,
    actor: Annotated[Actor, Depends(require("iam.roles", "edit"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict:
    user = await db.get(User, user_id)
    if user is None:
        raise AppError("not_found", "用户不存在", 404)
    role = (
        await db.execute(select(Role).where(Role.code == payload.role_code))
    ).scalar_one_or_none()
    if role is None:
        raise AppError("not_found", "角色不存在", 404)
    if payload.scope_type not in ("global", "company", "department"):
        raise AppError("validation_error", "无效的数据范围", 422)
    existing = (
        await db.execute(
            select(UserRole).where(
                UserRole.user_id == user_id,
                UserRole.role_id == role.id,
                UserRole.scope_type == payload.scope_type,
                UserRole.scope_id == payload.scope_id,
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        return {"id": existing.id, "exists": True}
    assignment = UserRole(
        user_id=user_id,
        role_id=role.id,
        scope_type=payload.scope_type,
        scope_id=payload.scope_id,
    )
    db.add(assignment)
    await db.commit()
    await db.refresh(assignment)
    return {"id": assignment.id}


@router.delete("/iam/users/{user_id}/roles/{assignment_id}")
async def remove_role(
    user_id: str,
    assignment_id: str,
    actor: Annotated[Actor, Depends(require("iam.roles", "edit"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict:
    assignment = await db.get(UserRole, assignment_id)
    if assignment is None or assignment.user_id != user_id:
        raise AppError("not_found", "角色绑定不存在", 404)
    await db.delete(assignment)
    await db.commit()
    return {"deleted": True}


class TokenCreateRequest(BaseModel):
    name: str = "未命名令牌"
    expires_days: int | None = 90


@router.get("/iam/tokens")
async def list_personal_tokens(
    actor: Annotated[Actor, Depends(get_actor)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict:
    from app.modules.iam.models import PersonalToken

    rows = (
        await db.execute(
            select(PersonalToken).where(PersonalToken.user_id == actor.user_id).order_by(PersonalToken.created_at.desc())
        )
    ).scalars().all()
    return {
        "items": [
            {
                "id": t.id,
                "name": t.name,
                "prefix": t.prefix,
                "expires_at": t.expires_at.isoformat() if t.expires_at else None,
                "last_used_at": t.last_used_at.isoformat() if t.last_used_at else None,
                "revoked": t.revoked_at is not None,
                "created_at": t.created_at.isoformat() if t.created_at else None,
            }
            for t in rows
        ]
    }


@router.post("/iam/tokens")
async def create_personal_token(
    payload: TokenCreateRequest,
    actor: Annotated[Actor, Depends(get_actor)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict:
    from app.modules.iam.service import create_personal_token as _create

    row, raw = await _create(db, actor.user_id, payload.name, payload.expires_days)
    return {"id": row.id, "name": row.name, "prefix": row.prefix, "token": raw}


@router.delete("/iam/tokens/{token_id}")
async def revoke_personal_token(
    token_id: str,
    actor: Annotated[Actor, Depends(get_actor)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict:
    from app.modules.iam.models import PersonalToken

    row = await db.get(PersonalToken, token_id)
    if row is None or row.user_id != actor.user_id:
        raise AppError("not_found", "令牌不存在", 404)
    row.revoked_at = utcnow()
    await db.commit()
    return {"revoked": True}


@router.get("/iam/whoami")
async def whoami(actor: Annotated[Actor, Depends(get_actor)]) -> dict:
    return {"actor": actor.to_dict()}
