from __future__ import annotations

from pydantic import BaseModel, Field


class ContractCreate(BaseModel):
    contract_no: str = Field(min_length=1, max_length=64)
    customer_id: str
    contact_id: str | None = None
    opportunity_id: str | None = None
    title: str = Field(min_length=1, max_length=200)
    amount: float = Field(gt=0)
    currency: str = "CNY"
    sign_date: str = ""
    start_date: str
    end_date: str
    terms: str = ""
    submit: bool = False


class MilestoneCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    due_date: str
    amount: float = Field(default=0, ge=0)
    owner_id: str | None = None
    sort_order: int = 0


class ContractUpdate(BaseModel):
    contract_no: str | None = Field(default=None, min_length=1, max_length=64)
    customer_id: str | None = None
    contact_id: str | None = None
    opportunity_id: str | None = None
    title: str | None = Field(default=None, min_length=1, max_length=200)
    amount: float | None = Field(default=None, gt=0)
    currency: str | None = None
    sign_date: str | None = None
    start_date: str | None = None
    end_date: str | None = None
    terms: str | None = None


class MilestoneUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    due_date: str | None = None
    amount: float | None = Field(default=None, ge=0)
    owner_id: str | None = None
    sort_order: int | None = None


class MilestoneComplete(BaseModel):
    evidence: str = Field(min_length=2, max_length=5000)


class InvoiceCreate(BaseModel):
    invoice_no: str = Field(min_length=1, max_length=64)
    invoice_type: str = "normal"
    amount: float = Field(gt=0)
    tax_amount: float = Field(default=0, ge=0)
    invoice_date: str
    due_date: str
    buyer_tax_no: str = ""


class AllocationCreate(BaseModel):
    invoice_id: str
    amount: float = Field(gt=0)


class ReceiptCreate(BaseModel):
    receipt_no: str = Field(min_length=1, max_length=64)
    cash_account_id: str
    amount: float = Field(gt=0)
    receipt_date: str
    method: str = "bank"
    reference_no: str = ""
    allocations: list[AllocationCreate] = Field(min_length=1)


class ReasonAction(BaseModel):
    reason: str = Field(min_length=2, max_length=2000)
    effective_date: str = ""
