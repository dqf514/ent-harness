from __future__ import annotations

import json
import logging

from datetime import datetime

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.actor import Actor
from app.core.errors import AppError
from app.core.realtime import hub
from app.core.utils import utcnow
from app.modules.chat.models import ChatMessage, Conversation, ConversationMember
from app.modules.chat.schemas import GroupCreate, GroupUpdate, MessageCreate, MessageUpdate
from app.modules.iam.models import User

logger = logging.getLogger("ent.chat.knowledge")


def _iso(dt: datetime | None) -> str | None:
    return dt.isoformat() if dt else None


def _naive(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt.replace(tzinfo=None) if dt.tzinfo else dt


def _user_brief(u: User) -> dict:
    return {
        "id": u.id,
        "username": u.username,
        "display_name": u.display_name or u.username,
        "initials": (u.display_name or u.username or "?")[:1],
    }


async def _load_users(db: AsyncSession, user_ids: set[str]) -> dict[str, User]:
    ids = [uid for uid in user_ids if uid]
    if not ids:
        return {}
    rows = (await db.execute(select(User).where(User.id.in_(ids)))).scalars().all()
    return {u.id: u for u in rows}


async def _member_row(db: AsyncSession, conv_id: str, user_id: str) -> ConversationMember | None:
    return (
        await db.execute(
            select(ConversationMember).where(
                ConversationMember.conversation_id == conv_id, ConversationMember.user_id == user_id
            )
        )
    ).scalar_one_or_none()


async def _require_member(db: AsyncSession, conv_id: str, actor: Actor) -> ConversationMember:
    conv = await db.get(Conversation, conv_id)
    if conv is None:
        raise AppError("not_found", "会话不存在", 404)
    member = await _member_row(db, conv_id, actor.user_id)
    if member is None:
        raise AppError("forbidden", "你不在该会话中", 403)
    return member


async def _member_ids(db: AsyncSession, conv_id: str) -> list[str]:
    return list(
        (await db.execute(select(ConversationMember.user_id).where(ConversationMember.conversation_id == conv_id))).scalars().all()
    )


def _preview(content_type: str, content: str, attachments: list | None = None) -> str:
    if content_type == "image":
        return "[图片]"
    if content_type == "file":
        name = (attachments or [{}])[0].get("name") if attachments else ""
        return f"[文件] {name}" if name else "[文件]"
    if content_type == "system":
        return content[:120]
    return content.replace("\n", " ")[:120]


async def _unread_count(db: AsyncSession, conv_id: str, member: ConversationMember) -> int:
    stmt = select(func.count(ChatMessage.id)).where(
        ChatMessage.conversation_id == conv_id,
        ChatMessage.deleted_at.is_(None),
        ChatMessage.created_at > _naive(member.last_read_at),
    )
    if member.user_id:
        stmt = stmt.where(or_(ChatMessage.sender_id != member.user_id, ChatMessage.sender_id.is_(None)))
    return int((await db.execute(stmt)).scalar_one() or 0)


async def _latest_message(db: AsyncSession, conv_id: str, *, include_deleted: bool = False) -> ChatMessage | None:
    stmt = select(ChatMessage).where(ChatMessage.conversation_id == conv_id)
    if not include_deleted:
        stmt = stmt.where(ChatMessage.deleted_at.is_(None))
    return (await db.execute(stmt.order_by(ChatMessage.created_at.desc(), ChatMessage.id.desc()).limit(1))).scalars().first()


async def _refresh_conversation_preview(db: AsyncSession, conv: Conversation) -> None:
    latest = await _latest_message(db, conv.id)
    if latest is None:
        conv.last_message_at = None
        conv.last_message_preview = ""
    else:
        conv.last_message_at = latest.created_at
        conv.last_message_preview = _preview(latest.content_type, latest.content, latest.attachments or [])


async def _conversation_out(db: AsyncSession, conv: Conversation, actor: Actor, member: ConversationMember) -> dict:
    members = (
        await db.execute(select(ConversationMember).where(ConversationMember.conversation_id == conv.id))
    ).scalars().all()
    users = await _load_users(db, {m.user_id for m in members})
    name = conv.name
    if conv.type == "direct":
        other = next((m for m in members if m.user_id != actor.user_id), None)
        other_user = users.get(other.user_id) if other else None
        name = (other_user.display_name or other_user.username) if other_user else "私聊"
    unread = await _unread_count(db, conv.id, member)
    latest = await _latest_message(db, conv.id)
    sender = users.get(latest.sender_id) if latest and latest.sender_id else None
    last_sender = (sender.display_name or sender.username) if sender else ""
    last_preview = _preview(latest.content_type, latest.content, latest.attachments or []) if latest else ""
    return {
        "id": conv.id,
        "type": conv.type,
        "name": name,
        "description": conv.description,
        "owner_id": conv.owner_id,
        "direct_key": conv.direct_key,
        "member_count": len(members),
        "my_role": member.role,
        "unread": unread,
        "last_message_at": _iso(conv.last_message_at),
        "last_message_preview": last_preview,
        "last_message_sender": last_sender,
        "is_pinned": member.pinned_at is not None,
        "pinned_at": _iso(member.pinned_at),
        "last_read_at": _iso(member.last_read_at),
        "members": [
            {
                **_user_brief(users[m.user_id]),
                "role": m.role,
                "is_self": m.user_id == actor.user_id,
                "last_read_at": _iso(m.last_read_at),
            }
            for m in members
            if m.user_id in users
        ],
        "created_at": _iso(conv.created_at),
    }


def _message_out(
    message: ChatMessage,
    users: dict[str, User],
    read_map: dict[str, datetime],
    reply: ChatMessage | None = None,
) -> dict:
    sender = users.get(message.sender_id) if message.sender_id else None
    deleted = message.deleted_at is not None
    read_count = 0
    if not deleted and message.sender_id:
        created = _naive(message.created_at)
        for uid, last_read in read_map.items():
            if uid == message.sender_id:
                continue
            if _naive(last_read) is not None and created is not None and _naive(last_read) >= created:
                read_count += 1
    reply_out = None
    if reply is not None:
        reply_sender = users.get(reply.sender_id) if reply.sender_id else None
        reply_out = {
            "id": reply.id,
            "sender_name": (reply_sender.display_name or reply_sender.username) if reply_sender else "系统",
            "content": "" if reply.deleted_at else reply.content[:200],
            "content_type": reply.content_type,
            "deleted": reply.deleted_at is not None,
        }
    return {
        "id": message.id,
        "conversation_id": message.conversation_id,
        "sender_id": message.sender_id,
        "sender_name": (sender.display_name or sender.username) if sender else "系统",
        "sender_initials": ((sender.display_name or sender.username) if sender else "系")[:1],
        "content": "" if deleted else message.content,
        "content_type": message.content_type,
        "reply_to_id": message.reply_to_id,
        "reply": reply_out,
        "mentions": message.mentions or [],
        "attachments": message.attachments or [],
        "edited_at": _iso(message.edited_at),
        "deleted": deleted,
        "read_count": read_count,
        "created_at": _iso(message.created_at),
    }


async def list_users(db: AsyncSession, actor: Actor, q: str = "") -> dict:
    stmt = select(User).where(User.is_active.is_(True)).order_by(User.display_name, User.username).limit(100)
    if q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(User.display_name.ilike(like), User.username.ilike(like)))
    rows = (await db.execute(stmt)).scalars().all()
    return {"items": [{**_user_brief(u), "is_self": u.id == actor.user_id} for u in rows]}


