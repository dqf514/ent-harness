"""AI 成果文件的捕获、持久化、预览与个人删除。"""
from __future__ import annotations

import asyncio
import mimetypes
import re
import shutil
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.actor import Actor
from app.core.config import settings
from app.core.errors import AppError
from app.core.security import create_file_token
from app.modules.agent.models import AgentArtifact, AgentConversation, AgentMessage
from app.modules.platform.audit import record_audit

ALLOWED_EXTENSIONS = {".html", ".htm", ".md", ".txt", ".csv", ".json", ".pdf", ".png", ".jpg", ".jpeg", ".webp", ".docx", ".xlsx", ".pptx"}
MAX_ARTIFACT_BYTES = 25 * 1024 * 1024
PATH_KEYS = {"path", "file", "filename", "file_path", "filepath", "target", "target_file", "output", "output_path"}


def _workspace_root() -> Path:
    base = settings.dsh_workspace_root or str(Path(settings.dsh_home or ".dsh") / "workspace")
    return Path(base).resolve()


def _artifact_root() -> Path:
    return (Path(settings.upload_dir) / "agent_artifacts").resolve()


def _out(row: AgentArtifact, actor: Actor) -> dict:
    return {
        "id": row.id,
        "conversation_id": row.conversation_id,
        "message_id": row.message_id,
        "name": row.original_name,
        "location": f"WorkSpace 成果 / {row.original_name}",
        "source_name": row.source_name,
        "content_type": row.content_type,
        "size": row.size,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "url": f"{settings.api_prefix}/agent/artifacts/{row.id}/file?t={create_file_token(actor.user_id, session_version=actor.session_version)}",
    }


def _candidate_paths(activities: list[dict]) -> list[str]:
    candidates: list[str] = []
    def visit(value, key: str = "") -> None:
        if isinstance(value, dict):
            for child_key, child in value.items():
                visit(child, str(child_key).lower())
        elif isinstance(value, list):
            for child in value:
                visit(child, key)
        elif isinstance(value, str):
            if key in PATH_KEYS and Path(value).suffix.lower() in ALLOWED_EXTENSIONS:
                candidates.append(value)
            for match in re.findall(r"(?:[A-Za-z]:[\\/]|/)[^\s\"'<>]+\.(?:html?|md|txt|csv|json|pdf|png|jpe?g|webp|docx|xlsx|pptx)", value, flags=re.IGNORECASE):
                candidates.append(match.rstrip(".,;)"))
    for activity in activities:
        visit(activity.get("rawInput") or {})
        visit(activity.get("detail") or "")
    return list(dict.fromkeys(candidates))[:20]


def _controlled_source(candidate: str) -> tuple[Path, str] | None:
    root = _workspace_root()
    raw = Path(candidate.strip().strip("\"'"))
    path = raw.resolve() if raw.is_absolute() else (root / raw).resolve()
    if root not in path.parents or not path.is_file() or path.suffix.lower() not in ALLOWED_EXTENSIONS:
        return None
    try:
        if path.stat().st_size > MAX_ARTIFACT_BYTES:
            return None
    except OSError:
        return None
    return path, path.relative_to(root).as_posix()


async def _store_file(db: AsyncSession, actor: Actor, conversation_id: str, message_id: str | None, source: Path, source_name: str) -> AgentArtifact:
    row = AgentArtifact(
        user_id=actor.user_id, conversation_id=conversation_id, message_id=message_id,
        original_name=source.name[:300], source_name=source_name[:500], stored_path="",
        content_type=mimetypes.guess_type(source.name)[0] or "application/octet-stream", size=source.stat().st_size,
    )
    db.add(row)
    await db.flush()
    directory = _artifact_root() / actor.user_id / conversation_id / row.id
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / row.original_name
    try:
        await asyncio.to_thread(shutil.copyfile, source, target)
    except OSError:
        await db.delete(row)
        raise
    row.stored_path = str(target)
    await record_audit(db, actor, "agent.artifact.create", "agent_artifact", row.id, row.original_name, after={"conversation_id": conversation_id, "size": row.size, "content_type": row.content_type})
    return row


