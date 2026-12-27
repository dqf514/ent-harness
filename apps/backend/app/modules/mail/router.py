from __future__ import annotations

import jwt
from fastapi import APIRouter, Depends, File, Query, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.actor import Actor
from app.core.db import get_db
from app.core.errors import AppError
from app.core.security import FILE_TOKEN_AUDIENCE, decode_access_token
from app.modules.iam.deps import get_actor
from app.modules.iam.service import build_actor
from app.modules.mail import service
from app.modules.mail.schemas import DraftCreate, DraftUpdate, ExchangeDeviceCode, FolderCreate, FolderUpdate, MailAccountCreate, MailAccountUpdate, MessageAction, MessageEgress, MessageMove, RuleCreate, RuleUpdate

router = APIRouter(prefix="/mail", tags=["mail"])


@router.get("/accounts")
async def accounts(actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.list_accounts(db, actor)


@router.post("/accounts")
async def create_account(payload: MailAccountCreate, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.create_account(db, actor, payload)


@router.get("/accounts/{account_id}")
async def get_account(account_id: str, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return service._account_out(await service._account(db, actor, account_id))


@router.patch("/accounts/{account_id}")
async def update_account(account_id: str, payload: MailAccountUpdate, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.update_account(db, actor, account_id, payload)


@router.delete("/accounts/{account_id}")
async def delete_account(account_id: str, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.delete_account(db, actor, account_id)


@router.post("/accounts/{account_id}/test")
async def test_account(account_id: str, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.test_account(db, actor, account_id)


@router.post("/accounts/{account_id}/exchange/device-code")
async def exchange_device_start(account_id: str, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.exchange_device_start(db, actor, account_id)


@router.post("/accounts/{account_id}/exchange/complete")
async def exchange_device_complete(account_id: str, payload: ExchangeDeviceCode, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.exchange_device_complete(db, actor, account_id, payload.device_code)


@router.post("/accounts/{account_id}/sync")
async def start_sync(account_id: str, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.start_sync(db, actor, account_id)


@router.get("/accounts/{account_id}/folders")
async def folders(account_id: str, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.list_folders(db, actor, account_id)


@router.post("/accounts/{account_id}/folders")
async def create_folder(account_id: str, payload: FolderCreate, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.create_folder(db, actor, account_id, payload)


@router.patch("/folders/{folder_id}")
async def update_folder(folder_id: str, payload: FolderUpdate, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.update_folder(db, actor, folder_id, payload)


@router.delete("/folders/{folder_id}")
async def delete_folder(folder_id: str, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.delete_folder(db, actor, folder_id)


@router.get("/messages")
async def messages(
    account_id: str = "", folder_id: str = "", q: str = "", unread: bool = False, starred: bool = False,
    limit: int = Query(default=50, ge=1, le=100), offset: int = Query(default=0, ge=0),
    actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db),
) -> dict:
    return await service.list_messages(db, actor, account_id=account_id, folder_id=folder_id, q=q, unread=unread, starred=starred, limit=limit, offset=offset)


@router.get("/messages/{message_id}")
async def get_message(message_id: str, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.get_message(db, actor, message_id)


@router.post("/messages/{message_id}/mark")
async def mark_message(message_id: str, payload: MessageAction, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.mark_message(db, actor, message_id, payload)


@router.post("/messages/{message_id}/egress")
async def set_message_egress(message_id: str, payload: MessageEgress, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.set_message_egress(db, actor, message_id, payload.allow_external_model)


@router.post("/messages/{message_id}/move")
async def move_message(message_id: str, payload: MessageMove, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.move_message(db, actor, message_id, payload.folder_id)


@router.delete("/messages/{message_id}")
async def delete_message(message_id: str, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.delete_message(db, actor, message_id)


@router.post("/drafts")
async def create_draft(payload: DraftCreate, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.create_draft(db, actor, payload)


@router.patch("/drafts/{message_id}")
async def update_draft(message_id: str, payload: DraftUpdate, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.update_draft(db, actor, message_id, payload)


@router.post("/drafts/{message_id}/send")
async def send_draft(message_id: str, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.send_draft(db, actor, message_id)


@router.post("/messages/{message_id}/attachments")
async def add_attachments(message_id: str, files: list[UploadFile] = File(...), actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.add_attachments(db, actor, message_id, files)


@router.delete("/attachments/{attachment_id}")
async def delete_attachment(attachment_id: str, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.delete_attachment(db, actor, attachment_id)


@router.get("/attachments/{attachment_id}/file")
async def get_attachment_file(attachment_id: str, t: str = Query(default=""), db: AsyncSession = Depends(get_db)) -> FileResponse:
    if not t:
        raise AppError("unauthorized", "缺少邮件附件访问令牌", 401)
    try:
        payload = decode_access_token(t, audience=FILE_TOKEN_AUDIENCE)
    except jwt.PyJWTError as exc:
        raise AppError("unauthorized", "邮件附件令牌无效或已过期", 401) from exc
    actor = await build_actor(db, payload["sub"])
    if actor is None or int(payload.get("sv", 0)) != actor.session_version:
        raise AppError("unauthorized", "邮件附件访问者不存在或令牌已失效", 401)
    path, row = await service.get_attachment_file(db, actor, attachment_id)
    return FileResponse(path, media_type=row.content_type, filename=row.original_name, content_disposition_type="inline")


@router.get("/accounts/{account_id}/rules")
async def rules(account_id: str, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.list_rules(db, actor, account_id)


@router.post("/rules")
async def create_rule(payload: RuleCreate, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.create_rule(db, actor, payload)


@router.patch("/rules/{rule_id}")
async def update_rule(rule_id: str, payload: RuleUpdate, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.update_rule(db, actor, rule_id, payload)


@router.delete("/rules/{rule_id}")
async def delete_rule(rule_id: str, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.delete_rule(db, actor, rule_id)


@router.post("/accounts/{account_id}/rules/apply")
async def apply_rules(account_id: str, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.apply_rules_now(db, actor, account_id)