async def list_conversations(db: AsyncSession, actor: Actor, q: str = "") -> dict:
    member_rows = (
        await db.execute(select(ConversationMember).where(ConversationMember.user_id == actor.user_id, ConversationMember.hidden_at.is_(None)))
    ).scalars().all()
    if not member_rows:
        return {"items": []}
    conv_ids = [m.conversation_id for m in member_rows]
    convs = (await db.execute(select(Conversation).where(Conversation.id.in_(conv_ids)))).scalars().all()
    member_by_conv = {m.conversation_id: m for m in member_rows}
    items = []
    for conv in convs:
        out = await _conversation_out(db, conv, actor, member_by_conv[conv.id])
        if q.strip():
            needle = q.strip().lower()
            haystack = f"{out['name']} {out['last_message_preview']} {out['last_message_sender']}".lower()
            if needle not in haystack:
                continue
        out.pop("members", None)
        items.append(out)
    items.sort(key=lambda c: (1 if c["is_pinned"] else 0, c["last_message_at"] or c["created_at"] or ""), reverse=True)
    return {"items": items}


async def get_conversation(db: AsyncSession, actor: Actor, conv_id: str) -> dict:
    member = await _require_member(db, conv_id, actor)
    conv = await db.get(Conversation, conv_id)
    assert conv is not None
    return await _conversation_out(db, conv, actor, member)


