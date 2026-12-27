"""跨业务对象的多附件存储、授权与审计。"""
from __future__ import annotations

import asyncio
import mimetypes
from pathlib import Path

from fastapi import UploadFile
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.actor import Actor
from app.core.attachments import Attachment, AttachmentChunk
from app.core.config import settings
from app.core.document_parser import extract_document
from app.core.errors import AppError, Forbidden
from app.core.security import create_file_token
from app.modules.crm.models import Customer
from app.modules.datatable.models import DataRecord
from app.modules.finance.models import Voucher
from app.modules.finance.service import current_account_set
from app.modules.iam.models import User
from app.modules.inventory.models import Contract as InventoryContract, Material, Partner
from app.modules.meeting.models import Meeting, Recording
from app.modules.people.models import Employee, EmployeeContract
from app.modules.sales.models import SalesContract, SalesInvoice, SalesReceipt
from app.modules.workflow.models import WorkflowInstance, WorkflowTask

RESOURCE_TYPES = {
    "people_employee", "people_contract", "sales_contract", "sales_invoice", "sales_receipt",
    "finance_voucher", "workflow_instance", "crm_customer",
    "inventory_material", "inventory_partner", "inventory_contract", "data_record", "meeting", "meeting_recording",
    "agent_conversation",
}
MAX_FILE_BYTES = 25 * 1024 * 1024
MAX_FILES_PER_REQUEST = 10


def _permission_for(resource_type: str) -> str:
    return {
        "people_employee": "people.employees", "people_contract": "people.contracts",
        "sales_contract": "sales.contracts", "sales_invoice": "sales.invoices", "sales_receipts": "sales.receipts",
        "finance_voucher": "finance.vouchers", "workflow_instance": "workflow.self", "crm_customer": "crm.customer",
        "inventory_material": "inventory.materials", "inventory_partner": "inventory.partners", "inventory_contract": "inventory.contracts",
        "data_record": "data.records", "meeting": "meeting.join", "meeting_recording": "meeting.join",
        "agent_conversation": "agent.chat",
    }[resource_type]


async def _authorize(db: AsyncSession, actor: Actor, resource_type: str, resource_id: str, edit: bool) -> None:
    if resource_type not in RESOURCE_TYPES:
        raise AppError("validation_error", "不支持的附件资源类型", 422)
    permission = _permission_for(resource_type)
    if resource_type in ("meeting", "meeting_recording") and edit:
        permission = "meeting.manage"
    if not actor.can(permission, "edit" if edit else "read"):
        raise Forbidden(permission)
    if resource_type == "people_employee":
        exists = await db.get(Employee, resource_id)
    elif resource_type == "people_contract":
        exists = await db.get(EmployeeContract, resource_id)
    elif resource_type == "sales_contract":
        exists = await db.get(SalesContract, resource_id)
    elif resource_type == "sales_invoice":
        exists = await db.get(SalesInvoice, resource_id)
    elif resource_type == "sales_receipt":
        exists = await db.get(SalesReceipt, resource_id)
    elif resource_type == "finance_voucher":
        exists = await db.get(Voucher, resource_id)
        if exists:
            current = await current_account_set(db)
            if exists.account_set_id != (current.id if current else None):
                exists = None
    elif resource_type == "inventory_material":
        exists = await db.get(Material, resource_id)
    elif resource_type == "inventory_partner":
        exists = await db.get(Partner, resource_id)
    elif resource_type == "inventory_contract":
        exists = await db.get(InventoryContract, resource_id)
    elif resource_type == "data_record":
        exists = await db.get(DataRecord, resource_id)
    elif resource_type == "meeting":
        exists = await db.get(Meeting, resource_id)
    elif resource_type == "meeting_recording":
        exists = await db.get(Recording, resource_id)
    elif resource_type == "agent_conversation":
        from app.modules.agent.models import AgentConversation

        exists = await db.get(AgentConversation, resource_id)
        if exists and exists.user_id != actor.user_id:
            exists = None
    elif resource_type == "crm_customer":
        exists = await db.get(Customer, resource_id)
        if exists and not actor.is_system_admin and exists.is_private and exists.owner_id != actor.user_id and not actor.can("crm.customer", "owner"):
            exists = None
    else:
        instance = await db.get(WorkflowInstance, resource_id)
        exists = instance
        if instance and not actor.is_system_admin and not actor.can("workflow.monitor", "read"):
            related = instance.created_by == actor.user_id
            if not related:
                related = (await db.execute(select(WorkflowTask.id).where(WorkflowTask.instance_id == instance.id, WorkflowTask.assignee_id == actor.user_id))).first() is not None
            if not related:
                exists = None
    if exists is None:
        raise AppError("not_found", "附件所属业务对象不存在或无权访问", 404)


