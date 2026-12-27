"""统一审计服务：追加事件、哈希链验证、筛选与 CSV 导出。"""
from __future__ import annotations

import csv
import hashlib
import io
import json
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.actor import Actor
from app.core.errors import AppError, Forbidden
from app.core.utils import utcnow
from app.modules.platform.models import AuditEvent


def _canonical(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str, separators=(",", ":"))


def _event_hash(event: AuditEvent) -> str:
    created_at = event.created_at.replace(tzinfo=None) if event.created_at and event.created_at.tzinfo else event.created_at
    payload = {
        "sequence": event.sequence,
        "actor_id": event.actor_id,
        "actor_name": event.actor_name,
        "action": event.action,
        "resource_type": event.resource_type,
        "resource_id": event.resource_id,
        "resource_label": event.resource_label,
        "before": event.before,
        "after": event.after,
        "context": event.context,
        "previous_hash": event.previous_hash,
        "created_at": created_at.isoformat() if created_at else None,
    }
    return hashlib.sha256(_canonical(payload).encode("utf-8")).hexdigest()


async def record_audit(
    db: AsyncSession,
    actor: Actor,
    action: str,
    resource_type: str,
    resource_id: str = "",
    resource_label: str = "",
    *,
    before=None,
    after=None,
    context: dict | None = None,
) -> AuditEvent:
    """在业务事务内追加审计；调用方负责与业务数据一起 commit。"""
    previous = (
        await db.execute(select(AuditEvent).order_by(AuditEvent.sequence.desc()).limit(1).with_for_update())
    ).scalars().first()
    sequence = (previous.sequence if previous else 0) + 1
    event = AuditEvent(
        sequence=sequence,
        actor_id=actor.user_id,
        actor_name=actor.display_name,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        resource_label=resource_label,
        before=before,
        after=after,
        context=context or {},
        previous_hash=previous.event_hash if previous else "",
        created_at=utcnow(),
    )
    event.event_hash = _event_hash(event)
    db.add(event)
    return event


def _out(event: AuditEvent) -> dict:
    return {
        "id": event.id,
        "sequence": event.sequence,
        "actor_id": event.actor_id,
        "actor_name": event.actor_name,
        "action": event.action,
        "resource_type": event.resource_type,
        "resource_id": event.resource_id,
        "resource_label": event.resource_label,
        "before": event.before,
        "after": event.after,
        "context": event.context,
        "previous_hash": event.previous_hash,
        "event_hash": event.event_hash,
        "created_at": event.created_at.isoformat() if event.created_at else None,
    }


def _filters(stmt, actor_id: str, action: str, resource_type: str, resource_id: str, start: str, end: str):
    if actor_id:
        stmt = stmt.where(AuditEvent.actor_id == actor_id)
    if action:
        stmt = stmt.where(AuditEvent.action == action)
    if resource_type:
        stmt = stmt.where(AuditEvent.resource_type == resource_type)
    if resource_id:
        stmt = stmt.where(AuditEvent.resource_id == resource_id)
    try:
        if start:
            stmt = stmt.where(AuditEvent.created_at >= datetime.fromisoformat(start))
        if end:
            stmt = stmt.where(AuditEvent.created_at <= datetime.fromisoformat(end))
    except ValueError as exc:
        raise AppError("validation_error", "审计日期格式无效", 422) from exc
    return stmt


async def list_events(
    db: AsyncSession,
    actor: Actor,
    *,
    actor_id: str = "",
    action: str = "",
    resource_type: str = "",
    resource_id: str = "",
    start: str = "",
    end: str = "",
    limit: int = 100,
) -> dict:
    if not actor.can("platform.audit", "read"):
        raise Forbidden("platform.audit")
    stmt = _filters(select(AuditEvent), actor_id, action, resource_type, resource_id, start, end)
    rows = (await db.execute(stmt.order_by(AuditEvent.sequence.desc()).limit(min(max(limit, 1), 500)))).scalars().all()
    return {"items": [_out(event) for event in rows]}


async def verify_chain(db: AsyncSession, actor: Actor) -> dict:
    if not actor.can("platform.audit", "read"):
        raise Forbidden("platform.audit")
    rows = (await db.execute(select(AuditEvent).order_by(AuditEvent.sequence))).scalars().all()
    previous_hash = ""
    expected_sequence = 1
    for event in rows:
        if event.sequence != expected_sequence or event.previous_hash != previous_hash or event.event_hash != _event_hash(event):
            return {"valid": False, "checked": expected_sequence - 1, "broken_sequence": event.sequence}
        previous_hash = event.event_hash
        expected_sequence += 1
    return {"valid": True, "checked": len(rows), "broken_sequence": None}


async def export_csv(db: AsyncSession, actor: Actor, **filters) -> bytes:
    if not actor.can("platform.audit", "read"):
        raise Forbidden("platform.audit")
    stmt = _filters(select(AuditEvent), **filters)
    rows = (await db.execute(stmt.order_by(AuditEvent.sequence).limit(10000))).scalars().all()
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["序号", "时间", "操作人", "动作", "资源类型", "资源ID", "资源名称", "变更前", "变更后", "事件哈希"])
    for event in rows:
        writer.writerow([
            event.sequence,
            event.created_at.isoformat() if event.created_at else "",
            event.actor_name,
            event.action,
            event.resource_type,
            event.resource_id,
            event.resource_label,
            _canonical(event.before),
            _canonical(event.after),
            event.event_hash,
        ])
    return ("﻿" + output.getvalue()).encode("utf-8")