async def hide_conversation(db: AsyncSession, actor: Actor, conv_id: str) -> dict:
    member = await _require_member(db, conv_id, actor)
    now = utcnow()
    member.hidden_at = now
    member.last_read_at = now
    from app.modules.platform.audit import record_audit

    await record_audit(db, actor, "chat.conversation.hide", "chat_conversation", conv_id, context={"scope": "current_user"})
    await db.commit()
    return {"hidden": True}


async def set_pinned(db: AsyncSession, actor: Actor, conv_id: str, pinned: bool) -> dict:
    member = await _require_member(db, conv_id, actor)
    member.pinned_at = utcnow() if pinned else None
    from app.modules.platform.audit import record_audit

    await record_audit(db, actor, "chat.conversation.pin", "chat_conversation", conv_id, context={"scope": "current_user", "pinned": pinned})
    await db.commit()
    return {"is_pinned": pinned}


async def get_or_create_direct(db: AsyncSession, actor: Actor, other_user_id: str) -> dict:
    if other_user_id == actor.user_id:
        raise AppError("validation_error", "不能与自己发起单聊", 422)
    other = await db.get(User, other_user_id)
    if other is None or not other.is_active:
        raise AppError("not_found", "用户不存在或已停用", 404)
    direct_key = ":".join(sorted([actor.user_id, other_user_id]))
    conv = (
        await db.execute(select(Conversation).where(Conversation.direct_key == direct_key))
    ).scalar_one_or_none()
    if conv is None:
        conv = Conversation(type="direct", name="", owner_id=actor.user_id, direct_key=direct_key)
        db.add(conv)
        await db.flush()
        db.add_all(
            [
                ConversationMember(conversation_id=conv.id, user_id=actor.user_id, role="owner"),
                ConversationMember(conversation_id=conv.id, user_id=other_user_id, role="member"),
            ]
        )
        await db.commit()
        await db.refresh(conv)
    member = await _member_row(db, conv.id, actor.user_id)
    assert member is not None
    if member.hidden_at is not None:
        member.hidden_at = None
        await db.commit()
    out = await _conversation_out(db, conv, actor, member)
    await hub.send_to_users([actor.user_id, other_user_id], {"type": "chat.conversation", "conversation_id": conv.id})
    return out


async def create_group(db: AsyncSession, actor: Actor, payload: GroupCreate) -> dict:
    member_ids = [uid for uid in dict.fromkeys([actor.user_id, *payload.member_ids]) if uid]
    users = await _load_users(db, set(member_ids))
    missing = [uid for uid in member_ids if uid not in users]
    if missing:
        raise AppError("user_not_found", f"成员不存在：{', '.join(missing)}", 404)
    conv = Conversation(
        type="group",
        name=payload.name.strip(),
        description=payload.description,
        owner_id=actor.user_id,
    )
    db.add(conv)
    await db.flush()
    for uid in member_ids:
        db.add(
            ConversationMember(
                conversation_id=conv.id,
                user_id=uid,
                role="owner" if uid == actor.user_id else "member",
            )
        )
    _add_system_message(db, conv, actor, f"{actor.display_name} 创建了群聊「{conv.name}」")
    await db.commit()
    await db.refresh(conv)
    member = await _member_row(db, conv.id, actor.user_id)
    assert member is not None
    out = await _conversation_out(db, conv, actor, member)
    await hub.send_to_users(member_ids, {"type": "chat.conversation", "conversation_id": conv.id})
    return out


