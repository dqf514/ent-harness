from __future__ import annotations

import json
import time
import uuid
from urllib.parse import urlparse

import httpx
from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.actor import Actor
from app.core.crypto import decrypt_secret, encrypt_secret, mask_secret
from app.core.db import get_db
from app.core.errors import AppError, Forbidden
from app.modules.ai.models import AIModel, AIProvider, AIQuota, AIUsageEvent
from app.modules.ai.service import check_quota, quota_exceeded_error, record_usage
from app.modules.iam.deps import get_actor
from app.modules.iam.models import User

router = APIRouter(tags=["ai"])


class ProviderPayload(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    kind: str = "openai-compatible"
    base_url: str = ""
    api_key: str = ""
    clear_api_key: bool = False
    enabled: bool = True


class ProviderDiscoveryPayload(BaseModel):
    provider_id: str | None = None
    base_url: str = ""
    api_key: str = ""


class ModelPayload(BaseModel):
    provider_id: str | None = None
    model_id: str | None = None
    display_name: str = ""
    capability: str = "chat"
    context_window: int = 0
    input_price: float = 0.0
    output_price: float = 0.0
    enabled: bool = True
    is_default: bool = False
    supports_vision: bool = False


class QuotaPayload(BaseModel):
    subject_type: str = "user"  # user / role / department / global
    subject_id: str = "*"
    period: str = "monthly"  # daily / monthly
    token_limit: int = 0
    cost_limit: float = 0.0
    warn_ratio: float = 0.8
    on_exceed: str = "deny"  # deny / warn
    enabled: bool = True


def _provider_out(p: AIProvider) -> dict:
    return {
        "id": p.id,
        "name": p.name,
        "kind": p.kind,
        "base_url": p.base_url,
        "api_key_masked": mask_secret(p.api_key_enc),
        "has_key": bool(p.api_key_enc),
        "enabled": p.enabled,
        "created_at": p.created_at.isoformat() if p.created_at else None,
    }


def _model_out(m: AIModel, provider_name: str = "") -> dict:
    return {
        "id": m.id,
        "provider_id": m.provider_id,
        "provider": provider_name,
        "model_id": m.model_id,
        "display_name": m.display_name or m.model_id,
        "capability": m.capability,
        "context_window": m.context_window,
        "input_price": m.input_price,
        "output_price": m.output_price,
        "enabled": m.enabled,
        "is_default": m.is_default,
        "supports_vision": m.supports_vision,
    }


def _quota_out(q: AIQuota) -> dict:
    return {
        "id": q.id,
        "subject_type": q.subject_type,
        "subject_id": q.subject_id,
        "period": q.period,
        "token_limit": q.token_limit,
        "cost_limit": q.cost_limit,
        "warn_ratio": q.warn_ratio,
        "on_exceed": q.on_exceed,
        "enabled": q.enabled,
    }


@router.get("/ai/providers")
async def list_providers(
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    if not actor.can("ai.providers", "read"):
        raise Forbidden("ai.providers")
    rows = (await db.execute(select(AIProvider).order_by(AIProvider.name))).scalars().all()
    return {"items": [_provider_out(p) for p in rows]}


@router.post("/ai/providers")
async def create_provider(
    payload: ProviderPayload,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    if not actor.can("ai.providers", "edit"):
        raise Forbidden("ai.providers")
    exists = (
        await db.execute(select(AIProvider).where(AIProvider.name == payload.name))
    ).scalar_one_or_none()
    if exists is not None:
        raise AppError("provider_exists", "供应商名称已存在", 409)
    provider = AIProvider(
        name=payload.name,
        kind=payload.kind,
        base_url=payload.base_url.strip().rstrip("/"),
        api_key_enc=encrypt_secret(payload.api_key) if payload.api_key else "",
        enabled=payload.enabled,
    )
    db.add(provider)
    await db.commit()
    await db.refresh(provider)
    return _provider_out(provider)


@router.put("/ai/providers/{provider_id}")
async def update_provider(
    provider_id: str,
    payload: ProviderPayload,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    if not actor.can("ai.providers", "edit"):
        raise Forbidden("ai.providers")
    provider = await db.get(AIProvider, provider_id)
    if provider is None:
        raise AppError("not_found", "供应商不存在", 404)
    provider.name = payload.name
    provider.kind = payload.kind
    provider.base_url = payload.base_url.strip().rstrip("/")
    provider.enabled = payload.enabled
    if payload.clear_api_key:
        provider.api_key_enc = ""
    elif payload.api_key:
        provider.api_key_enc = encrypt_secret(payload.api_key)
    await db.commit()
    await db.refresh(provider)
    return _provider_out(provider)


@router.delete("/ai/providers/{provider_id}")
async def delete_provider(
    provider_id: str,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    if not actor.can("ai.providers", "edit"):
        raise Forbidden("ai.providers")
    provider = await db.get(AIProvider, provider_id)
    if provider is None:
        raise AppError("not_found", "供应商不存在", 404)
    models = (await db.execute(select(AIModel).where(AIModel.provider_id == provider_id))).scalars().all()
    if models:
        raise AppError("provider_in_use", "该供应商仍有模型，请先删除模型", 400)
    await db.delete(provider)
    await db.commit()
    return {"deleted": True}


@router.post("/ai/providers/discover")
async def discover_provider_models(
    payload: ProviderDiscoveryPayload,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    if not actor.can("ai.providers", "edit"):
        raise Forbidden("ai.providers")
    base_url = payload.base_url.strip().rstrip("/")
    api_key = payload.api_key
    if payload.provider_id:
        provider = await db.get(AIProvider, payload.provider_id)
        if provider is None:
            raise AppError("not_found", "供应商不存在", 404)
        base_url = base_url or provider.base_url
        if not api_key and provider.api_key_enc:
            api_key = decrypt_secret(provider.api_key_enc)
    parsed = urlparse(base_url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc or parsed.query or parsed.fragment or parsed.username or parsed.password:
        raise AppError("validation_error", "Base URL 必须是有效的 HTTP / HTTPS 地址，且不能包含账号、查询参数或锚点", 422)
    try:
        def safe_error(value) -> str:
            text = str(value)[:300]
            return text.replace(api_key, "***") if api_key else text

        async with httpx.AsyncClient(timeout=httpx.Timeout(12.0, connect=5.0), trust_env=False) as client:
            response = await client.get(
                f"{base_url}/models",
                headers={"Authorization": f"Bearer {api_key}"} if api_key else {},
            )
        if response.status_code >= 400:
            raise AppError("provider_discovery_failed", f"模型清单请求失败（{response.status_code}）：{safe_error(response.text)}", 502)
        data = response.json()
    except AppError:
        raise
    except (httpx.HTTPError, ValueError) as exc:
        raise AppError("provider_discovery_failed", f"无法读取模型清单：{safe_error(exc)}", 502) from exc
    raw_items = data.get("data") if isinstance(data, dict) else data
    if not isinstance(raw_items, list):
        raise AppError("provider_discovery_failed", "供应商返回的模型清单格式不兼容", 502)
    items = []
    for item in raw_items[:500]:
        if not isinstance(item, dict) or not item.get("id"):
            continue
        model_id = str(item["id"])
        items.append({
            "id": model_id,
            "display_name": str(item.get("display_name") or item.get("name") or model_id),
            "owned_by": str(item.get("owned_by") or ""),
            "context_window": int(item.get("context_window") or item.get("context_length") or 0),
        })
    return {"items": items, "base_url": base_url}


def _validate_capability(value: str) -> None:
    if value not in ("chat", "agent", "embed", "rerank", "vision", "asr", "tts", "image"):
        raise AppError("validation_error", "模型用途无效", 422)


async def _clear_other_defaults(db: AsyncSession, provider_id: str, capability: str, exclude_id: str = "") -> None:
    stmt = AIModel.__table__.update().where(
        AIModel.provider_id == provider_id,
        AIModel.capability == capability,
        AIModel.is_default.is_(True),
    )
    if exclude_id:
        stmt = stmt.where(AIModel.id != exclude_id)
    await db.execute(stmt.values(is_default=False))


@router.get("/ai/models")
async def list_models(
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    rows = (
        await db.execute(
            select(AIModel, AIProvider.name)
            .join(AIProvider, AIProvider.id == AIModel.provider_id)
            .order_by(AIModel.capability, AIModel.display_name)
        )
    ).all()
    # 普通成员只需看到启用的模型；管理员看全部
    if not actor.is_system_admin and not actor.can("ai.models", "read"):
        rows = [(m, n) for m, n in rows if m.enabled and m.is_default or (m.enabled and m.capability == "chat")]
    return {"items": [_model_out(m, name) for m, name in rows]}


@router.post("/ai/models")
async def create_model(
    payload: ModelPayload,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    if not actor.can("ai.models", "edit"):
        raise Forbidden("ai.models")
    if not payload.provider_id or not payload.model_id:
        raise AppError("validation_error", "provider_id 与 model_id 必填", 422)
    _validate_capability(payload.capability)
    provider = await db.get(AIProvider, payload.provider_id)
    if provider is None:
        raise AppError("not_found", "供应商不存在", 404)
    model = AIModel(
        provider_id=payload.provider_id,
        model_id=payload.model_id,
        display_name=payload.display_name or payload.model_id,
        capability=payload.capability,
        context_window=payload.context_window,
        input_price=payload.input_price,
        output_price=payload.output_price,
        enabled=payload.enabled,
        is_default=payload.is_default,
        supports_vision=payload.supports_vision or payload.capability == "vision",
    )
    if payload.is_default:
        await _clear_other_defaults(db, payload.provider_id, payload.capability)
    db.add(model)
    await db.commit()
    await db.refresh(model)
    return _model_out(model, provider.name)


@router.patch("/ai/models/{model_pk}")
async def update_model(
    model_pk: str,
    payload: ModelPayload,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    if not actor.can("ai.models", "edit"):
        raise Forbidden("ai.models")
    model = await db.get(AIModel, model_pk)
    if model is None:
        raise AppError("not_found", "模型不存在", 404)
    data = payload.model_dump(exclude_unset=True)
    for field in (
        "model_id",
        "display_name",
        "capability",
        "context_window",
        "input_price",
        "output_price",
        "enabled",
        "is_default",
        "supports_vision",
    ):
        if field in data and data[field] is not None:
            setattr(model, field, data[field])
    if model.capability == "vision":
        model.supports_vision = True
    _validate_capability(model.capability)
    if model.is_default:
        await _clear_other_defaults(db, model.provider_id, model.capability, model.id)
    await db.commit()
    await db.refresh(model)
    provider = await db.get(AIProvider, model.provider_id)
    return _model_out(model, provider.name if provider else "")


@router.delete("/ai/models/{model_pk}")
async def delete_model(
    model_pk: str,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    if not actor.can("ai.models", "edit"):
        raise Forbidden("ai.models")
    model = await db.get(AIModel, model_pk)
    if model is None:
        raise AppError("not_found", "模型不存在", 404)
    await db.delete(model)
    await db.commit()
    return {"deleted": True}


@router.get("/ai/quotas")
async def list_quotas(
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    if not actor.can("ai.quota", "read"):
        raise Forbidden("ai.quota")
    rows = (await db.execute(select(AIQuota).order_by(AIQuota.subject_type, AIQuota.created_at))).scalars().all()
    return {"items": [_quota_out(q) for q in rows]}


@router.post("/ai/quotas")
async def create_quota(
    payload: QuotaPayload,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    if not actor.can("ai.quota", "edit"):
        raise Forbidden("ai.quota")
    if payload.subject_type not in ("user", "role", "department", "global"):
        raise AppError("validation_error", "无效的 subject_type", 422)
    quota = AIQuota(
        subject_type=payload.subject_type,
        subject_id=payload.subject_id,
        period=payload.period if payload.period in ("daily", "monthly") else "monthly",
        token_limit=payload.token_limit,
        cost_limit=payload.cost_limit,
        warn_ratio=payload.warn_ratio,
        on_exceed=payload.on_exceed if payload.on_exceed in ("deny", "warn") else "deny",
        enabled=payload.enabled,
    )
    db.add(quota)
    await db.commit()
    await db.refresh(quota)
    return _quota_out(quota)


@router.put("/ai/quotas/{quota_id}")
async def update_quota(
    quota_id: str,
    payload: QuotaPayload,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    if not actor.can("ai.quota", "edit"):
        raise Forbidden("ai.quota")
    quota = await db.get(AIQuota, quota_id)
    if quota is None:
        raise AppError("not_found", "配额策略不存在", 404)
    quota.subject_type = payload.subject_type
    quota.subject_id = payload.subject_id
    quota.period = payload.period
    quota.token_limit = payload.token_limit
    quota.cost_limit = payload.cost_limit
    quota.warn_ratio = payload.warn_ratio
    quota.on_exceed = payload.on_exceed
    quota.enabled = payload.enabled
    await db.commit()
    await db.refresh(quota)
    return _quota_out(quota)


@router.delete("/ai/quotas/{quota_id}")
async def delete_quota(
    quota_id: str,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    if not actor.can("ai.quota", "edit"):
        raise Forbidden("ai.quota")
    quota = await db.get(AIQuota, quota_id)
    if quota is None:
        raise AppError("not_found", "配额策略不存在", 404)
    await db.delete(quota)
    await db.commit()
    return {"deleted": True}


@router.get("/ai/usage/summary")
async def usage_summary(
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    if not actor.can("ai.usage", "read"):
        raise Forbidden("ai.usage")
    total = (
        await db.execute(
            select(
                func.count(AIUsageEvent.id),
                func.coalesce(func.sum(AIUsageEvent.total_tokens), 0),
                func.coalesce(func.sum(AIUsageEvent.cost), 0.0),
            )
        )
    ).one()
    return {
        "requests": int(total[0] or 0),
        "total_tokens": int(total[1] or 0),
        "total_cost": round(float(total[2] or 0.0), 4),
    }


@router.get("/ai/usage/events")
async def usage_events(
    limit: int = 50,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """最近调用明细（管理端）。"""
    if not actor.can("ai.usage", "read"):
        raise Forbidden("ai.usage")
    rows = (
        await db.execute(
            select(AIUsageEvent, User.username, User.display_name)
            .outerjoin(User, User.id == AIUsageEvent.user_id)
            .order_by(AIUsageEvent.created_at.desc())
            .limit(min(max(limit, 1), 200))
        )
    ).all()
    return {
        "items": [
            {
                "id": e.id,
                "user": display_name or username or "未知",
                "module": e.module,
                "model": e.model,
                "prompt_tokens": e.prompt_tokens,
                "completion_tokens": e.completion_tokens,
                "total_tokens": e.total_tokens,
                "cost": e.cost,
                "latency_ms": e.latency_ms,
                "status": e.status,
                "error": e.error,
                "created_at": e.created_at.isoformat() if e.created_at else None,
            }
            for e, username, display_name in rows
        ]
    }


@router.get("/ai/dashboard")
async def dashboard(
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """AI 管理概览：总量、按模型、按用户 Top、失败率。"""
    if not actor.can("ai.usage", "read"):
        raise Forbidden("ai.usage")
    total = (
        await db.execute(
            select(
                func.count(AIUsageEvent.id),
                func.coalesce(func.sum(AIUsageEvent.total_tokens), 0),
                func.coalesce(func.sum(AIUsageEvent.cost), 0.0),
            )
        )
    ).one()
    failed = (
        await db.execute(select(func.count(AIUsageEvent.id)).where(AIUsageEvent.status == "failed"))
    ).scalar_one()
    by_model_rows = (
        await db.execute(
            select(
                AIUsageEvent.model,
                func.count(AIUsageEvent.id),
                func.coalesce(func.sum(AIUsageEvent.total_tokens), 0),
                func.coalesce(func.sum(AIUsageEvent.cost), 0.0),
            )
            .group_by(AIUsageEvent.model)
            .order_by(func.coalesce(func.sum(AIUsageEvent.total_tokens), 0).desc())
            .limit(8)
        )
    ).all()
    by_user_rows = (
        await db.execute(
            select(
                AIUsageEvent.user_id,
                User.username,
                User.display_name,
                func.count(AIUsageEvent.id),
                func.coalesce(func.sum(AIUsageEvent.total_tokens), 0),
                func.coalesce(func.sum(AIUsageEvent.cost), 0.0),
            )
            .outerjoin(User, User.id == AIUsageEvent.user_id)
            .group_by(AIUsageEvent.user_id, User.username, User.display_name)
            .order_by(func.coalesce(func.sum(AIUsageEvent.total_tokens), 0).desc())
            .limit(8)
        )
    ).all()
    return {
        "requests": int(total[0] or 0),
        "total_tokens": int(total[1] or 0),
        "total_cost": round(float(total[2] or 0.0), 4),
        "failed": int(failed or 0),
        "by_model": [
            {
                "model": row[0] or "unknown",
                "requests": int(row[1] or 0),
                "tokens": int(row[2] or 0),
                "cost": round(float(row[3] or 0.0), 4),
            }
            for row in by_model_rows
        ],
        "by_user": [
            {
                "user_id": row[0],
                "username": row[1] or "未知",
                "display_name": row[2] or row[1] or "未知",
                "requests": int(row[3] or 0),
                "tokens": int(row[4] or 0),
                "cost": round(float(row[5] or 0.0), 4),
            }
            for row in by_user_rows
        ],
    }


@router.post("/ai/gateway/v1/chat/completions")
async def chat_completions_gateway(
    payload: dict,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
):
    """统一 AI 网关（OpenAI 兼容）：鉴权 → 配额 → 转发（流式/非流式）→ 计量。

    平台内模块与 dsh Agent 的模型调用都走这里；dsh 的 provider baseURL 指向本网关。
    """
    if not actor.can("ai.gateway", "read"):
        raise Forbidden("ai.gateway")

    decision = await check_quota(db, actor)
    if not decision.allowed:
        raise quota_exceeded_error(decision)

    model_name = str(payload.get("model") or "")
    row = (
        await db.execute(
            select(AIModel, AIProvider)
            .join(AIProvider, AIProvider.id == AIModel.provider_id)
            .where(AIModel.model_id == model_name, AIModel.enabled.is_(True), AIProvider.enabled.is_(True))
            .limit(1)
        )
    ).first()
    if row is None:
        raise AppError("ai_model_not_found", f"模型未注册或已停用：{model_name}", 404)
    model, provider = row

    api_key = decrypt_secret(provider.api_key_enc) if provider.api_key_enc else ""
    upstream_headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    body = {**payload, "model": model.model_id}
    upstream_url = f"{provider.base_url.rstrip('/')}/chat/completions"
    request_id = uuid.uuid4().hex

    if payload.get("stream"):
        async def sse_forward():
            started = time.perf_counter()
            status = "success"
            error = ""
            usage = {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
            line_buffer = ""
            try:
                async with httpx.AsyncClient(
                    timeout=httpx.Timeout(600.0, connect=10.0), trust_env=False
                ) as client:
                    async with client.stream("POST", upstream_url, headers=upstream_headers, json=body) as response:
                        if response.status_code >= 400:
                            raw = await response.aread()
                            status = "failed"
                            error = raw[:400].decode("utf-8", "replace")
                            yield raw
                        else:
                            async for piece in response.aiter_bytes():
                                yield piece
                                line_buffer += piece.decode("utf-8", "ignore")
                                while "\n" in line_buffer:
                                    line, line_buffer = line_buffer.split("\n", 1)
                                    line = line.strip()
                                    if line.startswith("data: ") and '"usage"' in line:
                                        try:
                                            obj = json.loads(line[6:])
                                            u = obj.get("usage") or {}
                                            if u.get("total_tokens") is not None:
                                                usage = {
                                                    "prompt_tokens": int(u.get("prompt_tokens") or 0),
                                                    "completion_tokens": int(u.get("completion_tokens") or 0),
                                                    "total_tokens": int(u.get("total_tokens") or 0),
                                                }
                                        except Exception:  # noqa: BLE001
                                            pass
            except httpx.HTTPError as exc:
                status = "failed"
                error = str(exc)[:400]
            finally:
                elapsed_ms = int((time.perf_counter() - started) * 1000)
                cost = (
                    usage["prompt_tokens"] * model.input_price
                    + usage["completion_tokens"] * model.output_price
                ) / 1_000_000
                from app.core.db import session_scope

                try:
                    async with session_scope() as session:
                        session.add(
                            AIUsageEvent(
                                user_id=actor.user_id,
                                module="gateway",
                                purpose=str(payload.get("user") or ""),
                                provider=provider.name,
                                model=model.model_id,
                                capability=model.capability,
                                prompt_tokens=usage["prompt_tokens"],
                                completion_tokens=usage["completion_tokens"],
                                total_tokens=usage["total_tokens"],
                                cost=round(cost, 6),
                                latency_ms=elapsed_ms,
                                status=status,
                                error=error,
                                request_id=request_id,
                            )
                        )
                        await session.commit()
                except Exception:  # noqa: BLE001 — 计量失败不影响流式响应
                    pass

        return StreamingResponse(sse_forward(), media_type="text/event-stream")

    started = time.perf_counter()
    status = "success"
    error = ""
    usage = {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(300.0, connect=10.0), trust_env=False) as client:
            response = await client.post(upstream_url, headers=upstream_headers, json=body)
        if response.status_code >= 400:
            status = "failed"
            error = response.text[:400]
        data = response.json() if response.headers.get("content-type", "").startswith("application/json") else {}
        usage = {
            "prompt_tokens": int((data.get("usage") or {}).get("prompt_tokens") or 0),
            "completion_tokens": int((data.get("usage") or {}).get("completion_tokens") or 0),
            "total_tokens": int((data.get("usage") or {}).get("total_tokens") or 0),
        }
        elapsed_ms = int((time.perf_counter() - started) * 1000)
        cost = (
            usage["prompt_tokens"] * model.input_price + usage["completion_tokens"] * model.output_price
        ) / 1_000_000
        await record_usage(
            db,
            AIUsageEvent(
                user_id=actor.user_id,
                module="gateway",
                purpose=str(payload.get("user") or ""),
                provider=provider.name,
                model=model.model_id,
                capability=model.capability,
                prompt_tokens=usage["prompt_tokens"],
                completion_tokens=usage["completion_tokens"],
                total_tokens=usage["total_tokens"],
                cost=round(cost, 6),
                latency_ms=elapsed_ms,
                status=status,
                error=error,
                request_id=request_id,
            ),
        )
        return JSONResponse(data if data else {"detail": error or "upstream error"}, status_code=response.status_code)
    except httpx.HTTPError as exc:
        elapsed_ms = int((time.perf_counter() - started) * 1000)
        await record_usage(
            db,
            AIUsageEvent(
                user_id=actor.user_id,
                module="gateway",
                provider=provider.name,
                model=model.model_id,
                capability=model.capability,
                latency_ms=elapsed_ms,
                status="failed",
                error=str(exc)[:400],
                request_id=request_id,
            ),
        )
        raise AppError("ai_upstream_error", f"模型服务调用失败：{exc}", 502) from exc
