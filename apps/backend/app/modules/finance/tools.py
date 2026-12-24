from __future__ import annotations

from app.core.actor import Actor
from app.core.db import session_scope
from app.core.tools import ToolSpec
from app.modules.finance import service
from app.modules.finance.schemas import VoucherCreate, VoucherLineCreate


async def _accounts(actor: Actor, _args: dict) -> dict:
    async with session_scope() as db:
        return await service.list_accounts(db, actor)


async def _vouchers(actor: Actor, args: dict) -> dict:
    async with session_scope() as db:
        return await service.list_vouchers(db, actor, status=str(args.get("status") or ""))


async def _trial_balance(actor: Actor, args: dict) -> dict:
    async with session_scope() as db:
        return await service.trial_balance(
            db, actor, start=str(args.get("start") or ""), end=str(args.get("end") or "")
        )


async def _create_voucher(actor: Actor, args: dict) -> dict:
    async with session_scope() as db:
        lines = [
            VoucherLineCreate(
                account_code=str(line.get("account_code") or ""),
                summary=str(line.get("summary") or ""),
                debit=float(line.get("debit") or 0),
                credit=float(line.get("credit") or 0),
            )
            for line in (args.get("lines") or [])
        ]
        return await service.create_voucher(
            db,
            actor,
            VoucherCreate(
                voucher_date=str(args.get("voucher_date") or ""),
                summary=str(args.get("summary") or ""),
                lines=lines,
            ),
        )


TOOLS = (
    ToolSpec(
        name="finance_list_accounts",
        title="查询会计科目",
        description="列出现有会计科目（编码、名称、类别、余额方向）。",
        permission="finance.vouchers",
        approval="auto",
        risk="low",
        handler=_accounts,
    ),
    ToolSpec(
        name="finance_list_vouchers",
        title="查询记账凭证",
        description="按状态列出记账凭证及分录。",
        permission="finance.vouchers",
        approval="auto",
        risk="low",
        parameters={
            "type": "object",
            "properties": {"status": {"type": "string", "description": "draft 或 posted"}},
        },
        handler=_vouchers,
    ),
    ToolSpec(
        name="finance_trial_balance",
        title="科目余额表",
        description="查询已过账凭证的科目发生额与余额（试算平衡表）。",
        permission="finance.reports",
        approval="auto",
        risk="low",
        parameters={
            "type": "object",
            "properties": {"start": {"type": "string"}, "end": {"type": "string"}},
        },
        handler=_trial_balance,
    ),
    ToolSpec(
        name="finance_create_voucher",
        title="创建记账凭证草稿",
        description="创建一张借贷平衡的记账凭证草稿（需审批后生效）。",
        permission="finance.vouchers",
        approval="approve",
        risk="high",
        parameters={
            "type": "object",
            "properties": {
                "voucher_date": {"type": "string", "description": "YYYY-MM-DD"},
                "summary": {"type": "string"},
                "lines": {
                    "type": "array",
                    "description": "分录：[{account_code, summary, debit, credit}]",
                },
            },
            "required": ["voucher_date", "lines"],
        },
        handler=_create_voucher,
    ),
)