def _out(row: Attachment, actor: Actor) -> dict:
    from app.core.config import settings as config

    return {
        "id": row.id, "resource_type": row.resource_type, "resource_id": row.resource_id,
        "category": row.category, "description": row.description, "name": row.original_name,
        "content_type": row.content_type, "size": row.size, "uploaded_by": row.uploaded_by,
        "parse_status": row.parse_status, "parse_message": row.parse_message, "extraction_method": row.extraction_method,
        "visibility": row.visibility, "ai_index": row.ai_index, "allow_external_model": row.allow_external_model,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "url": f"{config.api_prefix}/attachments/file/{row.id}?t={create_file_token(actor.user_id, session_version=actor.session_version)}",
    }


async def list_attachments(db: AsyncSession, actor: Actor, resource_type: str, resource_id: str) -> dict:
    await _authorize(db, actor, resource_type, resource_id, False)
    rows = (await db.execute(select(Attachment).where(Attachment.resource_type == resource_type, Attachment.resource_id == resource_id).order_by(Attachment.created_at.desc()))).scalars().all()
    rows = [row for row in rows if row.visibility != "owner" or row.uploaded_by == actor.user_id]
    users = (await db.execute(select(User).where(User.id.in_({row.uploaded_by for row in rows})))).scalars().all() if rows else []
    names = {user.id: user.display_name for user in users}
    return {"items": [{**_out(row, actor), "uploaded_by_name": names.get(row.uploaded_by, "")} for row in rows]}


async def upload_attachments(
    db: AsyncSession,
    actor: Actor,
    resource_type: str,
    resource_id: str,
    files: list[UploadFile],
    category: str = "general",
    description: str = "",
    visibility: str = "resource",
    ai_index: bool = False,
    allow_external_model: bool = False,
) -> dict:
    await _authorize(db, actor, resource_type, resource_id, True)
    if visibility not in ("owner", "resource", "team"):
        raise AppError("validation_error", "附件可见范围无效", 422)
    if not files:
        raise AppError("validation_error", "请选择要上传的附件", 422)
    if len(files) > MAX_FILES_PER_REQUEST:
        raise AppError("validation_error", f"一次最多上传 {MAX_FILES_PER_REQUEST} 个附件", 422)
    root = Path(settings.upload_dir) / "attachments" / resource_type / resource_id
    root.mkdir(parents=True, exist_ok=True)
    items = []
    from app.modules.platform.audit import record_audit

    for file in files:
        raw = await file.read()
        if not raw:
            raise AppError("validation_error", f"附件 {file.filename or ''} 为空文件", 422)
        if len(raw) > MAX_FILE_BYTES:
            raise AppError("file_too_large", f"附件 {file.filename} 超过 25MB 限制", 413)
        original = Path(file.filename or "file").name[:300] or "file"
        suffix = Path(original).suffix[:16]
        from uuid import uuid4

        target = root / f"{uuid4().hex}{suffix}"
        target.write_bytes(raw)
        extracted = await asyncio.to_thread(extract_document, target, original)
        row = Attachment(
            resource_type=resource_type, resource_id=resource_id, category=category[:48] or "general",
            description=description[:2000], original_name=original, stored_path=str(target),
            content_type=file.content_type or mimetypes.guess_type(original)[0] or "application/octet-stream",
            text_content=extracted.text, parse_status=extracted.status,
            extraction_method=extracted.method, parse_message=extracted.message,
            visibility=visibility, ai_index=ai_index, allow_external_model=allow_external_model,
            size=len(raw), uploaded_by=actor.user_id,
        )
        db.add(row)
        await db.flush()
        if ai_index and extracted.text:
            from app.modules.kb.service import split_chunks

            for index, piece in enumerate(split_chunks(extracted.text)):
                db.add(AttachmentChunk(attachment_id=row.id, idx=index, content=piece))
        await record_audit(db, actor, "attachment.upload", resource_type, resource_id, original, after={"attachment_id": row.id, "size": row.size, "content_type": row.content_type, "category": row.category, "visibility": visibility, "ai_index": ai_index, "allow_external_model": allow_external_model, "parse_status": extracted.status})
        items.append(_out(row, actor))
    await db.commit()
    return {"items": items}


