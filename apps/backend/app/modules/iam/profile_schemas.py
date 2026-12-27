from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class StrictPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")


class BankAccountPayload(StrictPayload):
    id: str | None = None
    label: str = Field(default="", max_length=64)
    bank_name: str = Field(min_length=1, max_length=128)
    account_name: str = Field(default="", max_length=128)
    account_number: str = Field(min_length=6, max_length=40)
    is_primary: bool = False


class EmergencyContactPayload(StrictPayload):
    id: str | None = None
    name: str = Field(min_length=1, max_length=128)
    relationship: str = Field(default="", max_length=64)
    phone: str = Field(min_length=5, max_length=32)
    is_primary: bool = False


class ProfileUpdate(StrictPayload):
    display_name: str = Field(min_length=1, max_length=128)
    phone: str = Field(default="", max_length=32)
    bank_accounts: list[BankAccountPayload] = Field(default_factory=list, max_length=10)
    emergency_contacts: list[EmergencyContactPayload] = Field(default_factory=list, max_length=10)
