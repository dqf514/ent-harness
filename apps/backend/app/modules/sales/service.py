from __future__ import annotations

from datetime import date
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.actor import Actor
from app.core.attachments import Attachment
from app.core.errors import AppError, Forbidden
from app.core.time import business_today
from app.core.utils import utcnow
from app.modules.crm.models import Customer, CustomerContact, Opportunity
from app.modules.finance.models import Account, CashTransaction, Voucher
from app.modules.finance.schemas import CashTransactionCreate, VoucherCreate, VoucherLineCreate
from app.modules.finance.service import create_business_voucher, record_business_cash
from app.modules.sales.models import ContractMilestone, ReceiptAllocation, SalesContract, SalesInvoice, SalesReceipt
from app.modules.sales.schemas import ContractCreate, ContractUpdate, InvoiceCreate, MilestoneComplete, MilestoneCreate, MilestoneUpdate, ReasonAction, ReceiptCreate


def _require(actor: Actor, permission: str, level: str = "read") -> None:
    if not actor.can(permission, level):
        raise Forbidden(permission)


def _money(value) -> Decimal:
    return Decimal(str(value or 0)).quantize(Decimal("0.01"))


def _date(value: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise AppError("validation_error", "日期必须为有效的 YYYY-MM-DD", 422) from exc


def _can_view_customer(actor: Actor, customer: Customer) -> bool:
    return actor.is_system_admin or customer.owner_id == actor.user_id or not customer.is_private or actor.can("sales.contracts", "owner")


async def _customer(db: AsyncSession, actor: Actor, customer_id: str) -> Customer:
    customer = await db.get(Customer, customer_id)
    if customer is None:
        raise AppError("not_found", "客户不存在", 404)
    if not _can_view_customer(actor, customer):
        raise AppError("forbidden", "无权访问该客户", 403)
    return customer


async def _contract(db: AsyncSession, actor: Actor, contract_id: str) -> SalesContract:
    row = await db.get(SalesContract, contract_id)
    if row is None:
        raise AppError("not_found", "销售合同不存在", 404)
    await _customer(db, actor, row.customer_id)
    return row


async def _invoice_received(db: AsyncSession, invoice_id: str) -> Decimal:
    value = (await db.execute(
        select(func.coalesce(func.sum(ReceiptAllocation.amount), 0))
        .join(SalesReceipt, SalesReceipt.id == ReceiptAllocation.receipt_id)
        .where(ReceiptAllocation.invoice_id == invoice_id, SalesReceipt.status == "confirmed")
    )).scalar_one()
    return _money(value)


async def _contract_totals(db: AsyncSession, contract_id: str) -> dict[str, Decimal]:
    invoiced = _money((await db.execute(select(func.coalesce(func.sum(SalesInvoice.amount), 0)).where(SalesInvoice.contract_id == contract_id, SalesInvoice.status == "issued"))).scalar_one())
    received = _money((await db.execute(
        select(func.coalesce(func.sum(ReceiptAllocation.amount), 0))
        .join(SalesReceipt, SalesReceipt.id == ReceiptAllocation.receipt_id)
        .join(SalesInvoice, SalesInvoice.id == ReceiptAllocation.invoice_id)
        .where(SalesInvoice.contract_id == contract_id, SalesReceipt.status == "confirmed")
    )).scalar_one())
    return {"invoiced": invoiced, "received": received, "receivable": invoiced - received}


def _contract_out(row: SalesContract, totals: dict[str, Decimal]) -> dict:
    return {
        "id": row.id, "contract_no": row.contract_no, "customer_id": row.customer_id,
        "contact_id": row.contact_id, "contact_name_snapshot": row.contact_name_snapshot,
        "opportunity_id": row.opportunity_id, "title": row.title, "amount": float(row.amount),
        "currency": row.currency, "status": row.status, "sign_date": row.sign_date,
        "start_date": row.start_date, "end_date": row.end_date, "terms": row.terms,
        "owner_id": row.owner_id, "created_by": row.created_by, "approved_by": row.approved_by,
        "approved_at": row.approved_at.isoformat() if row.approved_at else None,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        **{key: float(value) for key, value in totals.items()},
    }


def _invoice_out(row: SalesInvoice, received: Decimal, today: date | None = None) -> dict:
    today = today or date.today()
    return {
        "id": row.id, "invoice_no": row.invoice_no, "contract_id": row.contract_id,
        "customer_id": row.customer_id, "invoice_type": row.invoice_type, "amount": float(row.amount),
        "tax_amount": float(row.tax_amount), "invoice_date": row.invoice_date, "due_date": row.due_date,
        "buyer_tax_no": row.buyer_tax_no, "status": row.status, "voucher_id": row.voucher_id,
        "void_reason": row.void_reason, "created_by": row.created_by,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "received": float(received), "outstanding": float(_money(row.amount) - received),
        "overdue": row.status == "issued" and _date(row.due_date) < today and _money(row.amount) > received,
    }


def _milestone_out(row: ContractMilestone, today: date | None = None) -> dict:
    today = today or date.today()
    return {
        "id": row.id, "contract_id": row.contract_id, "title": row.title, "due_date": row.due_date,
        "amount": float(row.amount), "status": row.status, "owner_id": row.owner_id,
        "evidence": row.evidence, "sort_order": row.sort_order, "completed_by": row.completed_by,
        "completed_at": row.completed_at.isoformat() if row.completed_at else None,
        "overdue": row.status != "completed" and _date(row.due_date) < today,
    }


async def list_contracts(db: AsyncSession, actor: Actor, *, status: str = "", customer_id: str = "") -> dict:
    _require(actor, "sales.contracts")
    stmt = select(SalesContract)
    if status:
        stmt = stmt.where(SalesContract.status == status)
    if customer_id:
        stmt = stmt.where(SalesContract.customer_id == customer_id)
    rows = (await db.execute(stmt.order_by(SalesContract.created_at.desc()).limit(500))).scalars().all()
    items = []
    for row in rows:
        try:
            await _customer(db, actor, row.customer_id)
        except AppError:
            continue
        items.append(_contract_out(row, await _contract_totals(db, row.id)))
    return {"items": items}


async def get_contract(db: AsyncSession, actor: Actor, contract_id: str) -> dict:
    _require(actor, "sales.contracts")
    row = await _contract(db, actor, contract_id)
    milestones = (await db.execute(select(ContractMilestone).where(ContractMilestone.contract_id == row.id).order_by(ContractMilestone.sort_order, ContractMilestone.due_date))).scalars().all()
    invoices = (await db.execute(select(SalesInvoice).where(SalesInvoice.contract_id == row.id).order_by(SalesInvoice.invoice_date.desc()))).scalars().all()
    receipts = (await db.execute(select(SalesReceipt).where(SalesReceipt.contract_id == row.id).order_by(SalesReceipt.receipt_date.desc()))).scalars().all()
    today = await business_today(db)
    return {
        "contract": _contract_out(row, await _contract_totals(db, row.id)),
        "milestones": [_milestone_out(item, today) for item in milestones],
        "invoices": [_invoice_out(item, await _invoice_received(db, item.id), today) for item in invoices],
        "receipts": [await _receipt_out(db, item) for item in receipts],
    }


async def _contract_contact(db: AsyncSession, customer_id: str, contact_id: str | None) -> CustomerContact | None:
    if not contact_id:
        return None
    contact = await db.get(CustomerContact, contact_id)
    if contact is None or contact.customer_id != customer_id or not contact.is_active:
        raise AppError("invalid_contact", "只能选择当前客户的启用联系人", 422)
    return contact


async def create_contract(db: AsyncSession, actor: Actor, payload: ContractCreate) -> dict:
    _require(actor, "sales.contracts", "edit")
    customer = await _customer(db, actor, payload.customer_id)
    if _date(payload.start_date) > _date(payload.end_date):
        raise AppError("validation_error", "合同开始日期不能晚于结束日期", 422)
    if payload.sign_date:
        _date(payload.sign_date)
    if payload.opportunity_id:
        opportunity = await db.get(Opportunity, payload.opportunity_id)
        if opportunity is None or opportunity.customer_id != customer.id:
            raise AppError("opportunity_mismatch", "商机不存在或不属于该客户", 422)
    if (await db.execute(select(SalesContract).where(SalesContract.contract_no == payload.contract_no))).scalar_one_or_none():
        raise AppError("contract_exists", "合同编号已存在", 409)
    amount = _money(payload.amount)
    if amount <= 0:
        raise AppError("validation_error", "合同金额必须大于 0", 422)
    contact = await _contract_contact(db, customer.id, payload.contact_id)
    row = SalesContract(
        contract_no=payload.contract_no.strip(), customer_id=customer.id, opportunity_id=payload.opportunity_id,
        contact_id=contact.id if contact else None, contact_name_snapshot=contact.name if contact else "",
        title=payload.title.strip(), amount=amount, currency=payload.currency.upper(),
        status="pending" if payload.submit else "draft", sign_date=payload.sign_date,
        start_date=payload.start_date, end_date=payload.end_date, terms=payload.terms,
        owner_id=actor.user_id, created_by=actor.user_id,
    )
    db.add(row)
    await db.flush()
    from app.modules.platform.audit import record_audit

    await record_audit(db, actor, "sales.contract.create", "sales_contract", row.id, row.contract_no, after={"amount": float(amount), "status": row.status, "customer_id": customer.id})
    await db.commit()
    return await get_contract(db, actor, row.id)


async def update_contract(db: AsyncSession, actor: Actor, contract_id: str, payload: ContractUpdate) -> dict:
    _require(actor, "sales.contracts", "edit")
    row = await _contract(db, actor, contract_id)
    if row.status != "draft":
        raise AppError("contract_not_draft", "只有草稿合同可以直接编辑；待审批合同请先撤回", 409)
    if row.created_by != actor.user_id and not actor.can("sales.contracts", "owner"):
        raise AppError("forbidden", "只能编辑本人创建的草稿合同", 403)
    data = payload.model_dump(exclude_unset=True)
    values = {**_contract_out(row, {"invoiced": Decimal(0), "received": Decimal(0), "receivable": Decimal(0)}), **data}
    customer = await _customer(db, actor, values["customer_id"])
    if _date(values["start_date"]) > _date(values["end_date"]):
        raise AppError("validation_error", "合同开始日期不能晚于结束日期", 422)
    if values["sign_date"]:
        _date(values["sign_date"])
    if values["opportunity_id"]:
        opportunity = await db.get(Opportunity, values["opportunity_id"])
        if opportunity is None or opportunity.customer_id != customer.id:
            raise AppError("opportunity_mismatch", "商机不存在或不属于该客户", 422)
    if "contract_no" in data and (await db.execute(select(SalesContract).where(SalesContract.contract_no == data["contract_no"], SalesContract.id != contract_id))).scalar_one_or_none():
        raise AppError("contract_exists", "合同编号已存在", 409)
    contact = await _contract_contact(db, customer.id, values["contact_id"])
    before = {"contract_no": row.contract_no, "customer_id": row.customer_id, "amount": float(row.amount)}
    for field in ("contract_no", "customer_id", "contact_id", "opportunity_id", "title", "sign_date", "start_date", "end_date", "terms"):
        if field in data:
            setattr(row, field, data[field].strip() if field in ("contract_no", "title") and isinstance(data[field], str) else data[field])
    row.contact_name_snapshot = contact.name if contact else ""
    if "amount" in data:
        row.amount = _money(data["amount"])
    if "currency" in data:
        row.currency = str(data["currency"]).upper()
    from app.modules.platform.audit import record_audit

    await record_audit(db, actor, "sales.contract.update", "sales_contract", row.id, row.contract_no, before=before, after={"contract_no": row.contract_no, "customer_id": row.customer_id, "amount": float(row.amount), "changed_fields": sorted(data)})
    await db.commit()
    return await get_contract(db, actor, row.id)


async def withdraw_contract(db: AsyncSession, actor: Actor, contract_id: str) -> dict:
    _require(actor, "sales.contracts", "edit")
    row = await _contract(db, actor, contract_id)
    if row.status != "pending":
        raise AppError("contract_not_pending", "只有待审批合同可以撤回", 409)
    if row.created_by != actor.user_id and not actor.can("sales.contracts", "owner"):
        raise AppError("forbidden", "只能撤回本人提交的合同", 403)
    row.status = "draft"
    from app.modules.platform.audit import record_audit

    await record_audit(db, actor, "sales.contract.withdraw", "sales_contract", row.id, row.contract_no, before={"status": "pending"}, after={"status": "draft"})
    await db.commit()
    return await get_contract(db, actor, row.id)


async def delete_contract(db: AsyncSession, actor: Actor, contract_id: str) -> dict:
    _require(actor, "sales.contracts", "edit")
    row = await _contract(db, actor, contract_id)
    if row.status != "draft":
        raise AppError("contract_not_draft", "只有草稿合同可以删除，其他状态请按审批、终止或完成流程处理", 409)
    if row.created_by != actor.user_id and not actor.can("sales.contracts", "owner"):
        raise AppError("forbidden", "只能删除本人创建的草稿合同", 403)
    for model, label in ((ContractMilestone, "执行里程碑"), (SalesInvoice, "发票"), (SalesReceipt, "收款")):
        if (await db.execute(select(model.id).where(model.contract_id == contract_id).limit(1))).first():
            raise AppError("contract_has_documents", f"合同仍有关联{label}，不能删除", 409)
    if (await db.execute(select(Voucher.id).where(Voucher.source_type == "sales_contract", Voucher.source_id == contract_id).limit(1))).first():
        raise AppError("contract_has_voucher", "合同已生成财务凭证，不能删除", 409)
    if (await db.execute(select(Attachment.id).where(Attachment.resource_type == "sales_contract", Attachment.resource_id == contract_id).limit(1))).first():
        raise AppError("contract_has_attachments", "合同仍有附件，请先移除附件后再删除", 409)
    from app.modules.platform.audit import record_audit

    await record_audit(db, actor, "sales.contract.delete", "sales_contract", row.id, row.contract_no, before={"customer_id": row.customer_id, "amount": float(row.amount), "status": row.status})
    await db.delete(row)
    await db.commit()
    return {"deleted": True}


async def submit_contract(db: AsyncSession, actor: Actor, contract_id: str) -> dict:
    _require(actor, "sales.contracts", "edit")
    row = await _contract(db, actor, contract_id)
    if row.status != "draft":
        raise AppError("contract_not_draft", "只有草稿合同可以提交审批", 400)
    if row.created_by != actor.user_id and not actor.can("sales.contracts", "owner"):
        raise AppError("forbidden", "只能提交本人创建的合同", 403)
    row.status = "pending"
    from app.modules.platform.audit import record_audit

    await record_audit(db, actor, "sales.contract.submit", "sales_contract", row.id, row.contract_no, after={"status": "pending"})
    await db.commit()
    return await get_contract(db, actor, row.id)


async def approve_contract(db: AsyncSession, actor: Actor, contract_id: str) -> dict:
    _require(actor, "sales.contracts", "owner")
    row = await _contract(db, actor, contract_id)
    if row.status != "pending":
        raise AppError("contract_not_pending", "只有待审批合同可以生效", 400)
    if row.created_by == actor.user_id:
        raise AppError("separation_of_duties", "合同制单与审批必须分离", 409)
    row.status = "active"
    row.approved_by = actor.user_id
    row.approved_at = utcnow()
    customer = await db.get(Customer, row.customer_id)
    if customer:
        customer.status = "active"
    if row.opportunity_id:
        opportunity = await db.get(Opportunity, row.opportunity_id)
        if opportunity:
            opportunity.stage = "won"
    from app.modules.platform.audit import record_audit

    await record_audit(db, actor, "sales.contract.approve", "sales_contract", row.id, row.contract_no, before={"status": "pending"}, after={"status": "active", "approved_by": actor.user_id})
    await db.commit()
    return await get_contract(db, actor, row.id)


async def add_milestone(db: AsyncSession, actor: Actor, contract_id: str, payload: MilestoneCreate) -> dict:
    _require(actor, "sales.contracts", "edit")
    contract = await _contract(db, actor, contract_id)
    if contract.status != "active":
        raise AppError("contract_not_active", "合同生效后才能维护执行计划", 400)
    _date(payload.due_date)
    amount = _money(payload.amount)
    existing = _money((await db.execute(select(func.coalesce(func.sum(ContractMilestone.amount), 0)).where(ContractMilestone.contract_id == contract.id))).scalar_one())
    if existing + amount > _money(contract.amount):
        raise AppError("milestone_exceeds_contract", "执行里程碑金额合计不能超过合同金额", 422)
    row = ContractMilestone(contract_id=contract.id, title=payload.title.strip(), due_date=payload.due_date, amount=amount, owner_id=payload.owner_id, sort_order=payload.sort_order)
    db.add(row)
    await db.flush()
    from app.modules.platform.audit import record_audit

    await record_audit(db, actor, "sales.milestone.create", "sales_milestone", row.id, row.title, after={"contract_id": contract.id, "due_date": row.due_date, "amount": float(amount)})
    await db.commit()
    return _milestone_out(row)


async def update_milestone(db: AsyncSession, actor: Actor, milestone_id: str, payload: MilestoneUpdate) -> dict:
    _require(actor, "sales.contracts", "edit")
    row = await db.get(ContractMilestone, milestone_id)
    if row is None:
        raise AppError("not_found", "执行里程碑不存在", 404)
    contract = await _contract(db, actor, row.contract_id)
    if contract.status != "active":
        raise AppError("contract_not_active", "只有执行中合同的待完成节点可以编辑", 409)
    if row.status == "completed":
        raise AppError("milestone_completed", "已完成节点包含验收证据，不能直接改写", 409)
    data = payload.model_dump(exclude_unset=True)
    if "due_date" in data:
        _date(data["due_date"])
    if "amount" in data:
        existing = _money((await db.execute(select(func.coalesce(func.sum(ContractMilestone.amount), 0)).where(ContractMilestone.contract_id == contract.id, ContractMilestone.id != row.id))).scalar_one())
        if existing + _money(data["amount"]) > _money(contract.amount):
            raise AppError("milestone_exceeds_contract", "执行里程碑金额合计不能超过合同金额", 422)
    before = {"title": row.title, "due_date": row.due_date, "amount": float(row.amount)}
    for field, value in data.items():
        setattr(row, field, _money(value) if field == "amount" else value.strip() if field == "title" and isinstance(value, str) else value)
    from app.modules.platform.audit import record_audit

    await record_audit(db, actor, "sales.milestone.update", "sales_milestone", row.id, row.title, before=before, after={"title": row.title, "due_date": row.due_date, "amount": float(row.amount), "changed_fields": sorted(data)})
    await db.commit()
    await db.refresh(row)
    return _milestone_out(row)


async def delete_milestone(db: AsyncSession, actor: Actor, milestone_id: str) -> dict:
    _require(actor, "sales.contracts", "edit")
    row = await db.get(ContractMilestone, milestone_id)
    if row is None:
        raise AppError("not_found", "执行里程碑不存在", 404)
    contract = await _contract(db, actor, row.contract_id)
    if contract.status != "active" or row.status == "completed":
        raise AppError("milestone_locked", "已完成节点或已结束合同的节点不能删除", 409)
    from app.modules.platform.audit import record_audit

    await record_audit(db, actor, "sales.milestone.delete", "sales_milestone", row.id, row.title, before={"contract_id": contract.id, "due_date": row.due_date, "amount": float(row.amount)})
    await db.delete(row)
    await db.commit()
    return {"deleted": True}


async def complete_milestone(db: AsyncSession, actor: Actor, milestone_id: str, payload: MilestoneComplete) -> dict:
    _require(actor, "sales.contracts", "edit")
    row = await db.get(ContractMilestone, milestone_id)
    if row is None:
        raise AppError("not_found", "执行里程碑不存在", 404)
    contract = await _contract(db, actor, row.contract_id)
    if contract.status != "active":
        raise AppError("contract_not_active", "合同不在执行状态", 400)
    if row.status == "completed":
        raise AppError("milestone_completed", "该里程碑已经完成", 400)
    row.status = "completed"
    row.evidence = payload.evidence.strip()
    row.completed_by = actor.user_id
    row.completed_at = utcnow()
    from app.modules.platform.audit import record_audit

    await record_audit(db, actor, "sales.milestone.complete", "sales_milestone", row.id, row.title, after={"evidence": row.evidence, "completed_by": actor.user_id})
    await db.commit()
    return _milestone_out(row)


async def _accounts_by_code(db: AsyncSession, *codes: str) -> dict[str, Account]:
    rows = (await db.execute(select(Account).where(Account.code.in_(codes), Account.is_active.is_(True)))).scalars().all()
    result = {row.code: row for row in rows}
    missing = set(codes) - set(result)
    if missing:
        raise AppError("configuration_error", f"缺少必要会计科目：{', '.join(sorted(missing))}", 503)
    return result


async def create_invoice(db: AsyncSession, actor: Actor, contract_id: str, payload: InvoiceCreate) -> dict:
    _require(actor, "sales.invoices", "edit")
    contract = await _contract(db, actor, contract_id)
    if contract.status != "active":
        raise AppError("contract_not_active", "只有执行中的合同可以开票", 400)
    if _date(payload.invoice_date) > _date(payload.due_date):
        raise AppError("validation_error", "发票到期日不能早于开票日", 422)
    if payload.invoice_type not in ("normal", "special", "receipt"):
        raise AppError("validation_error", "发票类型无效", 422)
    if (await db.execute(select(SalesInvoice).where(SalesInvoice.invoice_no == payload.invoice_no))).scalar_one_or_none():
        raise AppError("invoice_exists", "发票号码已存在", 409)
    amount, tax = _money(payload.amount), _money(payload.tax_amount)
    if amount <= 0 or tax < 0 or tax > amount:
        raise AppError("validation_error", "发票金额或税额无效", 422)
    totals = await _contract_totals(db, contract.id)
    if totals["invoiced"] + amount > _money(contract.amount):
        raise AppError("invoice_exceeds_contract", f"开票金额超过合同可开余额 {_money(contract.amount) - totals['invoiced']}", 422)
    row = SalesInvoice(
        invoice_no=payload.invoice_no.strip(), contract_id=contract.id, customer_id=contract.customer_id,
        invoice_type=payload.invoice_type, amount=amount, tax_amount=tax,
        invoice_date=payload.invoice_date, due_date=payload.due_date, buyer_tax_no=payload.buyer_tax_no,
        created_by=actor.user_id,
    )
    db.add(row)
    await db.flush()
    accounts = await _accounts_by_code(db, "1122", "6001", "2221")
    net = amount - tax
    lines = [VoucherLineCreate(account_id=accounts["1122"].id, summary=f"销售开票 {row.invoice_no}", debit=float(amount))]
    if net > 0:
        lines.append(VoucherLineCreate(account_id=accounts["6001"].id, summary=f"销售收入 {row.invoice_no}", credit=float(net)))
    if tax > 0:
        lines.append(VoucherLineCreate(account_id=accounts["2221"].id, summary=f"销项税额 {row.invoice_no}", credit=float(tax)))
    voucher = await create_business_voucher(db, actor, VoucherCreate(voucher_date=row.invoice_date, summary=f"销售开票 {contract.contract_no} / {row.invoice_no}", lines=lines), "sales_invoice", row.id)
    row.voucher_id = voucher.id
    from app.modules.platform.audit import record_audit

    await record_audit(db, actor, "sales.invoice.issue", "sales_invoice", row.id, row.invoice_no, after={"contract_id": contract.id, "amount": float(amount), "tax_amount": float(tax), "voucher_id": voucher.id})
    await db.commit()
    return _invoice_out(row, Decimal("0"))


async def void_invoice(db: AsyncSession, actor: Actor, invoice_id: str, payload: ReasonAction) -> dict:
    _require(actor, "sales.invoices", "owner")
    row = await db.get(SalesInvoice, invoice_id)
    if row is None:
        raise AppError("not_found", "发票不存在", 404)
    if row.status != "issued":
        raise AppError("invoice_not_issued", "该发票已作废", 400)
    if await _invoice_received(db, row.id) > 0:
        raise AppError("invoice_has_receipts", "已有收款核销的发票不能直接作废，请先冲销收款", 409)
    contract = await _contract(db, actor, row.contract_id)
    voucher = await db.get(Voucher, row.voucher_id) if row.voucher_id else None
    if voucher and voucher.status != "posted":
        voucher.status = "rejected"
        voucher.review_comment = f"发票作废：{payload.reason}"
    elif voucher:
        accounts = await _accounts_by_code(db, "1122", "6001", "2221")
        net = _money(row.amount) - _money(row.tax_amount)
        lines = []
        if net > 0:
            lines.append(VoucherLineCreate(account_id=accounts["6001"].id, summary=f"发票红冲 {row.invoice_no}", debit=float(net)))
        if _money(row.tax_amount) > 0:
            lines.append(VoucherLineCreate(account_id=accounts["2221"].id, summary=f"税额红冲 {row.invoice_no}", debit=float(row.tax_amount)))
        lines.append(VoucherLineCreate(account_id=accounts["1122"].id, summary=f"应收红冲 {row.invoice_no}", credit=float(row.amount)))
        await create_business_voucher(db, actor, VoucherCreate(voucher_date=payload.effective_date or (await business_today(db)).isoformat(), summary=f"发票红冲 {row.invoice_no}", lines=lines), "sales_invoice_void", row.id)
    row.status = "void"
    row.void_reason = payload.reason
    from app.modules.platform.audit import record_audit

    await record_audit(db, actor, "sales.invoice.void", "sales_invoice", row.id, row.invoice_no, before={"status": "issued"}, after={"status": "void", "reason": payload.reason, "contract_id": contract.id})
    await db.commit()
    return _invoice_out(row, Decimal("0"))


async def _receipt_out(db: AsyncSession, row: SalesReceipt) -> dict:
    allocations = (await db.execute(select(ReceiptAllocation).where(ReceiptAllocation.receipt_id == row.id))).scalars().all()
    return {
        "id": row.id, "receipt_no": row.receipt_no, "contract_id": row.contract_id,
        "customer_id": row.customer_id, "cash_account_id": row.cash_account_id,
        "amount": float(row.amount), "receipt_date": row.receipt_date, "method": row.method,
        "reference_no": row.reference_no, "status": row.status, "voucher_id": row.voucher_id,
        "reversal_reason": row.reversal_reason, "created_by": row.created_by,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "allocations": [{"invoice_id": item.invoice_id, "amount": float(item.amount)} for item in allocations],
    }


async def create_receipt(db: AsyncSession, actor: Actor, contract_id: str, payload: ReceiptCreate) -> dict:
    _require(actor, "sales.receipts", "edit")
    contract = await _contract(db, actor, contract_id)
    if contract.status != "active":
        raise AppError("contract_not_active", "只有执行中的合同可以登记收款", 400)
    _date(payload.receipt_date)
    if (await db.execute(select(SalesReceipt).where(SalesReceipt.receipt_no == payload.receipt_no))).scalar_one_or_none():
        raise AppError("receipt_exists", "收款单号已存在", 409)
    amount = _money(payload.amount)
    allocated = sum((_money(item.amount) for item in payload.allocations), Decimal("0"))
    if amount <= 0 or allocated != amount:
        raise AppError("allocation_mismatch", "收款金额必须等于发票核销金额合计", 422)
    invoice_ids = [item.invoice_id for item in payload.allocations]
    if len(invoice_ids) != len(set(invoice_ids)):
        raise AppError("duplicate_allocation", "同一发票不能在一张收款单中重复核销", 422)
    for allocation in payload.allocations:
        invoice = await db.get(SalesInvoice, allocation.invoice_id)
        if invoice is None or invoice.contract_id != contract.id or invoice.status != "issued":
            raise AppError("invoice_not_allocatable", "核销发票不存在、已作废或不属于该合同", 422)
        received = await _invoice_received(db, invoice.id)
        if received + _money(allocation.amount) > _money(invoice.amount):
            raise AppError("receipt_exceeds_invoice", f"发票 {invoice.invoice_no} 收款超过未收余额", 422)
    row = SalesReceipt(
        receipt_no=payload.receipt_no.strip(), contract_id=contract.id, customer_id=contract.customer_id,
        cash_account_id=payload.cash_account_id, amount=amount, receipt_date=payload.receipt_date,
        method=payload.method, reference_no=payload.reference_no, created_by=actor.user_id,
    )
    db.add(row)
    await db.flush()
    accounts = await _accounts_by_code(db, "1122")
    cash = await record_business_cash(db, actor, CashTransactionCreate(
        cash_account_id=row.cash_account_id, offset_account_id=accounts["1122"].id,
        direction="in", amount=float(amount), business_date=row.receipt_date,
        summary=f"销售收款 {contract.contract_no} / {row.receipt_no}",
        counterparty=(await db.get(Customer, contract.customer_id)).name,
        reference_no=row.reference_no,
    ), "sales_receipt", row.id)
    row.voucher_id = cash.voucher_id
    for allocation in payload.allocations:
        db.add(ReceiptAllocation(receipt_id=row.id, invoice_id=allocation.invoice_id, amount=_money(allocation.amount)))
    from app.modules.platform.audit import record_audit

    await record_audit(db, actor, "sales.receipt.confirm", "sales_receipt", row.id, row.receipt_no, after={"contract_id": contract.id, "amount": float(amount), "voucher_id": row.voucher_id, "allocations": [{"invoice_id": item.invoice_id, "amount": item.amount} for item in payload.allocations]})
    await db.commit()
    return await _receipt_out(db, row)


async def reverse_receipt(db: AsyncSession, actor: Actor, receipt_id: str, payload: ReasonAction) -> dict:
    _require(actor, "sales.receipts", "owner")
    row = await db.get(SalesReceipt, receipt_id)
    if row is None:
        raise AppError("not_found", "收款单不存在", 404)
    if row.status != "confirmed":
        raise AppError("receipt_reversed", "该收款已经冲销", 400)
    contract = await _contract(db, actor, row.contract_id)
    voucher = await db.get(Voucher, row.voucher_id) if row.voucher_id else None
    if voucher and voucher.status != "posted":
        voucher.status = "rejected"
        voucher.review_comment = f"收款冲销：{payload.reason}"
        original_cash = (await db.execute(select(CashTransaction).where(CashTransaction.voucher_id == voucher.id))).scalar_one_or_none()
        if original_cash:
            original_cash.status = "void"
    elif voucher:
        accounts = await _accounts_by_code(db, "1122")
        await record_business_cash(db, actor, CashTransactionCreate(
            cash_account_id=row.cash_account_id, offset_account_id=accounts["1122"].id,
            direction="out", amount=float(row.amount), business_date=payload.effective_date or (await business_today(db)).isoformat(),
            summary=f"收款冲销 {row.receipt_no}", reference_no=f"REV-{row.receipt_no}",
        ), "sales_receipt_reversal", uuid4().hex)
    row.status = "reversed"
    row.reversal_reason = payload.reason
    from app.modules.platform.audit import record_audit

    await record_audit(db, actor, "sales.receipt.reverse", "sales_receipt", row.id, row.receipt_no, before={"status": "confirmed"}, after={"status": "reversed", "reason": payload.reason, "contract_id": contract.id})
    await db.commit()
    return await _receipt_out(db, row)


async def complete_contract(db: AsyncSession, actor: Actor, contract_id: str) -> dict:
    _require(actor, "sales.contracts", "owner")
    row = await _contract(db, actor, contract_id)
    if row.status != "active":
        raise AppError("contract_not_active", "合同不在执行状态", 400)
    milestones = (await db.execute(select(ContractMilestone).where(ContractMilestone.contract_id == row.id))).scalars().all()
    if not milestones or any(item.status != "completed" for item in milestones):
        raise AppError("execution_incomplete", "所有执行里程碑完成后才能完成合同", 409)
    totals = await _contract_totals(db, row.id)
    if totals["invoiced"] != _money(row.amount):
        raise AppError("invoice_incomplete", "合同尚未足额开票，不能完成", 409)
    if totals["receivable"] != 0:
        raise AppError("receivable_outstanding", "合同仍有应收余额，不能完成", 409)
    row.status = "completed"
    from app.modules.platform.audit import record_audit

    await record_audit(db, actor, "sales.contract.complete", "sales_contract", row.id, row.contract_no, after={"status": "completed", **{key: float(value) for key, value in totals.items()}})
    await db.commit()
    return await get_contract(db, actor, row.id)


async def terminate_contract(db: AsyncSession, actor: Actor, contract_id: str, payload: ReasonAction) -> dict:
    _require(actor, "sales.contracts", "owner")
    row = await _contract(db, actor, contract_id)
    if row.status not in ("draft", "pending", "active"):
        raise AppError("contract_not_terminable", "当前合同状态不能终止", 400)
    totals = await _contract_totals(db, row.id)
    if totals["receivable"] > 0:
        raise AppError("receivable_outstanding", "仍有应收余额的合同不能终止", 409)
    milestones = (await db.execute(select(ContractMilestone).where(ContractMilestone.contract_id == row.id, ContractMilestone.status != "completed"))).scalars().all()
    if milestones:
        raise AppError("execution_incomplete", "请先完成或清理未完成的执行里程碑", 409)
    row.status = "terminated"
    from app.modules.platform.audit import record_audit

    await record_audit(db, actor, "sales.contract.terminate", "sales_contract", row.id, row.contract_no, after={"status": "terminated", "reason": payload.reason})
    await db.commit()
    return await get_contract(db, actor, row.id)


async def list_invoices(db: AsyncSession, actor: Actor, *, contract_id: str = "", overdue_only: bool = False) -> dict:
    _require(actor, "sales.invoices")
    stmt = select(SalesInvoice)
    if contract_id:
        stmt = stmt.where(SalesInvoice.contract_id == contract_id)
    rows = (await db.execute(stmt.order_by(SalesInvoice.due_date).limit(500))).scalars().all()
    items = []
    today = await business_today(db)
    for row in rows:
        try:
            await _customer(db, actor, row.customer_id)
        except AppError:
            continue
        out = _invoice_out(row, await _invoice_received(db, row.id), today)
        if not overdue_only or out["overdue"]:
            items.append(out)
    return {"items": items}


async def list_receipts(db: AsyncSession, actor: Actor, *, contract_id: str = "") -> dict:
    _require(actor, "sales.receipts")
    stmt = select(SalesReceipt)
    if contract_id:
        stmt = stmt.where(SalesReceipt.contract_id == contract_id)
    rows = (await db.execute(stmt.order_by(SalesReceipt.receipt_date.desc()).limit(500))).scalars().all()
    items = []
    for row in rows:
        try:
            await _customer(db, actor, row.customer_id)
        except AppError:
            continue
        items.append(await _receipt_out(db, row))
    return {"items": items}


async def sales_summary(db: AsyncSession, actor: Actor) -> dict:
    _require(actor, "sales.contracts")
    contracts = (await list_contracts(db, actor))["items"]
    invoices = (await list_invoices(db, actor))["items"]
    active = [row for row in contracts if row["status"] in ("active", "completed")]
    return {
        "contract_amount": sum(row["amount"] for row in active),
        "invoiced_amount": sum(row["invoiced"] for row in active),
        "received_amount": sum(row["received"] for row in active),
        "receivable_amount": sum(row["receivable"] for row in active),
        "active_contracts": len([row for row in active if row["status"] == "active"]),
        "overdue_amount": sum(row["outstanding"] for row in invoices if row["overdue"]),
        "overdue_invoices": len([row for row in invoices if row["overdue"]]),
    }
