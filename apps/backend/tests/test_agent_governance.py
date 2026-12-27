"""dsh 模型身份、Agent 用途选择与令牌版本治理测试。"""
import asyncio

from sqlalchemy import select

from app.core.security import decode_access_token
from app.core.config import settings
from app.modules.agent.runtime import bridge
from app.modules.ai.models import AIModel, AIProvider, AIQuota, AIUsageEvent
from app.modules.iam.models import User


async def test_interrupted_turn_recovery(client, session_factory):
    from app.modules.agent.conversation_service import recover_interrupted_turns
    from app.modules.agent.models import AgentMessage

    login = await client.post("/api/v1/auth/login", json={"username": "admin", "password": "admin123"})
    token = login.json()["access_token"]
    created = await client.post("/api/v1/agent/conversations", json={}, headers={"Authorization": f"Bearer {token}"})
    conversation_id = created.json()["conversation"]["id"]
    async with session_factory() as db:
        db.add(AgentMessage(conversation_id=conversation_id, role="assistant", status="running"))
        await db.commit()
        await recover_interrupted_turns(db)
        await db.commit()
        interrupted = (await db.execute(select(AgentMessage))).scalar_one()
        assert interrupted.status == "failed"
        assert "服务重启" in interrupted.error
    started = await client.post(f"/api/v1/agent/conversations/{conversation_id}/turns", json={"message": "重新开始"}, headers={"Authorization": f"Bearer {token}"})
    assert started.status_code == 200


async def test_dsh_model_token_uses_actual_user_and_agent_purpose(client, session_factory):
    async with session_factory() as db:
        user = (await db.execute(select(User).where(User.username == "admin"))).scalar_one()
        provider = (await db.execute(select(AIProvider))).scalars().first()
        if provider is None:
            provider = AIProvider(name="测试供应商", base_url="http://localhost:8000/api/v1/ai/gateway/v1")
            db.add(provider)
            await db.flush()
        db.add(AIModel(
            provider_id=provider.id,
            model_id="agent-special-model",
            display_name="Agent 专用模型",
            capability="agent",
            enabled=True,
            is_default=True,
        ))
        await db.commit()
        model, _base_url, credential = await bridge._resolve_chat_model(user)
        assert model == "agent-special-model"
        payload = decode_access_token(credential)
        assert payload["sub"] == user.id
        assert payload["sv"] == user.session_version
        assert payload["typ"] == "dsh-gateway"


async def test_quota_denial_is_not_misreported_as_model_rate_limit(client, session_factory, monkeypatch):
    """平台配额在 ACP 前失败，不做模型重试，并保留真实用量与处理入口。"""
    monkeypatch.setattr(settings, "dsh_agent_enabled", True)
    checked_models = []

    async with session_factory() as db:
        user = (await db.execute(select(User).where(User.username == "admin"))).scalar_one()
        provider = AIProvider(name="配额诊断供应商", base_url="http://127.0.0.1:8082/v1", enabled=True)
        db.add(provider)
        await db.flush()
        db.add(AIModel(
            provider_id=provider.id, model_id="quota-model", capability="chat",
            enabled=True, is_default=True,
        ))
        db.add(AIQuota(
            subject_type="global", subject_id="*", period="monthly",
            token_limit=100, on_exceed="deny", enabled=True,
        ))
        db.add(AIUsageEvent(user_id=user.id, module="gateway", total_tokens=120, request_id="quota-test"))
        await db.commit()

    async def checked_new_session(user, _conversation_id="", model_id=""):
        checked_models.append(model_id)
        await bridge._resolve_chat_model(user, model_id)
        raise AssertionError("超额时不应创建 ACP 会话")

    monkeypatch.setattr(bridge, "new_session", checked_new_session)
    login = await client.post("/api/v1/auth/login", json={"username": "admin", "password": "admin123"})
    token = login.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    gateway = await client.post(
        "/api/v1/ai/gateway/v1/chat/completions",
        json={"model": "quota-model", "messages": [{"role": "user", "content": "你好"}]},
        headers=headers,
    )
    assert gateway.status_code == 429
    assert gateway.json()["code"] == "ai_quota_exceeded"
    assert gateway.json()["detail"]["used_tokens"] == 120
    assert "100 tokens" in gateway.json()["message"]

    created = await client.post("/api/v1/agent/conversations", json={"model_id": ""}, headers=headers)
    conversation_id = created.json()["conversation"]["id"]
    started = await client.post(
        f"/api/v1/agent/conversations/{conversation_id}/turns",
        json={"message": "你好", "model_id": ""}, headers=headers,
    )
    assert started.status_code == 200
    for _ in range(100):
        detail = await client.get(f"/api/v1/agent/conversations/{conversation_id}", headers=headers)
        assistant = detail.json()["messages"][-1]
        if assistant["status"] != "running":
            break
        await asyncio.sleep(0.025)
    assert assistant["status"] == "failed"
    assert "AI 本月额度已用尽" in assistant["error"]
    assert "120 / 100 tokens" in assistant["error"]
    assert "模型服务当前繁忙" not in assistant["error"]
    assert checked_models == ["quota-model"]
