"""AI 会话持久化、后台执行、附件和反馈测试。"""
import asyncio
import logging
logging.getLogger("httpx").setLevel(logging.ERROR)
from io import BytesIO

from PIL import Image

from app.core.config import settings
from app.modules.agent.runtime import bridge


async def _login(client, username="admin", password="admin123"):
    result = await client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert result.status_code == 200
    return result.json()["access_token"]


def _h(token):
    return {"Authorization": f"Bearer {token}"}


def _mock_dsh(monkeypatch, captured):
    monkeypatch.setattr(settings, "dsh_agent_enabled", True)
    monkeypatch.setattr(bridge, "_model_supports_vision", True)

    async def new_session(_user, _conversation_id="", _model_id=""):
        return "dsh-conversation-test"

    async def resume_session(_user, _session_id, _conversation_id="", _model_id=""):
        return None

    async def run_turn(_user, _session_id, blocks, _model_id=""):
        captured.append(blocks)
        yield {"kind": "event", "event": {"session_update": "tool_call", "tool_call_id": "call-people", "title": "people_stats", "status": "completed", "content": [{"text": "在职员工 3 人"}]}}
        await asyncio.sleep(0.05)
        yield {"kind": "event", "event": {"session_update": "usage_update", "used": 18900, "size": 131072}}
        yield {"kind": "event", "event": {"session_update": "agent_message_chunk", "content": {"type": "text", "text": "目前共有 3 名在职员工。"}}}
        yield {"kind": "done", "final_response": "目前共有 3 名在职员工。"}

    monkeypatch.setattr(bridge, "new_session", new_session)
    monkeypatch.setattr(bridge, "resume_session", resume_session)
    monkeypatch.setattr(bridge, "run_turn", run_turn)


async def _wait_done(client, conversation_id, token):
    for _ in range(200):
        detail = await client.get(f"/api/v1/agent/conversations/{conversation_id}", headers=_h(token))
        assert detail.status_code == 200, detail.text
        if detail.json()["messages"][-1]["status"] in ("done", "failed"):
            # 状态可能先于成果/记忆收尾被 autoflush；等待后台任务真正结束，
            # 避免下一条发送与任务尾部之间形成测试竞态。
            from app.modules.agent.conversation_service import _tasks

            task = _tasks.get(detail.json()["messages"][-1]["id"])
            if task is None or task.done():
                return detail.json()
        await asyncio.sleep(0.05)
    from app.modules.agent.conversation_service import _tasks

    raise AssertionError(f"后台会话执行未完成：status={detail.json()['messages'][-1]['status']}, task={_tasks.get(detail.json()['messages'][-1]['id'])!r}")


async def test_conversation_persists_background_turn_usage_and_feedback(client, monkeypatch):
    captured = []
    _mock_dsh(monkeypatch, captured)
    admin = await _login(client)
    created = await client.post("/api/v1/agent/conversations", json={"model_id": "test-model"}, headers=_h(admin))
    assert created.status_code == 200
    conversation_id = created.json()["conversation"]["id"]
    started = await client.post(f"/api/v1/agent/conversations/{conversation_id}/turns", json={"message": "我们目前有几名员工", "goals": []}, headers=_h(admin))
    assert started.status_code == 200, started.text
    detail = await _wait_done(client, conversation_id, admin)
    assert len(detail["messages"]) == 2
    assistant = detail["messages"][1]
    assert assistant["content"] == "目前共有 3 名在职员工。"
    assert assistant["status"] == "done"
    assert assistant["usage"]["used"] == 18900
    assert assistant["activities"][0]["title"] == "people_stats"
    assert detail["conversation"]["title"] == "我们目前有几名员工"
    prompt = captured[0][0].text
    assert "我们目前有几名员工" in prompt
    assert "WorkSpace 内置工具" in prompt

    listed = await client.get("/api/v1/agent/conversations", headers=_h(admin))
    assert listed.json()["items"][0]["preview"] == "目前共有 3 名在职员工。"
    feedback = await client.post(f"/api/v1/agent/messages/{assistant['id']}/feedback", json={"rating": 1}, headers=_h(admin))
    assert feedback.status_code == 200
    assert feedback.json()["feedback"] == 1

    demo = await _login(client, "demo", "demo1234")
    forbidden = await client.get(f"/api/v1/agent/conversations/{conversation_id}", headers=_h(demo))
    assert forbidden.status_code == 404


