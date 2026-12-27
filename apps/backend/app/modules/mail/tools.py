"""DSH 个人邮件只读工具；写操作通过 workspace_mutate 统一审批。"""
from __future__ import annotations

from app.core.actor import Actor
from app.core.db import session_scope
from app.core.tools import ToolSpec
from app.modules.mail import service


async def _accounts(actor: Actor, _args: dict) -> dict:
    async with session_scope() as db:
        return await service.list_accounts(db, actor)


async def _folders(actor: Actor, args: dict) -> dict:
    async with session_scope() as db:
        return await service.list_folders(db, actor, str(args.get("account_id") or ""))


async def _search(actor: Actor, args: dict) -> dict:
    async with session_scope() as db:
        return await service.list_messages(
            db, actor, account_id=str(args.get("account_id") or ""), folder_id=str(args.get("folder_id") or ""),
            q=str(args.get("q") or ""), unread=bool(args.get("unread")), starred=bool(args.get("starred")),
            limit=min(max(int(args.get("limit") or 20), 1), 50), model_egress=str(args.get("_model_egress") or "local"),
        )


async def _get(actor: Actor, args: dict) -> dict:
    async with session_scope() as db:
        return await service.get_message(db, actor, str(args.get("message_id") or ""), model_egress=str(args.get("_model_egress") or "local"))


TOOLS = (
    ToolSpec(
        name="mail_list_accounts", title="查询本人邮件账号", description="列出当前用户的邮件账号和同步状态，不返回密码或令牌。",
        permission="mail.personal", approval="auto", risk="low", module="mail", operation="read", handler=_accounts,
    ),
    ToolSpec(
        name="mail_list_folders", title="查询邮件文件夹", description="查询指定个人邮件账号的多层级文件夹与未读数量。",
        permission="mail.personal", approval="auto", risk="low", module="mail", operation="read",
        parameters={"type": "object", "properties": {"account_id": {"type": "string"}}, "required": ["account_id"]}, handler=_folders,
    ),
    ToolSpec(
        name="mail_search", title="检索个人邮件", description="按账号、文件夹、关键词、未读或星标查询本地邮件摘要；外部模型只能看到单独授权邮件。",
        permission="mail.personal", approval="auto", risk="low", module="mail", operation="read",
        parameters={"type": "object", "properties": {"account_id": {"type": "string"}, "folder_id": {"type": "string"}, "q": {"type": "string"}, "unread": {"type": "boolean"}, "starred": {"type": "boolean"}, "limit": {"type": "integer", "default": 20}}}, handler=_search,
    ),
    ToolSpec(
        name="mail_get_message", title="读取一封个人邮件", description="读取本人邮件正文、地址、时间和附件元数据；外部模型需要该邮件单独出境授权。",
        permission="mail.personal", approval="auto", risk="low", module="mail", operation="read",
        parameters={"type": "object", "properties": {"message_id": {"type": "string"}}, "required": ["message_id"]}, handler=_get,
    ),
)
