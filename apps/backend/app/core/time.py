from datetime import date, datetime
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.settings_store import get_value


async def business_today(db: AsyncSession) -> date:
    """按企业配置时区计算业务日；审计时间戳仍统一使用 UTC。"""
    brand = await get_value(db, "brand", {})
    timezone = brand.get("timezone") or "Asia/Shanghai"
    try:
        zone = ZoneInfo(timezone)
    except Exception:
        zone = ZoneInfo("Asia/Shanghai")
    return datetime.now(zone).date()
