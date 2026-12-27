"""需要复用现有路由校验的治理类变更；不向 AI 暴露凭证字段。"""
from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.actor import Actor
from app.modules.ai.router import (
    ModelPayload,
    QuotaPayload,
    create_model,
    create_quota,
    delete_model,
    delete_quota,
    update_model,
    update_quota,
)
from app.modules.iam.router import (
    AssignRoleRequest,
    RolePayload,
    UpdateUserRequest,
    assign_role,
    create_role,
    delete_role,
    remove_role,
    update_role,
    update_user,
)


async def user_update(db: AsyncSession, actor: Actor, user_id: str, **kwargs):
    return await update_user(user_id, UpdateUserRequest.model_validate(kwargs), actor, db)


async def role_create(db: AsyncSession, actor: Actor, **kwargs):
    return await create_role(RolePayload.model_validate(kwargs), actor, db)


async def role_update(db: AsyncSession, actor: Actor, role_id: str, **kwargs):
    return await update_role(role_id, RolePayload.model_validate(kwargs), actor, db)


async def role_delete(db: AsyncSession, actor: Actor, role_id: str):
    return await delete_role(role_id, actor, db)


async def role_assign(db: AsyncSession, actor: Actor, user_id: str, **kwargs):
    return await assign_role(user_id, AssignRoleRequest.model_validate(kwargs), actor, db)


async def role_unassign(db: AsyncSession, actor: Actor, user_id: str, assignment_id: str):
    return await remove_role(user_id, assignment_id, actor, db)


async def ai_model_create(db: AsyncSession, actor: Actor, **kwargs):
    return await create_model(ModelPayload.model_validate(kwargs), actor, db)


async def ai_model_update(db: AsyncSession, actor: Actor, model_pk: str, **kwargs):
    return await update_model(model_pk, ModelPayload.model_validate(kwargs), actor, db)


async def ai_model_delete(db: AsyncSession, actor: Actor, model_pk: str):
    return await delete_model(model_pk, actor, db)


async def ai_quota_create(db: AsyncSession, actor: Actor, **kwargs):
    return await create_quota(QuotaPayload.model_validate(kwargs), actor, db)


async def ai_quota_update(db: AsyncSession, actor: Actor, quota_id: str, **kwargs):
    return await update_quota(quota_id, QuotaPayload.model_validate(kwargs), actor, db)


async def ai_quota_delete(db: AsyncSession, actor: Actor, quota_id: str):
    return await delete_quota(quota_id, actor, db)
