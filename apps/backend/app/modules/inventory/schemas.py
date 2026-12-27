from __future__ import annotations

from pydantic import BaseModel, Field


class MaterialCreate(BaseModel):
    code: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=200)
    spec: str = ""
    unit: str = ""
    category: str = ""
    stock_qty: float = Field(default=0.0, ge=0)
    safety_stock: float = Field(default=0.0, ge=0)
    unit_price: float = Field(default=0.0, ge=0)


class MaterialUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    spec: str | None = None
    unit: str | None = None
    category: str | None = None
    stock_qty: float | None = Field(default=None, ge=0)
    safety_stock: float | None = Field(default=None, ge=0)
    unit_price: float | None = Field(default=None, ge=0)
    is_active: bool | None = None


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
    contact_id: str | None = None
    crm_customer_id: str | None = None
    amount: float = Field(default=0.0, ge=0)
    status: str = "draft"
    start_date: str = ""
    end_date: str = ""


class PartnerUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    partner_type: str | None = None
    contact_name: str | None = None
    phone: str | None = None
    email: str | None = None
    crm_customer_id: str | None = None
    is_active: bool | None = None


class ContractUpdate(BaseModel):
    contract_no: str | None = Field(default=None, min_length=1, max_length=64)
    title: str | None = Field(default=None, min_length=1, max_length=200)
    partner_id: str | None = None
    contact_id: str | None = None
    crm_customer_id: str | None = None
    amount: float | None = Field(default=None, ge=0)
    status: str | None = None
    start_date: str | None = None
    end_date: str | None = None