async def update_group(db: AsyncSession, actor: Actor, conv_id: str, payload: GroupUpdate) -> dict:
    member = await _require_member(db, conv_id, actor)
    conv = await db.get(Conversation, conv_id)
    assert conv is not None
    if conv.type != "group":
        raise AppError("validation_error", "单聊不支持修改信息", 400)
    if conv.owner_id != actor.user_id and not actor.is_system_admin:
        raise AppError("forbidden", "只有群主可以修改群信息", 403)
    data = payload.model_dump(exclude_unset=True)
    if data.get("name"):
        conv.name = str(data["name"]).strip()
    if "description" in data and data["description"] is not None:
        conv.description = str(data["description"])
    conv.updated_at = utcnow()
    await db.commit()
    await db.refresh(conv)
    await hub.send_to_users(await _member_ids(db, conv_id), {"type": "chat.conversation", "conversation_id": conv_id})
    return await _conversation_out(db, conv, actor, member)


async def add_members(db: AsyncSession, actor: Actor, conv_id: str, user_ids: list[str]) -> dict:
    member = await _require_member(db, conv_id, actor)
    conv = await db.get(Conversation, conv_id)
    assert conv is not None
    if conv.type != "group":
        raise AppError("validation_error", "单聊不支持添加成员", 400)
    existing = set(await _member_ids(db, conv_id))
    new_ids = [uid for uid in dict.fromkeys(user_ids) if uid and uid not in existing]
    if not new_ids:
        return await _conversation_out(db, conv, actor, member)
    users = await _load_users(db, set(new_ids))
    missing = [uid for uid in new_ids if uid not in users]
    if missing:
        raise AppError("user_not_found", f"成员不存在：{', '.join(missing)}", 404)
    for uid in new_ids:
        db.add(ConversationMember(conversation_id=conv.id, user_id=uid, role="member"))
    names = "、".join((users[uid].display_name or users[uid].username) for uid in new_ids)
    _add_system_message(db, conv, actor, f"{actor.display_name} 邀请 {names} 加入了群聊")
    await db.commit()
    await hub.send_to_users(await _member_ids(db, conv_id), {"type": "chat.conversation", "conversation_id": conv_id})
    return await _conversation_out(db, conv, actor, member)


async def remove_member(db: AsyncSession, actor: Actor, conv_id: str, user_id: str) -> dict:
    await _require_member(db, conv_id, actor)
    conv = await db.get(Conversation, conv_id)
    assert conv is not None
    if conv.type != "group":
        raise AppError("validation_error", "单聊不支持移除成员", 400)
    target = await _member_row(db, conv_id, user_id)
    if target is None:
        raise AppError("not_found", "成员不在群中", 404)
    leaving = user_id == actor.user_id
    if not leaving and conv.owner_id != actor.user_id and not actor.is_system_admin:
        raise AppError("forbidden", "只有群主可以移除成员", 403)
    target_user = await db.get(User, user_id)
    target_name = (target_user.display_name or target_user.username) if target_user else user_id
    await db.delete(target)
    if leaving:
        _add_system_message(db, conv, actor, f"{target_name} 退出了群聊")
    else:
        _add_system_message(db, conv, actor, f"{actor.display_name} 将 {target_name} 移出了群聊")
    remaining = [m for m in (
        await db.execute(select(ConversationMember).where(ConversationMember.conversation_id == conv_id))
    ).scalars().all() if m.user_id != user_id]
    if not remaining:
        await db.commit()
        raise AppError("not_found", "会话已无成员", 404)
    if leaving and conv.owner_id == user_id:
        # 群主退出时把群主转给最早加入的成员
        new_owner = sorted(remaining, key=lambda m: m.joined_at)[0]
        conv.owner_id = new_owner.user_id
        new_owner.role = "owner"
    await db.commit()
    await hub.send_to_users([*[m.user_id for m in remaining], user_id], {"type": "chat.conversation", "conversation_id": conv_id})
    if leaving:
        return {"left": True, "conversation_id": conv_id}
    return await get_conversation(db, actor, conv_id)


def _add_system_message(db: AsyncSession, conv: Conversation, actor: Actor, content: str) -> ChatMessage:
    message = ChatMessage(
        conversation_id=conv.id,
        sender_id=None,
        content=content,
        content_type="system",
        created_at=utcnow(),
    )
    db.add(message)
    conv.last_message_at = message.created_at
    conv.last_message_preview = content[:120]
    return message


