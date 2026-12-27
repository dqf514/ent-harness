"""企业人员标签及成员关系管理。"""
from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.actor import Actor
from app.core.errors import AppError, Forbidden
from app.core.utils import utcnow
from app.modules.iam.models import User, UserTag, UserTagMember


def _can(actor: Actor, level: str = "read") -> None:
    if not actor.can("iam.users", level):
        raise Forbidden("iam.users")


async def _tag_out(db: AsyncSession, tag: UserTag) -> dict:
    rows = (await db.execute(
        select(UserTagMember, User)
        .join(User, User.id == UserTagMember.user_id)
        .where(UserTagMember.tag_id == tag.id)
        .order_by(User.display_name, User.id)
    )).all()
    return {
        "id": tag.id,
        "name": tag.name,
        "description": tag.description,
        "is_active": tag.is_active,
        "member_count": sum(1 for _member, user in rows if user.is_active),
        "members": [{
            "user_id": user.id,
            "display_name": user.display_name or user.username,
            "is_active": user.is_active,
        } for member, user in rows],
        "created_at": tag.created_at.isoformat() if tag.created_at else None,
        "updated_at": tag.updated_at.isoformat() if tag.updated_at else None,
    }


async def list_tags(db: AsyncSession, actor: Actor) -> dict:
    _can(actor)
    tags = (await db.execute(select(UserTag).order_by(UserTag.is_active.desc(), UserTag.name))).scalars().all()
    return {"items": [await _tag_out(db, tag) for tag in tags]}


async def _validate(db: AsyncSession, name: str, member_ids: list[str], tag_id: str = "") -> tuple[str, list[str]]:
    name = name.strip()
    if not name:
        raise AppError("validation_error", "标签名称不能为空", 422)
    existing = (await db.execute(select(UserTag).where(func.lower(UserTag.name) == name.lower()))).scalar_one_or_none()
    if existing is not None and existing.id != tag_id:
        raise AppError("tag_exists", "同名人员标签已存在", 409)
    members = list(dict.fromkeys(str(item) for item in member_ids if item))
    if len(members) > 500:
        raise AppError("validation_error", "单个标签最多关联 500 人", 422)
    if members:
        found = set((await db.execute(select(User.id).where(User.id.in_(members)))).scalars().all())
        if found != set(members):
            raise AppError("not_found", "部分标签成员不存在", 404)
    return name, members


async def _replace_members(db: AsyncSession, tag: UserTag, current: list[UserTagMember], member_ids: list[str]) -> None:
    existing = {item.user_id: item for item in current}
    for user_id, member in existing.items():
        if user_id not in member_ids:
            await db.delete(member)
    for user_id in member_ids:
        if user_id not in existing:
            db.add(UserTagMember(tag_id=tag.id, user_id=user_id))


async def create_tag(db: AsyncSession, actor: Actor, payload: dict) -> dict:
    _can(actor, "edit")
    name, member_ids = await _validate(db, str(payload.get("name") or ""), payload.get("member_ids") or [])
    tag = UserTag(
        name=name,
        description=str(payload.get("description") or "").strip(),
        is_active=bool(payload.get("is_active", True)),
    )
    db.add(tag)
    await db.flush()
    for user_id in member_ids:
        db.add(UserTagMember(tag_id=tag.id, user_id=user_id))
    from app.modules.platform.audit import record_audit

    await record_audit(db, actor, "iam.user_tag.create", "iam_user_tag", tag.id, tag.name, after={"member_count": len(member_ids), "is_active": tag.is_active})
    await db.commit()
    return await _tag_out(db, tag)


async def update_tag(db: AsyncSession, actor: Actor, tag_id: str, payload: dict) -> dict:
    _can(actor, "edit")
    tag = await db.get(UserTag, tag_id)
    if tag is None:
        raise AppError("not_found", "人员标签不存在", 404)
    name, member_ids = await _validate(db, str(payload.get("name") or ""), payload.get("member_ids") or [], tag.id)
    current = (await db.execute(select(UserTagMember).where(UserTagMember.tag_id == tag.id))).scalars().all()
    before = {"name": tag.name, "member_count": len(current), "is_active": tag.is_active}
    tag.name = name
    tag.description = str(payload.get("description") or "").strip()
    tag.is_active = bool(payload.get("is_active", True))
    tag.updated_at = utcnow()
    await _replace_members(db, tag, current, member_ids)
    from app.modules.platform.audit import record_audit

    await record_audit(db, actor, "iam.user_tag.update", "iam_user_tag", tag.id, tag.name, before=before, after={"name": tag.name, "member_count": len(member_ids), "is_active": tag.is_active})
    await db.commit()
    return await _tag_out(db, tag)


async def delete_tag(db: AsyncSession, actor: Actor, tag_id: str) -> dict:
    _can(actor, "edit")
    tag = await db.get(UserTag, tag_id)
    if tag is None:
        raise AppError("not_found", "人员标签不存在", 404)
    from app.modules.workflow.assignees import reference_count

    references = await reference_count(db, "tag", tag.id)
    if references:
        raise AppError("tag_in_use", f"仍有 {references} 个流程模板引用该标签，请先移除引用或停用标签", 409)
    members = (await db.execute(select(UserTagMember).where(UserTagMember.tag_id == tag.id))).scalars().all()
    for member in members:
        await db.delete(member)
    await db.delete(tag)
    from app.modules.platform.audit import record_audit

    await record_audit(db, actor, "iam.user_tag.delete", "iam_user_tag", tag.id, tag.name, before={"member_count": len(members)})
    await db.commit()
    return {"deleted": True}
