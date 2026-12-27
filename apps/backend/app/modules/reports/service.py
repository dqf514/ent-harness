"""总经理与经营管理层聚合报告，所有数字直接来自业务表。"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.actor import Actor
from app.core.errors import Forbidden
from app.core.time import business_today
from app.core.utils import utcnow
from app.modules.crm.models import Opportunity
from app.modules.finance.models import CashAccount, CashTransaction, Voucher, VoucherLine
from app.modules.finance.service import current_account_set
from app.modules.people.models import Employee, EmployeeContract
from app.modules.sales.models import ContractMilestone, ReceiptAllocation, SalesContract, SalesInvoice, SalesReceipt
from app.modules.workflow.models import WorkflowInstance, WorkflowTask


def _money(value) -> Decimal:
    return Decimal(str(value or 0)).quantize(Decimal("0.01"))


async def executive_report(db: AsyncSession, actor: Actor) -> dict:
    if not actor.can("reports.executive", "read"):
        raise Forbidden("reports.executive")
    today = await business_today(db)
    contract_amount = _money((await db.execute(select(func.coalesce(func.sum(SalesContract.amount), 0)).where(SalesContract.status.in_(["active", "completed"])))).scalar_one())
    invoiced = _money((await db.execute(select(func.coalesce(func.sum(SalesInvoice.amount), 0)).where(SalesInvoice.status == "issued"))).scalar_one())
    received = _money((await db.execute(
        select(func.coalesce(func.sum(ReceiptAllocation.amount), 0))
        .join(SalesReceipt, SalesReceipt.id == ReceiptAllocation.receipt_id)
        .join(SalesInvoice, SalesInvoice.id == ReceiptAllocation.invoice_id)
        .where(SalesReceipt.status == "confirmed", SalesInvoice.status == "issued")
    )).scalar_one())
    active_contracts = int((await db.execute(select(func.count(SalesContract.id)).where(SalesContract.status == "active"))).scalar_one() or 0)
    pipeline = (await db.execute(select(func.count(Opportunity.id), func.coalesce(func.sum(Opportunity.amount), 0)).where(Opportunity.stage.not_in(["won", "lost"])))).one()

    invoice_rows = (await db.execute(select(SalesInvoice).where(SalesInvoice.status == "issued").order_by(SalesInvoice.due_date))).scalars().all()
    overdue_invoices = []
    month_trend: dict[str, dict[str, Decimal]] = defaultdict(lambda: {"invoiced": Decimal("0"), "received": Decimal("0")})
    for invoice in invoice_rows:
        month_trend[invoice.invoice_date[:7]]["invoiced"] += _money(invoice.amount)
        allocations = (await db.execute(
            select(func.coalesce(func.sum(ReceiptAllocation.amount), 0))
            .join(SalesReceipt, SalesReceipt.id == ReceiptAllocation.receipt_id)
            .where(ReceiptAllocation.invoice_id == invoice.id, SalesReceipt.status == "confirmed")
        )).scalar_one()
        outstanding = _money(invoice.amount) - _money(allocations)
        if outstanding > 0 and invoice.due_date < today.isoformat():
            overdue_invoices.append({"type": "overdue_invoice", "resource_id": invoice.id, "title": f"逾期应收：{invoice.invoice_no}", "amount": float(outstanding), "due_date": invoice.due_date})
    receipt_rows = (await db.execute(select(SalesReceipt).where(SalesReceipt.status == "confirmed"))).scalars().all()
    for receipt in receipt_rows:
        month_trend[receipt.receipt_date[:7]]["received"] += _money(receipt.amount)

    current_set = await current_account_set(db)
    cash_accounts = (await db.execute(select(CashAccount).where(CashAccount.is_active.is_(True)))).scalars().all()
    cash_total = Decimal("0")
    cash_difference = Decimal("0")
    for account in cash_accounts:
        transactions = (await db.execute(select(CashTransaction).where(CashTransaction.cash_account_id == account.id, CashTransaction.status == "confirmed"))).scalars().all()
        movement = sum((_money(item.amount) if item.direction == "in" else -_money(item.amount) for item in transactions), Decimal("0"))
        stmt = select(func.coalesce(func.sum(VoucherLine.debit), 0), func.coalesce(func.sum(VoucherLine.credit), 0)).join(Voucher, Voucher.id == VoucherLine.voucher_id).where(VoucherLine.account_id == account.account_id, Voucher.status == "posted")
        if current_set:
            stmt = stmt.where(Voucher.account_set_id == current_set.id)
        else:
            stmt = stmt.where(Voucher.account_set_id.is_(None))
        gl = (await db.execute(stmt)).one()
        gl_movement = _money(gl[0]) - _money(gl[1])
        cash_total += _money(account.opening_balance) + movement
        cash_difference += movement - gl_movement

    active_people = int((await db.execute(select(func.count(Employee.id)).where(Employee.status != "offboarded"))).scalar_one() or 0)
    probation = int((await db.execute(select(func.count(Employee.id)).where(Employee.status == "probation"))).scalar_one() or 0)
    offboarded = int((await db.execute(select(func.count(Employee.id)).where(Employee.status == "offboarded", Employee.termination_date.like(f"{today:%Y-%m}%")))).scalar_one() or 0)
    expiring_contracts = int((await db.execute(select(func.count(EmployeeContract.id)).where(EmployeeContract.status == "active", EmployeeContract.end_date >= today.isoformat(), EmployeeContract.end_date <= (today + timedelta(days=30)).isoformat()))).scalar_one() or 0)

    running_workflows = int((await db.execute(select(func.count(WorkflowInstance.id)).where(WorkflowInstance.status == "running"))).scalar_one() or 0)
    pending_tasks = int((await db.execute(select(func.count(WorkflowTask.id)).where(WorkflowTask.status == "pending"))).scalar_one() or 0)
    stale_before = utcnow() - timedelta(days=3)
    stale_tasks = (await db.execute(select(WorkflowTask).where(WorkflowTask.status == "pending", WorkflowTask.created_at < stale_before).limit(20))).scalars().all()
    milestone_rows = (await db.execute(
        select(ContractMilestone).join(SalesContract, SalesContract.id == ContractMilestone.contract_id)
        .where(SalesContract.status == "active", ContractMilestone.status != "completed", ContractMilestone.due_date < today.isoformat()).limit(20)
    )).scalars().all()

    risks = list(overdue_invoices)
    risks.extend({"type": "overdue_milestone", "resource_id": row.id, "title": f"逾期执行：{row.title}", "amount": float(row.amount), "due_date": row.due_date} for row in milestone_rows)
    risks.extend({"type": "stale_approval", "resource_id": row.id, "title": f"待审批超过 3 天：{row.node_name}", "amount": 0, "due_date": row.created_at.date().isoformat() if row.created_at else ""} for row in stale_tasks)
    if cash_difference != 0:
        risks.append({"type": "cash_reconciliation", "resource_id": "", "title": "资金流水与总账存在未对账差异", "amount": float(cash_difference), "due_date": today.isoformat()})
    risks.sort(key=lambda item: (item["due_date"], -item["amount"]))
    months = sorted(month_trend)[-6:]
    return {
        "generated_at": utcnow().isoformat(),
        "sales": {
            "contract_amount": float(contract_amount), "invoiced_amount": float(invoiced),
            "received_amount": float(received), "receivable_amount": float(invoiced - received),
            "active_contracts": active_contracts, "pipeline_count": int(pipeline[0] or 0),
            "pipeline_amount": float(_money(pipeline[1])),
        },
        "cash": {"book_balance": float(cash_total), "unreconciled_difference": float(cash_difference)},
        "people": {"active_employees": active_people, "probation": probation, "offboarded_this_month": offboarded, "contracts_expiring_30d": expiring_contracts},
        "workflow": {"running": running_workflows, "pending_tasks": pending_tasks, "stale_tasks": len(stale_tasks)},
        "risks": risks[:30],
        "trend": [{"month": month, "invoiced": float(month_trend[month]["invoiced"]), "received": float(month_trend[month]["received"])} for month in months],
    }


def management_brief(report: dict) -> str:
    sales, cash, people, workflow = report["sales"], report["cash"], report["people"], report["workflow"]
    lines = [
        f"经营概览：有效及完成合同金额 {sales['contract_amount']:.2f}，累计开票 {sales['invoiced_amount']:.2f}，累计收款 {sales['received_amount']:.2f}，应收余额 {sales['receivable_amount']:.2f}。",
        f"销售储备：未赢单/输单商机 {sales['pipeline_count']} 个，预计金额 {sales['pipeline_amount']:.2f}。",
        f"资金：出纳账面余额 {cash['book_balance']:.2f}，未对账差异 {cash['unreconciled_difference']:.2f}。",
        f"组织：在职 {people['active_employees']} 人，试用期 {people['probation']} 人，本月离职 {people['offboarded_this_month']} 人，30 天内劳动合同到期 {people['contracts_expiring_30d']} 份。",
        f"流程：进行中 {workflow['running']} 项，待审批 {workflow['pending_tasks']} 项，其中超过 3 天 {workflow['stale_tasks']} 项。",
        f"风险：当前识别 {len(report['risks'])} 项需要跟进的事项，请优先处理逾期应收和逾期执行节点。",
    ]
    return "\n".join(lines)