async def _serialize_messages(db: AsyncSession, rows: list[ChatMessage]) -> list[dict]:
    if not rows:
        return []
    conv_id = rows[0].conversation_id
    members = (
        await db.execute(select(ConversationMember).where(ConversationMember.conversation_id == conv_id))
    ).scalars().all()
    read_map = {m.user_id: m.last_read_at for m in members}
    user_ids = {m.sender_id for m in rows if m.sender_id} | {m.user_id for m in members}
    reply_ids = {m.reply_to_id for m in rows if m.reply_to_id}
    replies: dict[str, ChatMessage] = {}
    if reply_ids:
        for r in (await db.execute(select(ChatMessage).where(ChatMessage.id.in_(list(reply_ids))))).scalars().all():
            replies[r.id] = r
            if r.sender_id:
                user_ids.add(r.sender_id)
    users = await _load_users(db, user_ids)
    return [_message_out(m, users, read_map, replies.get(m.reply_to_id or "")) for m in rows]


async def list_messages(
    db: AsyncSession, actor: Actor, conv_id: str, before: str | None = None, limit: int = 50
) -> dict:
    await _require_member(db, conv_id, actor)
    limit = min(max(limit, 1), 200)
    stmt = select(ChatMessage).where(ChatMessage.conversation_id == conv_id)
    if before:
        try:
            boundary = datetime.fromisoformat(before)
        except ValueError as exc:
            raise AppError("validation_error", "before 时间格式无效", 422) from exc
        stmt = stmt.where(ChatMessage.created_at < _naive(boundary))
    rows = list((await db.execute(stmt.order_by(ChatMessage.created_at.desc()).limit(limit + 1))).scalars().all())
    has_more = len(rows) > limit
    rows = rows[:limit]
    rows.reverse()

    return {"items": await _serialize_messages(db, rows), "has_more": has_more}


async def messages_around(db: AsyncSession, actor: Actor, conv_id: str, message_id: str) -> dict:
    await _require_member(db, conv_id, actor)
    target = await db.get(ChatMessage, message_id)
    if target is None or target.conversation_id != conv_id:
        raise AppError("not_found", "目标消息不存在或不属于该会话", 404)
    boundary = _naive(target.created_at)
    before = list((await db.execute(
        select(ChatMessage).where(ChatMessage.conversation_id == conv_id, ChatMessage.created_at < boundary)
        .order_by(ChatMessage.created_at.desc()).limit(26)
    )).scalars().all())
    after = list((await db.execute(
        select(ChatMessage).where(ChatMessage.conversation_id == conv_id, ChatMessage.created_at > boundary)
        .order_by(ChatMessage.created_at.asc()).limit(26)
    )).scalars().all())
    has_more_before, has_more_after = len(before) > 25, len(after) > 25
    rows = [*reversed(before[:25]), target, *after[:25]]
    return {
        "items": await _serialize_messages(db, rows),
        "has_more_before": has_more_before,
        "has_more_after": has_more_after,
    }


