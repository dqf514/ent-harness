from sqlalchemy import select

from app.modules.agent.models import AgentApproval
from app.modules.crm.models import Task
from app.modules.iam.models import User


async def _login(client, username="admin", password="admin123") -> str:
    res = await client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert res.status_code == 200
    return res.json()["access_token"]


def _h(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


async def test_agent_tools_listed_with_permission_flag(client):
    token = await _login(client)
    res = await client.get("/api/v1/agent/tools", headers=_h(token))
    assert res.status_code == 200
    names = {t["name"] for t in res.json()["items"]}
    assert {"crm_search_customers", "crm_create_task", "kb_search", "platform_whoami"} <= names
    create_task = next(t for t in res.json()["items"] if t["name"] == "crm_create_task")
    assert create_task["approval"] == "approve"
    assert create_task["allowed"] is True


async def test_agent_chat_disabled_by_default(client):
    token = await _login(client)
    res = await client.post("/api/v1/agent/chat", json={"message": "hi"}, headers=_h(token))
    assert res.status_code == 503
    assert res.json()["code"] == "agent_disabled"


async def test_agent_memory_is_per_user(client):
    admin = await _login(client)
    demo = await _login(client, "demo", "demo1234")
    saved = await client.post("/api/v1/agent/memories", json={"content": "偏好简洁的回答"}, headers=_h(admin))
    assert saved.status_code == 200
    admin_list = await client.get("/api/v1/agent/memories", headers=_h(admin))
    assert len(admin_list.json()["items"]) == 1
    demo_list = await client.get("/api/v1/agent/memories", headers=_h(demo))
    assert demo_list.json()["items"] == []


async def test_agent_approval_executes_write_tool(client, session_factory):
    token = await _login(client)
    headers = _h(token)
    customer = await client.post("/api/v1/crm/customers", json={"name": "审批测试客户"}, headers=headers)
    customer_id = customer.json()["id"]

    # 模拟 dsh MCP 写工具创建审批单（真实路径见 agent.mcp_server / agent.service.create_approval）
    async with session_factory() as db:
        admin = (await db.execute(select(User).where(User.username == "admin"))).scalar_one()
        approval = AgentApproval(
            user_id=admin.id,
            tool_name="crm_create_task",
            title="创建客户任务",
            arguments={"title": "审批通过后生成的任务", "customer_id": customer_id},
            summary="测试审批",
            status="pending",
        )
        db.add(approval)
        await db.commit()
        await db.refresh(approval)
        approval_id = approval.id

    approved = await client.post(
        f"/api/v1/agent/approvals/{approval_id}/decide", json={"approve": True}, headers=headers
    )
    assert approved.status_code == 200
    assert approved.json()["status"] == "approved"

    async with session_factory() as db:
        tasks = (await db.execute(select(Task).where(Task.customer_id == customer_id))).scalars().all()
        assert len(tasks) == 1
        assert tasks[0].title == "审批通过后生成的任务"


async def test_agent_approval_requires_permission(client, session_factory):
    admin = await _login(client)
    demo = await _login(client, "demo", "demo1234")
    async with session_factory() as db:
        admin_user = (await db.execute(select(User).where(User.username == "admin"))).scalar_one()
        approval = AgentApproval(
            user_id=admin_user.id,
            tool_name="crm_create_task",
            title="创建客户任务",
            arguments={"title": "x"},
            status="pending",
        )
        db.add(approval)
        await db.commit()
        await db.refresh(approval)
        approval_id = approval.id
    res = await client.post(
        f"/api/v1/agent/approvals/{approval_id}/decide", json={"approve": True}, headers=_h(demo)
    )
    assert res.status_code == 403
