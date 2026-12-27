from __future__ import annotations

from datetime import datetime
from uuid import uuid4

from sqlalchemy import JSON, DateTime, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.core.utils import utcnow


def new_id() -> str:
    return uuid4().hex


class Employee(Base):
    __tablename__ = "people_employees"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    employee_no: Mapped[str] = mapped_column(String(32), unique=True, index=True, nullable=False)
    user_id: Mapped[str | None] = mapped_column(ForeignKey("iam_users.id"), unique=True, nullable=True)
    company_id: Mapped[str] = mapped_column(ForeignKey("iam_companies.id"), index=True, nullable=False)
    department_id: Mapped[str] = mapped_column(ForeignKey("iam_departments.id"), index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    email: Mapped[str] = mapped_column(String(255), default="", index=True, nullable=False)
    phone: Mapped[str] = mapped_column(String(32), default="", nullable=False)
    job_title: Mapped[str] = mapped_column(String(128), default="", nullable=False)
    employment_type: Mapped[str] = mapped_column(String(24), default="full_time", nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="probation", index=True, nullable=False)
    hire_date: Mapped[str] = mapped_column(String(10), index=True, nullable=False)
    probation_end_date: Mapped[str] = mapped_column(String(10), default="", nullable=False)
    termination_date: Mapped[str] = mapped_column(String(10), default="", nullable=False)
    termination_reason: Mapped[str] = mapped_column(Text, default="", nullable=False)
    created_by: Mapped[str] = mapped_column(ForeignKey("iam_users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), onupdate=utcnow, nullable=True)


class EmployeeContract(Base):
    __tablename__ = "people_contracts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    employee_id: Mapped[str] = mapped_column(ForeignKey("people_employees.id"), index=True, nullable=False)
    contract_no: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    contract_type: Mapped[str] = mapped_column(String(24), default="labor", nullable=False)
    start_date: Mapped[str] = mapped_column(String(10), nullable=False)
    end_date: Mapped[str] = mapped_column(String(10), index=True, nullable=False)
    signed_date: Mapped[str] = mapped_column(String(10), default="", nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="active", index=True, nullable=False)
    notes: Mapped[str] = mapped_column(Text, default="", nullable=False)
    created_by: Mapped[str] = mapped_column(ForeignKey("iam_users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class EmployeeEvent(Base):
    __tablename__ = "people_employee_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    employee_id: Mapped[str] = mapped_column(ForeignKey("people_employees.id"), index=True, nullable=False)
    event_type: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    effective_date: Mapped[str] = mapped_column(String(10), index=True, nullable=False)
    from_department_id: Mapped[str | None] = mapped_column(ForeignKey("iam_departments.id"), nullable=True)
    to_department_id: Mapped[str | None] = mapped_column(ForeignKey("iam_departments.id"), nullable=True)
    from_job_title: Mapped[str] = mapped_column(String(128), default="", nullable=False)
    to_job_title: Mapped[str] = mapped_column(String(128), default="", nullable=False)
    reason: Mapped[str] = mapped_column(Text, default="", nullable=False)
    payload: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    actor_id: Mapped[str] = mapped_column(ForeignKey("iam_users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
