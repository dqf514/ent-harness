from __future__ import annotations

from pydantic import BaseModel, Field


class AccountSetCreate(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    code: str = Field(min_length=1, max_length=32)
    currency: str = "CNY"
    fiscal_year_start_month: int = Field(default=1, ge=1, le=12)
    voucher_prefix: str = Field(default="记", max_length=16)


class AccountCreate(BaseModel):
    code: str = Field(min_length=1, max_length=16)
    name: str = Field(min_length=1, max_length=100)
    category: str = "asset"
    direction: str = "debit"


class VoucherLineCreate(BaseModel):
    account_id: str | None = None
    account_code: str | None = None
    summary: str = ""
    debit: float = 0.0
    credit: float = 0.0


class VoucherCreate(BaseModel):
    voucher_date: str = Field(min_length=10, max_length=10)
    summary: str = ""
    lines: list[VoucherLineCreate] = Field(min_length=2)
    submit: bool = False


class VoucherReview(BaseModel):
    approve: bool
    comment: str = Field(default="", max_length=1000)


class PeriodAction(BaseModel):
    year: int = Field(ge=2000, le=2100)
    month: int = Field(ge=1, le=12)
    reason: str = Field(default="", max_length=1000)


class CashAccountCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    account_id: str
    currency: str = "CNY"
    opening_balance: float = 0


class AccountSetUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=128)
    currency: str | None = None
    fiscal_year_start_month: int | None = Field(default=None, ge=1, le=12)
    voucher_prefix: str | None = Field(default=None, max_length=16)
    is_active: bool | None = None


class AccountUpdate(BaseModel):
    code: str | None = Field(default=None, min_length=1, max_length=16)
    name: str | None = Field(default=None, min_length=1, max_length=100)
    category: str | None = None
    direction: str | None = None
    is_active: bool | None = None


class CashAccountUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    account_id: str | None = None
    currency: str | None = None
    opening_balance: float | None = None
    is_active: bool | None = None


class CashTransactionCreate(BaseModel):
    cash_account_id: str
    offset_account_id: str
    direction: str
    amount: float = Field(gt=0)
    business_date: str = Field(min_length=10, max_length=10)
    summary: str = Field(min_length=1, max_length=300)
    counterparty: str = ""
    reference_no: str = ""