async def test_conversation_pdf_text_image_and_attachment_egress(client, monkeypatch, tmp_path):
    captured = []
    _mock_dsh(monkeypatch, captured)
    admin = await _login(client)
    created = await client.post("/api/v1/agent/conversations", json={}, headers=_h(admin))
    conversation_id = created.json()["conversation"]["id"]
    image = BytesIO()
    Image.new("RGB", (32, 32), "white").save(image, format="PNG")
    uploaded = await client.post(
        f"/api/v1/agent/conversations/{conversation_id}/attachments",
        files=[
            ("files", ("员工制度.txt", "报销需要主管审批".encode(), "text/plain")),
            ("files", ("截图.png", image.getvalue(), "image/png")),
        ],
        headers=_h(admin),
    )
    assert uploaded.status_code == 200, uploaded.text
    items = uploaded.json()["items"]
    assert all(item["visibility"] == "owner" for item in items)
    started = await client.post(
        f"/api/v1/agent/conversations/{conversation_id}/turns",
        json={"message": "分析附件", "attachment_ids": [item["id"] for item in items]},
        headers=_h(admin),
    )
    assert started.status_code == 200
    detail = await _wait_done(client, conversation_id, admin)
    assert detail["messages"][0]["attachments"][0]["url"]
    blocks = captured[0]
    assert blocks[0].text.find("报销需要主管审批") >= 0
    assert any(getattr(block, "type", "") == "image" for block in blocks[1:])

    monkeypatch.setattr(bridge, "_model_egress", "external")
    denied = await client.post(
        f"/api/v1/agent/conversations/{conversation_id}/turns",
        json={"message": "再次分析", "attachment_ids": [items[0]["id"]]},
        headers=_h(admin),
    )
    assert denied.status_code == 200
    failed = await _wait_done(client, conversation_id, admin)
    assert failed["messages"][-1]["status"] == "failed"
    assert "未允许发送给外部模型" in failed["messages"][-1]["error"]


async def test_auto_model_fallback_only_before_output(client, session_factory, monkeypatch):
    from app.modules.ai.models import AIModel, AIProvider

    async with session_factory() as db:
        provider = AIProvider(name="自动切换测试供应商", base_url="http://127.0.0.1:8082/v1", enabled=True)
        db.add(provider)
        await db.flush()
        db.add_all([
            AIModel(provider_id=provider.id, model_id="unavailable-model", capability="chat", enabled=True, is_default=True),
            AIModel(provider_id=provider.id, model_id="working-model", capability="chat", enabled=True, is_default=False),
        ])
        await db.commit()
    used = []
    _mock_dsh(monkeypatch, [])
    async def run_turn(_user, _session_id, blocks, model_id=""):
        used.append(model_id)
        if model_id == "unavailable-model":
            yield {"kind": "error", "detail": "turn failed: 429 status code"}
        else:
            yield {"kind": "event", "event": {"session_update": "agent_message_chunk", "content": {"type": "text", "text": "备用模型已完成"}}}
            yield {"kind": "done", "final_response": "备用模型已完成"}
    monkeypatch.setattr(bridge, "run_turn", run_turn)
    token = await _login(client)
    created = await client.post("/api/v1/agent/conversations", json={"model_id": ""}, headers=_h(token))
    conversation_id = created.json()["conversation"]["id"]
    started = await client.post(f"/api/v1/agent/conversations/{conversation_id}/turns", json={"message": "测试自动切换"}, headers=_h(token))
    assert started.status_code == 200
    detail = await _wait_done(client, conversation_id, token)
    assert used == ["unavailable-model", "unavailable-model", "working-model"], detail["messages"][-1]
    assert detail["messages"][-1]["status"] == "done"
    assert detail["messages"][-1]["content"] == "备用模型已完成"
    assert detail["messages"][-1]["usage"]["model_id"] == "working-model"


