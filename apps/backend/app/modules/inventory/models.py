from __future__ import annotations

from datetime import datetime
from uuid import uuid4

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.core.utils import utcnow


def new_id() -> str:
    return uuid4().hex


class Material(Base):
    __tablename__ = "inv_materials"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    code: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    spec: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    unit: Mapped[str] = mapped_column(String(32), default="", nullable=False)
    category: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    stock_qty: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    safety_stock: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    unit_price: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_by: Mapped[str] = mapped_column(ForeignKey("iam_users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


class Partner(Base):
    """往来单位（供应商 / 客户）；客户主数据在 CRM，这里是业务往来视角。"""

    __tablename__ = "inv_partners"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    partner_type: Mapped[str] = mapped_column(String(16), default="supplier", nullable=False)  # supplier/customer/both
    contact_name: Mapped[str] = mapped_column(String(100), default="", nullable=False)
    phone: Mapped[str] = mapped_column(String(50), default="", nullable=False)
    email: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    crm_customer_id: Mapped[str | None] = mapped_column(String(36), index=True, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


class PartnerContact(Base):
    __tablename__ = "inv_partner_contacts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    partner_id: Mapped[str] = mapped_column(ForeignKey("inv_partners.id"), index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    job_title: Mapped[str] = mapped_column(String(100), default="", nullable=False)
    department: Mapped[str] = mapped_column(String(100), default="", nullable=False)
    phone: Mapped[str] = mapped_column(String(50), default="", nullable=False)
    email: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    is_primary: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    notes: Mapped[str] = mapped_column(String(2000), default="", nullable=False)
    created_by: Mapped[str] = mapped_column(ForeignKey("iam_users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class Contract(Base):
    __tablename__ = "inv_contracts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    contract_no: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    partner_id: Mapped[str | None] = mapped_column(ForeignKey("inv_partners.id"), nullable=True)
    contact_id: Mapped[str | None] = mapped_column(ForeignKey("inv_partner_contacts.id"), nullable=True)
    contact_name_snapshot: Mapped[str] = mapped_column(String(100), default="", nullable=False)
    crm_customer_id: Mapped[str | None] = mapped_column(String(36), index=True, nullable=True)
    amount: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="draft", index=True, nullable=False)  # draft/active/completed/terminated
    start_date: Mapped[str] = mapped_column(String(10), default="", nullable=False)
    end_date: Mapped[str] = mapped_column(String(10), default="", nullable=False)
    created_by: Mapped[str] = mapped_column(ForeignKey("iam_users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
