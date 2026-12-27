from __future__ import annotations

from app.core.actor import Actor
from app.core.db import session_scope
from app.core.tools import ToolSpec
from app.modules.sales import service
from app.modules.sales.schemas import ContractCreate, InvoiceCreate, ReceiptCreate


async def _contracts(actor: Actor, args: dict) -> dict:
    async with session_scope() as db:
        return await service.list_contracts(db, actor, status=str(args.get("status") or ""), customer_id=str(args.get("customer_id") or ""))


async def _invoices(actor: Actor, args: dict) -> dict:
    async with session_scope() as db:
        return await service.list_invoices(db, actor, overdue_only=bool(args.get("overdue_only")))


async def _summary(actor: Actor, _args: dict) -> dict:
    async with session_scope() as db:
        return await service.sales_summary(db, actor)


async def _create_contract(actor: Actor, args: dict) -> dict:
    async with session_scope() as db:
        return await service.create_contract(db, actor, ContractCreate(**args))


async def _create_invoice(actor: Actor, args: dict) -> dict:
    async with session_scope() as db:
        contract_id = str(args.pop("contract_id", ""))
        return await service.create_invoice(db, actor, contract_id, InvoiceCreate(**args))


async def _create_receipt(actor: Actor, args: dict) -> dict:
    async with session_scope() as db:
        contract_id = str(args.pop("contract_id", ""))
        return await service.create_receipt(db, actor, contract_id, ReceiptCreate(**args))


TOOLS = (
    ToolSpec(name="sales_list_contracts", title="查询销售合同", description="查询合同金额、执行状态、开票、收款和应收余额。", permission="sales.contracts", approval="auto", risk="low", parameters={"type": "object", "properties": {"status": {"type": "string"}, "customer_id": {"type": "string"}}}, handler=_contracts),
    ToolSpec(name="sales_list_invoices", title="查询发票与应收", description="查询发票、未收余额和逾期情况。", permission="sales.invoices", approval="auto", risk="low", parameters={"type": "object", "properties": {"overdue_only": {"type": "boolean"}}}, handler=_invoices),
    ToolSpec(name="sales_summary", title="销售经营摘要", description="汇总合同、开票、收款、应收及逾期金额。", permission="sales.contracts", approval="auto", risk="low", handler=_summary),
    ToolSpec(name="sales_create_contract", title="创建销售合同", description="创建销售合同草稿或提交审批（写操作需审批）。", permission="sales.contracts", approval="approve", risk="high", parameters=ContractCreate.model_json_schema(), handler=_create_contract),
    ToolSpec(name="sales_create_invoice", title="开具销售发票", description="在合同可开余额内开票并生成待审核凭证（写操作需审批）。", permission="sales.invoices", approval="approve", risk="high", parameters={"type": "object", "properties": {"contract_id": {"type": "string"}, **InvoiceCreate.model_json_schema().get("properties", {})}, "required": ["contract_id", *InvoiceCreate.model_json_schema().get("required", [])]}, handler=_create_invoice),
    ToolSpec(name="sales_create_receipt", title="登记并核销销售收款", description="按发票核销收款并生成出纳流水和待审核凭证（写操作需审批）。", permission="sales.receipts", approval="approve", risk="high", parameters={"type": "object", "properties": {"contract_id": {"type": "string"}, **ReceiptCreate.model_json_schema().get("properties", {})}, "required": ["contract_id", *ReceiptCreate.model_json_schema().get("required", [])]}, handler=_create_receipt),
)