async def get_attachment_file(db: AsyncSession, actor: Actor, attachment_id: str) -> tuple[Path, Attachment]:
    row = await db.get(Attachment, attachment_id)
    if row is None:
        raise AppError("not_found", "附件不存在", 404)
    if row.visibility == "owner" and row.uploaded_by != actor.user_id:
        raise AppError("forbidden", "仅本人可见的附件不能访问", 403)
    await _authorize(db, actor, row.resource_type, row.resource_id, False)
    path = Path(row.stored_path).resolve()
    root = (Path(settings.upload_dir) / "attachments").resolve()
    if root not in path.parents or not path.is_file():
        raise AppError("not_found", "附件文件不存在", 404)
    return path, row


async def delete_attachment(db: AsyncSession, actor: Actor, attachment_id: str) -> dict:
    row = await db.get(Attachment, attachment_id)
    if row is None:
        raise AppError("not_found", "附件不存在", 404)
    if row.visibility == "owner" and row.uploaded_by != actor.user_id:
        raise AppError("forbidden", "仅本人可见的附件不能删除", 403)
    await _authorize(db, actor, row.resource_type, row.resource_id, True)
    if row.uploaded_by != actor.user_id and not actor.is_system_admin and not actor.can(_permission_for(row.resource_type), "owner"):
        raise AppError("forbidden", "只有上传者或资源管理者可以删除附件", 403)
    path = Path(row.stored_path)
    chunks = (await db.execute(select(AttachmentChunk).where(AttachmentChunk.attachment_id == row.id))).scalars().all()
    for chunk in chunks:
        await db.delete(chunk)
    await db.delete(row)
    from app.modules.platform.audit import record_audit

    await record_audit(db, actor, "attachment.delete", row.resource_type, row.resource_id, row.original_name, before={"attachment_id": row.id})
    await db.commit()
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass
    return {"deleted": True}


async def search_attachment_chunks(db: AsyncSession, actor: Actor, query: str, *, limit: int = 8, model_egress: str = "local") -> list[dict]:
    if not actor.can("kb.knowledge", "read"):
        raise Forbidden("kb.knowledge")
    keyword = query.strip()
    if not keyword:
        return []
    rows = (await db.execute(
        select(AttachmentChunk, Attachment)
        .join(Attachment, Attachment.id == AttachmentChunk.attachment_id)
        .where(Attachment.ai_index.is_(True), AttachmentChunk.content.ilike(f"%{keyword}%"))
        .order_by(Attachment.created_at.desc())
        .limit(100)
    )).all()
    items = []
    for chunk, attachment in rows:
        if attachment.visibility == "owner" and attachment.uploaded_by != actor.user_id:
            continue
        if model_egress == "external" and not attachment.allow_external_model:
            continue
        try:
            await _authorize(db, actor, attachment.resource_type, attachment.resource_id, False)
        except AppError:
            continue
        content = chunk.content
        position = content.lower().find(keyword.lower())
        start = max(0, position - 100) if position >= 0 else 0
        items.append({
            "chunk_id": chunk.id, "attachment_id": attachment.id,
            "document_id": attachment.id, "document_title": attachment.original_name,
            "resource_type": attachment.resource_type, "resource_id": attachment.resource_id,
            "kb_id": "attachments", "kb_name": "业务附件", "snippet": content[start:start + 360],
            "hits": content.lower().count(keyword.lower()),
            "visibility": attachment.visibility, "ai_index": True,
        })
        if len(items) >= limit:
            break
    return items
