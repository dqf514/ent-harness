"""轻量系统配置存储：按 key 保存 JSON，避免各业务模块重复建配置表。"""
from __future__ import annotations

from typing import Any

from sqlalchemy import JSON, String, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class SystemSetting(Base):
    __tablename__ = "platform_settings"

    key: Mapped[str] = mapped_column(String(80), primary_key=True)
    value: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)


async def get_value(db: AsyncSession, key: str, default: Any = None) -> Any:
    row = await db.get(SystemSetting, key)
    return default if row is None else row.value


async def set_value(db: AsyncSession, key: str, value: Any) -> None:
    row = await db.get(SystemSetting, key)
    if row is None:
        row = SystemSetting(key=key, value=value)
        db.add(row)
    else:
        row.value = value


async def update_dict(db: AsyncSession, key: str, patch: dict) -> dict:
    current = await get_value(db, key, {})
    merged = {**current, **patch}
    await set_value(db, key, merged)
    return merged


async def public_base_url(db: AsyncSession) -> str:
    brand = await get_value(db, "brand", {})
    return str(brand.get("public_base_url") or "").rstrip("/")
