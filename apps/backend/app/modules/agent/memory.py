"""分层个人记忆：增量工作摘要、去重长期记忆、混合检索与预算控制。"""
from __future__ import annotations

import hashlib
import math
import re
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.actor import Actor
from app.core.errors import AppError
from app.core.utils import utcnow
from app.modules.agent.models import AgentMemory, AgentSessionLink, AgentWorkingMemory

MAX_FACTS_PER_USER = 200
MAX_WORKING_CHARS = 1600
MAX_CONTEXT_CHARS = 2400
SECRET_PATTERNS = (
    re.compile(r"(?i)(api[_ -]?key|secret|password|passwd|token|bearer|private[_ -]?key)\s*[:=：]"),
    re.compile(r"\b(sk-[A-Za-z0-9_-]{12,}|gh[pousr]_[A-Za-z0-9]{16,}|ent_[A-Za-z0-9_-]{20,})\b"),
    re.compile(r"\b\d{17}[\dXx]\b"),
    re.compile(r"(?:密码|口令|个人令牌|访问令牌|身份证号|私钥)\s*(?:是|为|[:=：])"),
)


def _naive(value: datetime | None) -> datetime | None:
    return value.replace(tzinfo=None) if value and value.tzinfo else value


def _hash(content: str) -> str:
    normalized = re.sub(r"\s+", " ", content.strip().lower())
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def _out(row: AgentMemory) -> dict:
    return {
        "id": row.id, "content": row.content, "kind": row.kind, "scope": row.scope,
        "importance": row.importance, "confidence": row.confidence, "pinned": row.pinned,
        "source_session_id": row.source_session_id, "access_count": row.access_count,
        "last_accessed_at": row.last_accessed_at.isoformat() if row.last_accessed_at else None,
        "expires_at": row.expires_at.isoformat() if row.expires_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


def _validate_content(content: str) -> None:
    if not content.strip():
        raise AppError("validation_error", "记忆内容不能为空", 422)
    if any(pattern.search(content) for pattern in SECRET_PATTERNS):
        raise AppError("sensitive_memory", "密码、令牌、证件号等敏感信息不能写入长期记忆", 422)


async def save_fact(
    db: AsyncSession,
    actor: Actor,
    content: str,
    *,
    kind: str = "fact",
    scope: str = "global",
    importance: float = 0.65,
    confidence: float = 0.85,
    pinned: bool = False,
    source_session_id: str | None = None,
    expires_at: datetime | None = None,
) -> dict:
    content = re.sub(r"\s+", " ", content.strip())[:600]
    _validate_content(content)
    content_hash = _hash(content)
    existing = (await db.execute(select(AgentMemory).where(AgentMemory.user_id == actor.user_id, AgentMemory.content_hash == content_hash))).scalar_one_or_none()
    if existing:
        existing.content = content
        existing.importance = max(existing.importance, importance)
        existing.confidence = max(existing.confidence, confidence)
        existing.pinned = existing.pinned or pinned
        existing.updated_at = utcnow()
        if source_session_id:
            existing.source_session_id = source_session_id
        return {**_out(existing), "exists": True}
    row = AgentMemory(
        user_id=actor.user_id, content=content, content_hash=content_hash,
        kind=kind if kind in ("profile", "preference", "fact", "project") else "fact",
        scope=scope[:32] or "global", importance=max(0, min(1, importance)),
        confidence=max(0, min(1, confidence)), pinned=pinned,
        source_session_id=source_session_id, expires_at=expires_at,
    )
    db.add(row)
    await db.flush()
    total = (await db.execute(select(AgentMemory).where(AgentMemory.user_id == actor.user_id))).scalars().all()
    if len(total) > MAX_FACTS_PER_USER:
        candidates = sorted((item for item in total if not item.pinned and item.id != row.id), key=lambda item: (item.importance, item.updated_at))
        for stale in candidates[: len(total) - MAX_FACTS_PER_USER]:
            await db.delete(stale)
    return _out(row)


async def list_facts(db: AsyncSession, actor: Actor, query: str = "") -> dict:
    stmt = select(AgentMemory).where(AgentMemory.user_id == actor.user_id)
    if query.strip():
        stmt = stmt.where(AgentMemory.content.ilike(f"%{query.strip()}%"))
    rows = (await db.execute(stmt.order_by(AgentMemory.pinned.desc(), AgentMemory.updated_at.desc()))).scalars().all()
    return {"items": [_out(row) for row in rows]}


async def update_fact(db: AsyncSession, actor: Actor, memory_id: str, *, content: str | None = None, pinned: bool | None = None, importance: float | None = None) -> dict:
    row = await db.get(AgentMemory, memory_id)
    if row is None or row.user_id != actor.user_id:
        raise AppError("not_found", "记忆不存在", 404)
    if content is not None:
        content = re.sub(r"\s+", " ", content.strip())[:600]
        _validate_content(content)
        row.content = content
        row.content_hash = _hash(content)
    if pinned is not None:
        row.pinned = pinned
    if importance is not None:
        row.importance = max(0, min(1, importance))
    row.updated_at = utcnow()
    await db.commit()
    return _out(row)


async def delete_fact(db: AsyncSession, actor: Actor, memory_id: str) -> dict:
    row = await db.get(AgentMemory, memory_id)
    if row is None or row.user_id != actor.user_id:
        raise AppError("not_found", "记忆不存在", 404)
    await db.delete(row)
    await db.commit()
    return {"deleted": True}


def _query_tokens(query: str) -> set[str]:
    query = re.sub(r"\s+", "", query.lower())
    words = set(re.findall(r"[a-z0-9_]{2,}|[一-鿿]{2,4}", query))
    if len(query) > 2:
        words.update(query[index:index + 2] for index in range(len(query) - 1) if not query[index:index + 2].isspace())
    return words


def _score(row: AgentMemory, tokens: set[str], now: datetime) -> float:
    content = row.content.lower()
    lexical = sum(1 for token in tokens if token and token in content) / max(1, len(tokens))
    updated = _naive(row.updated_at) or now
    age_days = max(0, (now - updated).total_seconds() / 86400)
    recency = math.exp(-age_days / 45)
    access = min(0.08, row.access_count * 0.01)
    return lexical * 0.42 + row.importance * 0.3 + recency * 0.16 + (0.12 if row.pinned else 0) + access


async def build_memory_context(db: AsyncSession, actor: Actor, session_id: str, question: str, *, update_access: bool = True) -> str:
    now = _naive(utcnow())
    working = await db.get(AgentWorkingMemory, session_id)
    if working and working.user_id != actor.user_id:
        working = None
    tokens = _query_tokens(question)
    rows = (await db.execute(select(AgentMemory).where(AgentMemory.user_id == actor.user_id))).scalars().all()
    valid = [row for row in rows if not _naive(row.expires_at) or _naive(row.expires_at) >= now]
    valid.sort(key=lambda row: _score(row, tokens, now), reverse=True)
    profile = [row for row in valid if row.kind in ("profile", "preference") and row.pinned][:3]
    selected = []
    for row in [*profile, *valid]:
        if row.id not in {item.id for item in selected}:
            selected.append(row)
        if len(selected) >= 8:
            break
    parts = []
    if working and working.summary:
        parts.append(f"会话增量摘要：{working.summary}")
    if selected:
        parts.append("相关长期记忆：" + "\n".join(f"- {row.content}" for row in selected))
    context = "\n".join(parts)
    if len(context) > MAX_CONTEXT_CHARS:
        context = context[:MAX_CONTEXT_CHARS] + "…"
    if update_access and selected:
        for row in selected:
            row.last_accessed_at = utcnow()
            row.access_count += 1
        await db.commit()
    return context


async def after_turn(db: AsyncSession, actor: Actor, session_id: str, question: str, answer: str) -> None:
    link = await db.get(AgentSessionLink, session_id)
    if link is None or link.user_id != actor.user_id:
        return
    working = await db.get(AgentWorkingMemory, session_id)
    if working is None:
        working = AgentWorkingMemory(session_id=session_id, user_id=actor.user_id, summary="", turn_count=0)
        db.add(working)
    if any(pattern.search(question) or pattern.search(answer) for pattern in SECRET_PATTERNS):
        latest = "[本轮包含敏感信息，未写入会话记忆]"
    else:
        latest = f"用户：{question.strip()[:450]}\n助手：{answer.strip()[:700]}"
    working.summary = f"{working.summary}\n{latest}" if working.summary else latest
    if len(working.summary) > MAX_WORKING_CHARS:
        working.summary = "…" + working.summary[-MAX_WORKING_CHARS:]
    working.turn_count += 1
    working.token_estimate = len(working.summary) // 2
    working.updated_at = utcnow()

    text = question.strip()
    explicit = re.match(r"^(?:请)?(?:帮我)?记住[：:，,]?\s*(.+)", text, re.I)
    preference = re.match(r"^(?:我叫|我负责|我的(?:职位|岗位|部门|公司|企业|客户)|我喜欢|我偏好|以后请|请始终|不要再)(.+)", text)
    try:
        if explicit and explicit.group(1).strip():
            await save_fact(db, actor, explicit.group(1).strip(), kind="preference", importance=0.9, pinned=True, source_session_id=session_id)
        elif preference:
            await save_fact(db, actor, text, kind="preference" if "喜欢" in text or "偏好" in text or "以后" in text or "始终" in text else "profile", importance=0.8, pinned=True, source_session_id=session_id)
    except AppError as exc:
        if exc.code != "sensitive_memory":
            raise
    await db.commit()
