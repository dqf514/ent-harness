from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.core.utils import utcnow


def new_id() -> str:
    return uuid4().hex


class Account(Base):
    """会计科目。"""

    __tablename__ = "fin_accounts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    code: Mapped[str] = mapped_column(String(16), unique=True, index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    category: Mapped[str] = mapped_column(String(20), default="asset", nullable=False)  # asset/liability/equity/income/expense
    direction: Mapped[str] = mapped_column(String(8), default="debit", nullable=False)  # debit/credit
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AccountSet(Base):
    """财务账套：凭证归属与初始化财务设置。"""

    __tablename__ = "fin_account_sets"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    code: Mapped[str] = mapped_column(String(32), unique=True, index=True, nullable=False)
    currency: Mapped[str] = mapped_column(String(8), default="CNY", nullable=False)
    fiscal_year_start_month: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    voucher_prefix: Mapped[str] = mapped_column(String(16), default="记", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Voucher(Base):
    """记账凭证。"""

    __tablename__ = "fin_vouchers"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    account_set_id: Mapped[str | None] = mapped_column(ForeignKey("fin_account_sets.id"), index=True, nullable=True)
    voucher_no: Mapped[str] = mapped_column(String(32), unique=True, index=True, nullable=False)
    voucher_date: Mapped[str] = mapped_column(String(10), index=True, nullable=False)  # YYYY-MM-DD
    summary: Mapped[str] = mapped_column(String(300), default="", nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="draft", index=True, nullable=False)  # draft/posted
    created_by: Mapped[str] = mapped_column(ForeignKey("iam_users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    posted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class VoucherLine(Base):
    __tablename__ = "fin_voucher_lines"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    voucher_id: Mapped[str] = mapped_column(ForeignKey("fin_vouchers.id"), index=True, nullable=False)
    line_no: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    account_id: Mapped[str] = mapped_column(ForeignKey("fin_accounts.id"), index=True, nullable=False)
    summary: Mapped[str] = mapped_column(String(300), default="", nullable=False)
    debit: Mapped[Decimal] = mapped_column(Numeric(18, 2), default=Decimal("0"), nullable=False)
    credit: Mapped[Decimal] = mapped_column(Numeric(18, 2), default=Decimal("0"), nullable=False)
