from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import DateTime, ForeignKey, Integer, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.core.utils import utcnow


def new_id() -> str:
    return uuid4().hex


class SalesContract(Base):
    __tablename__ = "sales_contracts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    contract_no: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    customer_id: Mapped[str] = mapped_column(ForeignKey("crm_customers.id"), index=True, nullable=False)
    contact_id: Mapped[str | None] = mapped_column(ForeignKey("crm_customer_contacts.id"), nullable=True)
    contact_name_snapshot: Mapped[str] = mapped_column(String(100), default="", nullable=False)
    opportunity_id: Mapped[str | None] = mapped_column(ForeignKey("crm_opportunities.id"), nullable=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(8), default="CNY", nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="draft", index=True, nullable=False)
    sign_date: Mapped[str] = mapped_column(String(10), default="", nullable=False)
    start_date: Mapped[str] = mapped_column(String(10), nullable=False)
    end_date: Mapped[str] = mapped_column(String(10), index=True, nullable=False)
    terms: Mapped[str] = mapped_column(Text, default="", nullable=False)
    owner_id: Mapped[str] = mapped_column(ForeignKey("iam_users.id"), index=True, nullable=False)
    created_by: Mapped[str] = mapped_column(ForeignKey("iam_users.id"), nullable=False)
    approved_by: Mapped[str | None] = mapped_column(ForeignKey("iam_users.id"), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


class ContractMilestone(Base):
    __tablename__ = "sales_contract_milestones"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    contract_id: Mapped[str] = mapped_column(ForeignKey("sales_contracts.id"), index=True, nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    due_date: Mapped[str] = mapped_column(String(10), index=True, nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), default=Decimal("0"), nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="pending", index=True, nullable=False)
    owner_id: Mapped[str | None] = mapped_column(ForeignKey("iam_users.id"), nullable=True)
    evidence: Mapped[str] = mapped_column(Text, default="", nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    completed_by: Mapped[str | None] = mapped_column(ForeignKey("iam_users.id"), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class SalesInvoice(Base):
    __tablename__ = "sales_invoices"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    invoice_no: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    contract_id: Mapped[str] = mapped_column(ForeignKey("sales_contracts.id"), index=True, nullable=False)
    customer_id: Mapped[str] = mapped_column(ForeignKey("crm_customers.id"), index=True, nullable=False)
    invoice_type: Mapped[str] = mapped_column(String(20), default="normal", nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    tax_amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), default=Decimal("0"), nullable=False)
    invoice_date: Mapped[str] = mapped_column(String(10), index=True, nullable=False)
    due_date: Mapped[str] = mapped_column(String(10), index=True, nullable=False)
    buyer_tax_no: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="issued", index=True, nullable=False)
    voucher_id: Mapped[str | None] = mapped_column(ForeignKey("fin_vouchers.id"), nullable=True)
    void_reason: Mapped[str] = mapped_column(Text, default="", nullable=False)
    created_by: Mapped[str] = mapped_column(ForeignKey("iam_users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


class SalesReceipt(Base):
    __tablename__ = "sales_receipts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    receipt_no: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    contract_id: Mapped[str] = mapped_column(ForeignKey("sales_contracts.id"), index=True, nullable=False)
    customer_id: Mapped[str] = mapped_column(ForeignKey("crm_customers.id"), index=True, nullable=False)
    cash_account_id: Mapped[str] = mapped_column(ForeignKey("fin_cash_accounts.id"), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    receipt_date: Mapped[str] = mapped_column(String(10), index=True, nullable=False)
    method: Mapped[str] = mapped_column(String(24), default="bank", nullable=False)
    reference_no: Mapped[str] = mapped_column(String(64), default="", index=True, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="confirmed", index=True, nullable=False)
    voucher_id: Mapped[str | None] = mapped_column(ForeignKey("fin_vouchers.id"), nullable=True)
    reversal_reason: Mapped[str] = mapped_column(Text, default="", nullable=False)
    created_by: Mapped[str] = mapped_column(ForeignKey("iam_users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


class ReceiptAllocation(Base):
    __tablename__ = "sales_receipt_allocations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    receipt_id: Mapped[str] = mapped_column(ForeignKey("sales_receipts.id"), index=True, nullable=False)
    invoice_id: Mapped[str] = mapped_column(ForeignKey("sales_invoices.id"), index=True, nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