async def capture_artifacts(db: AsyncSession, actor: Actor, conversation: AgentConversation, message: AgentMessage) -> None:
    existing = set((await db.execute(select(AgentArtifact.source_name).where(AgentArtifact.conversation_id == conversation.id))).scalars().all())
    for candidate in _candidate_paths(list(message.activities or [])):
        controlled = _controlled_source(candidate)
        if not controlled:
            continue
        source, source_name = controlled
        if source_name in existing:
            continue
        try:
            await _store_file(db, actor, conversation.id, message.id, source, source_name)
            existing.add(source_name)
        except OSError:
            # 成果捕获失败不能把已完成的模型回复改成失败；时间线仍保留原始工具记录。
            continue


async def create_text_artifact(db: AsyncSession, actor: Actor, conversation_id: str, message_id: str | None, filename: str, content: str) -> dict:
    if not actor.can("agent.chat", "edit"):
        raise AppError("forbidden", "当前角色无权保存 AI 成果", 403)
    conversation = await db.get(AgentConversation, conversation_id)
    if conversation is None or conversation.user_id != actor.user_id:
        raise AppError("not_found", "会话不存在", 404)
    if message_id:
        message = await db.get(AgentMessage, message_id)
        if message is None or message.conversation_id != conversation_id:
            raise AppError("not_found", "成果所属消息不存在", 404)
    if len(content.encode("utf-8")) > 5 * 1024 * 1024:
        raise AppError("file_too_large", "文本成果不能超过 5MB", 413)
    name = Path(filename).name[:300]
    if Path(name).suffix.lower() not in (".html", ".htm", ".md", ".txt"):
        raise AppError("validation_error", "文本成果仅支持 HTML、Markdown 和 TXT", 422)
    directory = _artifact_root() / "staging"
    directory.mkdir(parents=True, exist_ok=True)
    from uuid import uuid4

    source = directory / f"{uuid4().hex}{Path(name).suffix.lower()}"
    source.write_text(content, encoding="utf-8")
    try:
        row = await _store_file(db, actor, conversation_id, message_id, source, name)
        row.original_name = name
        row.content_type = mimetypes.guess_type(name)[0] or "text/plain"
        target = Path(row.stored_path)
        final_path = target.with_name(name)
        if final_path != target:
            target.replace(final_path)
            row.stored_path = str(final_path)
        await db.commit()
        await db.refresh(row)
        return _out(row, actor)
    finally:
        source.unlink(missing_ok=True)


async def list_artifacts(db: AsyncSession, actor: Actor, conversation_id: str = "") -> dict:
    if not actor.can("agent.chat", "read"):
        raise AppError("forbidden", "当前角色无权查看 AI 成果", 403)
    stmt = select(AgentArtifact).where(AgentArtifact.user_id == actor.user_id).order_by(AgentArtifact.created_at.desc()).limit(200)
    if conversation_id:
        conversation = await db.get(AgentConversation, conversation_id)
        if conversation is None or conversation.user_id != actor.user_id:
            raise AppError("not_found", "会话不存在", 404)
        stmt = stmt.where(AgentArtifact.conversation_id == conversation_id)
    rows = (await db.execute(stmt)).scalars().all()
    return {"items": [_out(row, actor) for row in rows]}


async def get_artifact_file(db: AsyncSession, actor: Actor, artifact_id: str) -> tuple[Path, AgentArtifact]:
    row = await db.get(AgentArtifact, artifact_id)
    if row is None or row.user_id != actor.user_id:
        raise AppError("not_found", "成果文件不存在", 404)
    path = Path(row.stored_path).resolve()
    root = _artifact_root()
    if root not in path.parents or not path.is_file():
        raise AppError("not_found", "成果文件不可用", 404)
    return path, row


async def delete_artifact(db: AsyncSession, actor: Actor, artifact_id: str) -> dict:
    if not actor.can("agent.chat", "edit"):
        raise AppError("forbidden", "当前角色无权删除 AI 成果", 403)
    row = await db.get(AgentArtifact, artifact_id)
    if row is None or row.user_id != actor.user_id:
        raise AppError("not_found", "成果文件不存在", 404)
    path = Path(row.stored_path).resolve()
    await record_audit(db, actor, "agent.artifact.delete", "agent_artifact", row.id, row.original_name, before={"conversation_id": row.conversation_id, "size": row.size})
    await db.delete(row)
    await db.commit()
    if _artifact_root() in path.parents:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass
    return {"deleted": True}
