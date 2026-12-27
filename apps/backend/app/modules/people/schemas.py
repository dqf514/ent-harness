from __future__ import annotations

from pydantic import BaseModel, Field


class EmployeeCreate(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    employee_no: str = ""
    company_id: str
    department_id: str
    user_id: str | None = None
    create_account: bool = False
    username: str = ""
    password: str = ""
    email: str = ""
    phone: str = ""
    job_title: str = ""
    employment_type: str = "full_time"
    hire_date: str
    probation_end_date: str = ""


class EmployeeUpdate(BaseModel):
    name: str | None = None
    email: str | None = None
    phone: str | None = None
    job_title: str | None = None
    employment_type: str | None = None
    probation_end_date: str | None = None


class EmployeeTransfer(BaseModel):
    department_id: str
    job_title: str = ""
    effective_date: str
    reason: str = Field(min_length=2, max_length=1000)


class EmployeeOffboard(BaseModel):
    effective_date: str
    reason: str = Field(min_length=2, max_length=1000)


class EmployeeProbationPass(BaseModel):
    effective_date: str
    reason: str = ""


class EmployeeContractCreate(BaseModel):
    contract_no: str = Field(min_length=1, max_length=64)
    contract_type: str = "labor"
    start_date: str
    end_date: str
    signed_date: str = ""
    notes: str = ""


class ContractTerminate(BaseModel):
    effective_date: str
    reason: str = Field(min_length=2, max_length=1000)
