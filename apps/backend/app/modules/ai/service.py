from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.actor import Actor
from app.core.errors import AppError
from app.core.utils import utcnow
from app.modules.ai.models import AIQuota, AIUsageEvent


@dataclass(frozen=True)
class QuotaDecision:
    allowed: bool
    reason: str = ""
    used_tokens: int = 0
    token_limit: int = 0
    used_cost: float = 0.0
    cost_limit: float = 0.0
    period: str = "monthly"


def quota_exceeded_error(decision: QuotaDecision) -> AppError:
    """把平台配额拒绝与上游模型限流区分开，供网关和 ACP 共用。"""
    usage = []
    if decision.token_limit > 0 and decision.used_tokens >= decision.token_limit:
        usage.append(f"已使用 {decision.used_tokens:,} / {decision.token_limit:,} tokens")
    if decision.cost_limit > 0 and decision.used_cost >= decision.cost_limit:
        usage.append(f"成本已使用 {decision.used_cost:.2f} / {decision.cost_limit:.2f} 元")
    detail = "；".join(usage) or "当前计费周期额度已用尽"
    period = "今日" if decision.period == "daily" else "本月"
    return AppError(
        "ai_quota_exceeded",
        f"AI {period}额度已用尽（{detail}）。切换模型不会重置个人配额；请联系管理员在「AI 管理 → 配额与限额」中调整，或等待下一计费周期。",
        429,
        {
            "reason": decision.reason,
            "period": decision.period,
            "used_tokens": decision.used_tokens,
            "token_limit": decision.token_limit,
            "used_cost": decision.used_cost,
            "cost_limit": decision.cost_limit,
        },
    )


def _period_start(period: str, now: datetime) -> datetime:
    if period == "daily":
        return now.replace(hour=0, minute=0, second=0, microsecond=0)
    return now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


async def usage_in_period(
    db: AsyncSession, user_id: str, period: str, now: datetime | None = None
) -> tuple[int, float]:
    now = now or utcnow()
    start = _period_start(period, now)
    row = (
        await db.execute(
            select(
                func.coalesce(func.sum(AIUsageEvent.total_tokens), 0),
                func.coalesce(func.sum(AIUsageEvent.cost), 0.0),
            ).where(AIUsageEvent.user_id == user_id, AIUsageEvent.created_at >= start)
        )
    ).one()
    return int(row[0] or 0), float(row[1] or 0.0)


async def check_quota(db: AsyncSession, actor: Actor) -> QuotaDecision:
    """检查用户当前周期配额。按 user → global 顺序取第一条生效策略。

    0 表示不限制。超限时按 on_exceed：deny 拒绝；warn 放行但由调用方记录。
    """
    now = utcnow()
    policies = (
        await db.execute(
            select(AIQuota).where(AIQuota.enabled.is_(True)).order_by(AIQuota.created_at)
        )
    ).scalars().all()

    def _pick(predicate) -> AIQuota | None:
        return next((p for p in policies if predicate(p)), None)

    # 优先级：个人 → 角色 → 部门 → 全局默认
    policy = _pick(lambda p: p.subject_type == "user" and p.subject_id == actor.user_id)
    if policy is None:
        policy = _pick(
            lambda p: p.subject_type == "role" and p.subject_id in (actor.role_codes or set())
        )
    if policy is None:
        policy = _pick(
            lambda p: p.subject_type == "department" and p.subject_id in (actor.department_ids or set())
        )
    if policy is None:
        policy = _pick(lambda p: p.subject_type == "global" and p.subject_id in ("*", ""))
    if policy is None:
        return QuotaDecision(allowed=True)

    used_tokens, used_cost = await usage_in_period(db, actor.user_id, policy.period, now)
    exceeded = False
    if policy.token_limit > 0 and used_tokens >= policy.token_limit:
        exceeded = True
    if policy.cost_limit > 0 and used_cost >= policy.cost_limit:
        exceeded = True
    if exceeded and policy.on_exceed == "deny":
        return QuotaDecision(
            False, "quota_exceeded", used_tokens, policy.token_limit,
            used_cost, policy.cost_limit, policy.period,
        )
    return QuotaDecision(
        True, "quota_warn" if exceeded else "", used_tokens, policy.token_limit,
        used_cost, policy.cost_limit, policy.period,
    )


async def record_usage(db: AsyncSession, event: AIUsageEvent) -> None:
    db.add(event)
    await db.commit()


async def seed_defaults(db: AsyncSession) -> None:
    """首次启动：注册内网本地模型（无需 API Key），避免开箱不可用。"""
    from app.core.config import settings
    from app.modules.ai.models import AIModel, AIProvider

    exists = (await db.execute(select(func.count(AIProvider.id)))).scalar_one()
    if exists or not settings.local_model_base_url:
        return
    provider = AIProvider(
        name="本地推理",
        kind="openai-compatible",
        base_url=settings.local_model_base_url.rstrip("/"),
        api_key_enc="",
        enabled=True,
    )
    db.add(provider)
    await db.flush()
    db.add(
        AIModel(
            provider_id=provider.id,
            model_id=settings.local_model_id,
            display_name=settings.local_model_name,
            capability="chat",
            context_window=1_048_576,
            input_price=0.0,
            output_price=0.0,
            enabled=True,
            is_default=True,
            supports_vision=True,
        )
    )
    await db.flush()
