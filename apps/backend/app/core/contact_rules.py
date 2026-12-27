"""客户与往来单位联系人共用的字段和主要联系人规则。"""
from __future__ import annotations

import re

from app.core.errors import AppError

CONTACT_FIELDS = ("name", "job_title", "department", "phone", "email", "is_primary", "is_active", "notes")


def normalize_contact(data: dict, *, partial: bool = False) -> dict:
    result = dict(data)
    for field in ("name", "job_title", "department", "phone", "email", "notes"):
        if field in result:
            result[field] = "" if result[field] is None else str(result[field]).strip()
    for field in ("is_primary", "is_active"):
        if field in result and result[field] is None:
            raise AppError("validation_error", "联系人状态不能为 null", 422)
    if not partial or "name" in result:
        if not result.get("name"):
            raise AppError("validation_error", "联系人姓名不能为空", 422)
    phone = result.get("phone")
    if phone and not re.fullmatch(r"\+?[0-9][0-9 -]{4,30}", phone):
        raise AppError("validation_error", "联系人电话格式无效", 422)
    email = result.get("email")
    if email and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise AppError("validation_error", "联系人邮箱格式无效", 422)
    return result


def ensure_primary(rows: list, preferred_id: str = ""):
    """启用联系人中恰有一位主要联系人；无启用联系人时返回 None。"""
    active = [row for row in rows if row.is_active]
    primary = next((row for row in active if row.id == preferred_id), None)
    if primary is None:
        primary = next((row for row in active if row.is_primary), active[0] if active else None)
    for row in rows:
        row.is_primary = row is primary
    return primary


def duplicate_contact(rows: list, data: dict, exclude_id: str = "") -> bool:
    name = str(data.get("name") or "").casefold()
    phone = str(data.get("phone") or "").casefold()
    email = str(data.get("email") or "").casefold()
    return any(
        row.is_active and row.id != exclude_id
        and row.name.casefold() == name and (row.phone or "").casefold() == phone and (row.email or "").casefold() == email
        for row in rows
    )