async def test_single_model_429_explains_missing_fallback(client, session_factory, monkeypatch):
    from app.modules.ai.models import AIModel, AIProvider

    async with session_factory() as db:
        provider = AIProvider(name="单模型限流供应商", base_url="http://127.0.0.1:8082/v1", enabled=True)
        db.add(provider)
        await db.flush()
        db.add(AIModel(provider_id=provider.id, model_id="only-model", capability="chat", enabled=True, is_default=True))
        await db.commit()
    used = []
    _mock_dsh(monkeypatch, [])
    async def run_turn(_user, _session_id, _blocks, model_id=""):
        used.append(model_id)
        yield {"kind": "error", "detail": "turn failed: 429 status code"}
    monkeypatch.setattr(bridge, "run_turn", run_turn)
    token = await _login(client)
    created = await client.post("/api/v1/agent/conversations", json={"model_id": ""}, headers=_h(token))
    conversation_id = created.json()["conversation"]["id"]
    await client.post(f"/api/v1/agent/conversations/{conversation_id}/turns", json={"message": "触发限流"}, headers=_h(token))
    detail = await _wait_done(client, conversation_id, token)
    assert used == ["only-model", "only-model"]
    assert detail["messages"][-1]["status"] == "failed"
    assert "只有 1 个启用模型" in detail["messages"][-1]["error"]


async def test_stop_cancels_acp_and_persists_stopped_status(client, monkeypatch):
    started_event = asyncio.Event()
    cancelled_event = asyncio.Event()
    _mock_dsh(monkeypatch, [])
    async def run_turn(_user, _session_id, _blocks, _model_id=""):
        started_event.set()
        try:
            await asyncio.sleep(30)
            yield {"kind": "done", "final_response": "不应到达"}
        finally:
            cancelled_event.set()
    monkeypatch.setattr(bridge, "run_turn", run_turn)
    token = await _login(client)
    created = await client.post("/api/v1/agent/conversations", json={}, headers=_h(token))
    conversation_id = created.json()["conversation"]["id"]
    await client.post(f"/api/v1/agent/conversations/{conversation_id}/turns", json={"message": "长时间研究"}, headers=_h(token))
    await asyncio.wait_for(started_event.wait(), timeout=2)
    stopped = await client.post(f"/api/v1/agent/conversations/{conversation_id}/stop", headers=_h(token))
    assert stopped.status_code == 200 and stopped.json()["status"] == "stopping"
    await asyncio.wait_for(cancelled_event.wait(), timeout=2)
    for _ in range(80):
        detail = await client.get(f"/api/v1/agent/conversations/{conversation_id}", headers=_h(token))
        if detail.json()["messages"][-1]["status"] == "stopped":
            break
        await asyncio.sleep(0.05)
    assert detail.json()["messages"][-1]["status"] == "stopped"
    assert detail.json()["messages"][-1]["error"] == "用户已停止本次工作"


async def test_missing_conversation_does_not_leave_assistant_running(client, session_factory):
    from sqlalchemy import select

    from app.modules.agent.conversation_service import _execute_turn
    from app.modules.agent.models import AgentMessage
    from app.modules.iam.models import User

    async with session_factory() as db:
        user = (await db.execute(select(User).where(User.username == "admin"))).scalar_one()
        assistant = AgentMessage(conversation_id="missing-conversation", role="assistant", status="running")
        db.add(assistant)
        await db.commit()
        assistant_id = assistant.id
        await _execute_turn("missing-conversation", "missing-user-message", assistant_id, user.id)
    async with session_factory() as db:
        saved = await db.get(AgentMessage, assistant_id)
        assert saved.status == "failed"
        assert "记录不可用" in saved.error