async def send_message(db: AsyncSession, actor: Actor, conv_id: str, payload: MessageCreate) -> dict:
    member = await _require_member(db, conv_id, actor)
    conv = await db.get(Conversation, conv_id)
    assert conv is not None

    content_type = payload.content_type if payload.content_type in ("text", "image", "file") else "text"
    content = payload.content
    if content_type == "text" and not content.strip() and not payload.attachments:
        raise AppError("validation_error", "消息内容不能为空", 422)
    if content_type in ("image", "file") and not payload.attachments:
        raise AppError("validation_error", "缺少附件", 422)
    reply: ChatMessage | None = None
    if payload.reply_to_id:
        reply = await db.get(ChatMessage, payload.reply_to_id)
        if reply is None or reply.conversation_id != conv_id:
            raise AppError("not_found", "引用的消息不存在", 404)
    mentions = [str(uid) for uid in (payload.mentions or [])]

    message = ChatMessage(
        conversation_id=conv_id,
        sender_id=actor.user_id,
        content=content,
        content_type=content_type,
        reply_to_id=payload.reply_to_id,
        mentions=mentions,
        attachments=payload.attachments or [],
        created_at=utcnow(),
    )
    db.add(message)
    conv.last_message_at = message.created_at
    conv.last_message_preview = _preview(content_type, content, payload.attachments)
    member.last_read_at = message.created_at
    members = (await db.execute(select(ConversationMember).where(ConversationMember.conversation_id == conv_id))).scalars().all()
    for other_member in members:
        other_member.hidden_at = None
    await db.commit()
    await db.refresh(message)

    from app.modules.kb.chat_ingest import ingest_chat_file

    for attachment in payload.attachments or []:
        if not attachment.get("stored"):
            continue
        try:
            await ingest_chat_file(
                db, actor, stored_name=str(attachment["stored"]), original_name=str(attachment.get("name") or "document"),
                content_type=str(attachment.get("mime") or "application/octet-stream"), conversation_id=conv.id,
                conversation_title=conv.name or "私聊", message_id=message.id,
            )
        except Exception:  # noqa: BLE001 — 入库失败不影响消息送达
            logger.exception("内部聊天附件自动入库失败（message=%s）", message.id)

    members = (
        await db.execute(select(ConversationMember).where(ConversationMember.conversation_id == conv_id))
    ).scalars().all()
    read_map = {m.user_id: m.last_read_at for m in members}
    user_ids = {m.user_id for m in members} | {actor.user_id}
    if reply and reply.sender_id:
        user_ids.add(reply.sender_id)
    users = await _load_users(db, user_ids)
    out = _message_out(message, users, read_map, reply)
    await hub.send_to_users([m.user_id for m in members], {
        "type": "chat.message",
        "conversation_id": conv_id,
        "message": out,
    })
    return out


async def mark_read(db: AsyncSession, actor: Actor, conv_id: str) -> dict:
    member = await _require_member(db, conv_id, actor)
    now = utcnow()
    member.last_read_at = now
    await db.commit()
    ids = await _member_ids(db, conv_id)
    await hub.send_to_users(ids, {
        "type": "chat.read",
        "conversation_id": conv_id,
        "user_id": actor.user_id,
        "last_read_at": _iso(now),
    })
    return {"ok": True, "last_read_at": _iso(now)}


async def typing(db: AsyncSession, actor: Actor, conv_id: str) -> dict:
    await _require_member(db, conv_id, actor)
    ids = [uid for uid in await _member_ids(db, conv_id) if uid != actor.user_id]
    await hub.send_to_users(ids, {"type": "chat.typing", "conversation_id": conv_id, "user_id": actor.user_id, "name": actor.display_name})
    return {"ok": True}


async def recall_message(db: AsyncSession, actor: Actor, message_id: str) -> dict:
    message = await db.get(ChatMessage, message_id)
    if message is None:
        raise AppError("not_found", "消息不存在", 404)
    await _require_member(db, message.conversation_id, actor)
    conv = await db.get(Conversation, message.conversation_id)
    allowed = message.sender_id == actor.user_id or actor.is_system_admin or (conv and conv.owner_id == actor.user_id)
    if not allowed:
        raise AppError("forbidden", "只能撤回自己发送的消息", 403)
    if message.deleted_at is None:
        message.deleted_at = utcnow()
        if conv is not None:
            await _refresh_conversation_preview(db, conv)
        await db.commit()
    ids = await _member_ids(db, message.conversation_id)
    await hub.send_to_users(ids, {
        "type": "chat.message.updated",
        "conversation_id": message.conversation_id,
        "message": {"id": message.id, "deleted": True, "content": "", "content_type": message.content_type},
    })
    return {"deleted": True, "id": message.id}


