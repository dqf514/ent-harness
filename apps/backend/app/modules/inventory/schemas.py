from __future__ import annotations

from pydantic import BaseModel, Field


class MaterialCreate(BaseModel):
    code: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=200)
    spec: str = ""
    unit: str = ""
    category: str = ""
    stock_qty: float = 0.0
    safety_stock: float = 0.0
    unit_price: float = 0.0


class MaterialUpdate(BaseModel):
    name: str | None = None
    spec: str | None = None
    unit: str | None = None
    category: str | None = None
    stock_qty: float | None = None
    safety_stock: float | None = None
    unit_price: float | None = None


class PartnerCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    partner_type: str = "supplier"
    contact_name: str = ""
    phone: str = ""
    email: str = ""
    crm_customer_id: str | None = None


class ContractCreate(BaseModel):
    contract_no: str = Field(min_length=1, max_length=64)
    title: str = Field(min_length=1, max_length=200)
    partner_id: str | None = None
    crm_customer_id: str | None = None
    amount: float = 0.0
    status: str = "draft"
    start_date: str = ""
    end_date: str = ""
