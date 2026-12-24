"""聊天实时推送与组织可编辑接口的集成测试。"""
from fastapi.testclient import TestClient

from app.core import db as db_module
from app.core.db import get_db
from app.main import create_app


def _login(client: TestClient, username: str, password: str) -> tuple[str, dict]:
    res = client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert res.status_code == 200
    data = res.json()
    return data["access_token"], data["actor"]


def _h(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def test_chat_websocket_push_between_users(session_factory):
    db_module.SessionLocal = session_factory

    async def override_db():
        async with session_factory() as session:
            yield session

    app = create_app()
    app.dependency_overrides[get_db] = override_db
    # lifespan 在 main.py 导入时绑定了 init_db/SessionLocal，测试需同步替换它们
    import app.main as main_module

    main_module.SessionLocal = session_factory
    import importlib

    platform_router_module = importlib.import_module("app.modules.platform.router")

    platform_router_module.SessionLocal = session_factory
    assert platform_router_module.SessionLocal is session_factory
    assert main_module.SessionLocal is session_factory
    assert platform_router_module.realtime.__globals__["SessionLocal"] is session_factory

    async def skip_init_db():
        return None

    main_module.init_db = skip_init_db
    iam_router_module = importlib.import_module("app.modules.iam.router")

    async def skip_captcha(_db, _captcha_id, _answer):
        return None

    iam_router_module.verify_captcha = skip_captcha
    with TestClient(app) as tc:
        admin_token, admin = _login(tc, "admin", "admin123")
        demo_token, demo = _login(tc, "demo", "demo1234")
        conv = tc.post(
            "/api/v1/chat/conversations/direct", json={"user_id": demo["user_id"]}, headers=_h(admin_token)
        ).json()
        with tc.websocket_connect(f"/api/v1/realtime?token={admin_token}") as admin_ws, tc.websocket_connect(
            f"/api/v1/realtime?token={demo_token}"
        ) as demo_ws:
            assert admin_ws.receive_json()["type"] == "connected"
            assert demo_ws.receive_json()["type"] == "connected"
            sent = tc.post(
                f"/api/v1/chat/conversations/{conv['id']}/messages",
                json={"content": "实时测试消息", "reply_to_id": None},
                headers=_h(admin_token),
            )
            assert sent.status_code == 200
            event = demo_ws.receive_json()
            assert event["type"] == "chat.message"
            assert event["conversation_id"] == conv["id"]
            assert event["message"]["content"] == "实时测试消息"
            # 同一会话内发出已读回执，发送方收到对应事件
            tc.post(f"/api/v1/chat/conversations/{conv['id']}/read", headers=_h(demo_token))
            self_event = admin_ws.receive_json()
            assert self_event["type"] == "chat.message"
            read_event = admin_ws.receive_json()
            assert read_event["type"] == "chat.read"
            assert read_event["user_id"] == demo["user_id"]


async def test_org_full_crud_and_guards(client):
    admin_token = (await client.post("/api/v1/auth/login", json={"username": "admin", "password": "admin123"})).json()[
        "access_token"
    ]
    headers = _h(admin_token)

    company = await client.post("/api/v1/iam/org/companies", json={"name": "测试集团", "code": "TEST"}, headers=headers)
    assert company.status_code == 200
    company_id = company.json()["id"]
    dept = await client.post(
        "/api/v1/iam/org/departments", json={"company_id": company_id, "name": "技术中心"}, headers=headers
    )
    assert dept.status_code == 200
    dept_id = dept.json()["id"]
    child = await client.post(
        "/api/v1/iam/org/departments",
        json={"company_id": company_id, "name": "研发一部", "parent_id": dept_id},
        headers=headers,
    )
    assert child.status_code == 200
    child_id = child.json()["id"]

    # 部门树不允许形成循环
    cycle = await client.put(
        f"/api/v1/iam/org/departments/{dept_id}",
        json={"name": "技术中心", "parent_id": child_id, "sort_order": 0, "is_active": True},
        headers=headers,
    )
    assert cycle.status_code == 422

    # 分配人员与唯一性校验
    users = (await client.get("/api/v1/iam/users", headers=headers)).json()["items"]
    demo = next(u for u in users if u["username"] == "demo")
    assigned = await client.post(
        "/api/v1/iam/org/memberships",
        json={"company_id": company_id, "department_id": child_id, "user_id": demo["id"], "is_primary": True},
        headers=headers,
    )
    assert assigned.status_code == 200
    duplicate = await client.post(
        "/api/v1/iam/org/memberships",
        json={"company_id": company_id, "department_id": child_id, "user_id": demo["id"]},
        headers=headers,
    )
    assert duplicate.status_code == 409

    org = (await client.get("/api/v1/iam/org", headers=headers)).json()
    assert any(c["name"] == "测试集团" for c in org["companies"])
    assert any(m["user_id"] == demo["id"] and m["is_primary"] for m in org["memberships"])

    # 有人与有子部门的节点不能误删
    blocked = await client.delete(f"/api/v1/iam/org/departments/{dept_id}", headers=headers)
    assert blocked.status_code == 409
    blocked_child = await client.delete(f"/api/v1/iam/org/departments/{child_id}", headers=headers)
    assert blocked_child.status_code == 409

    membership_id = assigned.json()["id"]
    assert (await client.delete(f"/api/v1/iam/org/memberships/{membership_id}", headers=headers)).status_code == 200
    assert (await client.delete(f"/api/v1/iam/org/departments/{child_id}", headers=headers)).status_code == 200
    assert (await client.delete(f"/api/v1/iam/org/departments/{dept_id}", headers=headers)).status_code == 200
    assert (await client.delete(f"/api/v1/iam/org/companies/{company_id}", headers=headers)).status_code == 200