async def edit_message(db: AsyncSession, actor: Actor, message_id: str, payload: MessageUpdate) -> dict:
    message = await db.get(ChatMessage, message_id)
    if message is None:
        raise AppError("not_found", "消息不存在", 404)
    await _require_member(db, message.conversation_id, actor)
    if message.sender_id != actor.user_id:
        raise AppError("forbidden", "只能编辑自己发送的消息", 403)
    if message.deleted_at is not None or message.content_type != "text":
        raise AppError("invalid_message", "该消息不支持编辑", 400)
    message.content = payload.content
    message.edited_at = utcnow()
    latest = await _latest_message(db, message.conversation_id)
    if latest is not None and latest.id == message.id:
        conv = await db.get(Conversation, message.conversation_id)
        if conv is not None:
            conv.last_message_preview = _preview(message.content_type, message.content, message.attachments or [])
    await db.commit()
    await db.refresh(message)
    ids = await _member_ids(db, message.conversation_id)
    members = (
        await db.execute(select(ConversationMember).where(ConversationMember.conversation_id == message.conversation_id))
    ).scalars().all()
    users = await _load_users(db, {message.sender_id} if message.sender_id else set())
    out = _message_out(message, users, {m.user_id: m.last_read_at for m in members})
    await hub.send_to_users(ids, {
        "type": "chat.message.updated",
        "conversation_id": message.conversation_id,
        "message": out,
    })
    return out


async def search_messages(db: AsyncSession, actor: Actor, q: str, limit: int = 30, conv_id: str = "") -> dict:
    keyword = q.strip()[:200]
    if not keyword:
        return {"items": []}
    if conv_id:
        await _require_member(db, conv_id, actor)
        member_conv_ids = [conv_id]
    else:
        member_conv_ids = list((await db.execute(
            select(ConversationMember.conversation_id).where(
                ConversationMember.user_id == actor.user_id,
                ConversationMember.hidden_at.is_(None),
            )
        )).scalars().all())
    if not member_conv_ids:
        return {"items": []}
    like = f"%{keyword}%"
    base_filter = (
        ChatMessage.conversation_id.in_(list(member_conv_ids)),
        ChatMessage.deleted_at.is_(None),
        ChatMessage.content_type != "system",
    )
    content_rows = list((await db.execute(
        select(ChatMessage).where(*base_filter, ChatMessage.content.ilike(like))
        .order_by(ChatMessage.created_at.desc()).limit(min(max(limit * 3, 50), 300))
    )).scalars().all())
    attachment_candidates = list((await db.execute(
        select(ChatMessage).where(*base_filter, ChatMessage.content_type.in_(("file", "image")))
        .order_by(ChatMessage.created_at.desc()).limit(500)
    )).scalars().all())
    needle = keyword.lower()
    matched_files = [
        row for row in attachment_candidates
        if needle in json.dumps(row.attachments or [], ensure_ascii=False).lower()
    ]
    merged = {row.id: row for row in [*content_rows, *matched_files]}
    rows = sorted(merged.values(), key=lambda row: (row.created_at, row.id), reverse=True)[:min(max(limit, 1), 100)]
    if not rows:
        return {"items": []}
    conv_ids = list({m.conversation_id for m in rows})
    convs = {
        c.id: c for c in (await db.execute(select(Conversation).where(Conversation.id.in_(conv_ids)))).scalars().all()
    }
    member_rows = (await db.execute(select(ConversationMember).where(ConversationMember.conversation_id.in_(conv_ids)))).scalars().all()
    users = await _load_users(db, {m.sender_id for m in rows if m.sender_id} | {m.user_id for m in member_rows})
    direct_names: dict[str, str] = {}
    for member in member_rows:
        conv = convs.get(member.conversation_id)
        if conv and conv.type == "direct" and member.user_id != actor.user_id:
            user = users.get(member.user_id)
            if user:
                direct_names[conv.id] = user.display_name or user.username
    result = []
    for message in rows:
        conv = convs.get(message.conversation_id)
        sender = users.get(message.sender_id) if message.sender_id else None
        source = message.content or next((str(item.get("name") or "") for item in (message.attachments or []) if isinstance(item, dict)), "")
        position = source.lower().find(keyword.lower())
        start = max(0, (position if position >= 0 else 0) - 60)
        snippet = source[start:start + 220]
        result.append({
            "id": message.id,
            "conversation_id": message.conversation_id,
            "conversation_name": direct_names.get(message.conversation_id, conv.name if conv else "") or "私聊",
            "conversation_type": conv.type if conv else "direct",
            "sender_name": (sender.display_name or sender.username) if sender else "系统",
            "content_type": message.content_type,
            "content": snippet,
            "created_at": _iso(message.created_at),
        })
    return {"items": result}
