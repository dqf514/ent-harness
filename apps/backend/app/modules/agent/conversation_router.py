from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.attachments import Attachment

import jwt
import logging

from app.core.actor import Actor
from app.core.db import get_db
from app.modules.agent import artifacts as artifact_service
from app.modules.agent import conversation_service
from app.modules.attachments import service as attachment_service
from app.core.errors import AppError
from app.core.security import FILE_TOKEN_AUDIENCE, decode_access_token
from app.modules.iam.deps import get_actor
from app.modules.iam.service import build_actor

router = APIRouter(prefix="/agent", tags=["agent-conversations"])
logger = logging.getLogger("ent.agent.knowledge")


class ConversationCreate(BaseModel):
    model_id: str = ""


class ConversationUpdate(BaseModel):
    title: str = Field(min_length=1, max_length=200)


class GrantsUpdate(BaseModel):
    grants: list[str] = Field(default_factory=list, max_length=50)


class TurnCreate(BaseModel):
    message: str = Field(default="", max_length=20_000)
    goals: list[str] = Field(default_factory=list)
    attachment_ids: list[str] = Field(default_factory=list, max_length=10)
    kb_document_ids: list[str] = Field(default_factory=list, max_length=8)
    model_id: str = ""


class FeedbackRequest(BaseModel):
    rating: int


class TextArtifactCreate(BaseModel):
    message_id: str | None = None
    filename: str = Field(min_length=1, max_length=300)
    content: str = Field(min_length=1, max_length=5_000_000)


@router.get("/conversations")
async def list_conversations(actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await conversation_service.list_conversations(db, actor)


@router.post("/conversations")
async def create_conversation(
    payload: ConversationCreate,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await conversation_service.create_conversation(db, actor, payload.model_id)


@router.get("/conversations/{conversation_id}")
async def get_conversation(conversation_id: str, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await conversation_service.get_conversation(db, actor, conversation_id)


@router.patch("/conversations/{conversation_id}")
async def rename_conversation(
    conversation_id: str,
    payload: ConversationUpdate,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await conversation_service.rename_conversation(db, actor, conversation_id, payload.title)


@router.put("/conversations/{conversation_id}/grants")
async def update_grants(
    conversation_id: str,
    payload: GrantsUpdate,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await conversation_service.update_grants(db, actor, conversation_id, payload.grants)


@router.delete("/conversations/{conversation_id}")
async def delete_conversation(conversation_id: str, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await conversation_service.delete_conversation(db, actor, conversation_id)


@router.post("/conversations/{conversation_id}/turns")
async def start_turn(
    conversation_id: str,
    payload: TurnCreate,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await conversation_service.start_turn(db, actor, conversation_id, payload.model_dump())


@router.post("/conversations/{conversation_id}/stop")
async def stop_turn(conversation_id: str, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await conversation_service.stop_turn(db, actor, conversation_id)


@router.post("/conversations/{conversation_id}/attachments")
async def upload_conversation_attachments(
    conversation_id: str,
    files: list[UploadFile] = File(...),
    allow_external_model: bool = Form(default=False),
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    result = await attachment_service.upload_attachments(
        db, actor, "agent_conversation", conversation_id, files,
        category="ai_conversation", visibility="owner", ai_index=False,
        allow_external_model=allow_external_model,
    )
    conversation = await conversation_service._owned_conversation(db, actor, conversation_id)
    rows = (
        await db.execute(select(Attachment).where(Attachment.id.in_([item["id"] for item in result["items"]])))
    ).scalars().all()
    from app.modules.kb.chat_ingest import ingest_agent_attachment

    by_id = {row.id: row for row in rows}
    for item in result["items"]:
        try:
            item["knowledge_document_id"] = await ingest_agent_attachment(db, actor, by_id[item["id"]], conversation.title)
        except Exception:  # noqa: BLE001 — 入库失败不影响原附件与聊天发送
            logger.exception("聊天附件自动入库失败（attachment=%s）", item["id"])
            item["knowledge_error"] = "文档已上传，但自动加入来自消息知识库失败"
    return result


@router.post("/conversations/{conversation_id}/artifacts")
async def create_text_artifact(
    conversation_id: str,
    payload: TextArtifactCreate,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await artifact_service.create_text_artifact(db, actor, conversation_id, payload.message_id, payload.filename, payload.content)


@router.get("/artifacts")
async def list_artifacts(
    conversation_id: str = Query(default=""),
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await artifact_service.list_artifacts(db, actor, conversation_id)


@router.get("/artifacts/{artifact_id}/file")
async def get_artifact_file(artifact_id: str, t: str = Query(default=""), db: AsyncSession = Depends(get_db)) -> FileResponse:
    if not t:
        raise AppError("unauthorized", "缺少成果访问令牌", 401)
    try:
        payload = decode_access_token(t, audience=FILE_TOKEN_AUDIENCE)
    except jwt.PyJWTError as exc:
        raise AppError("unauthorized", "成果令牌无效或已过期", 401) from exc
    actor = await build_actor(db, payload["sub"])
    if actor is None or int(payload.get("sv", 0)) != actor.session_version:
        raise AppError("unauthorized", "成果访问者不存在或令牌已失效", 401)
    path, row = await artifact_service.get_artifact_file(db, actor, artifact_id)
    return FileResponse(path, media_type=row.content_type, filename=row.original_name, content_disposition_type="inline")


@router.delete("/artifacts/{artifact_id}")
async def delete_artifact(artifact_id: str, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await artifact_service.delete_artifact(db, actor, artifact_id)


@router.post("/messages/{message_id}/feedback")
async def set_message_feedback(
    message_id: str,
    payload: FeedbackRequest,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await conversation_service.set_feedback(db, actor, message_id, payload.rating)
