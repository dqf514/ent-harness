"""自定义角色 CRUD、停用、成员绑定、引用保护与权限天花板测试。"""
from sqlalchemy import select

from app.core.security import hash_password
from app.modules.iam.models import Role, User, UserRole
from app.modules.iam.service import build_actor
from app.modules.platform.audit import AuditEvent
from app.modules.workflow.assignees import resolve_assignees


PASSWORD = "RoleAdmin1234"


async def _login(client, username="admin", password="admin123"):
    response = await client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert response.status_code == 200, response.text
    return response.json()["access_token"]


def _h(token):
    return {"Authorization": f"Bearer {token}"}


async def _user_id(session_factory, username):
    async with session_factory() as db:
        return (await db.execute(select(User.id).where(User.username == username))).scalar_one()


async def test_custom_role_crud_binding_and_audit(client, session_factory):
    admin = await _login(client)
    created = await client.post("/api/v1/iam/roles", json={
        "code": "sales_assistant", "name": "销售助理", "description": "协助跟进客户",
        "levels": {"crm.customer": "read", "crm.customer_extra": "none", "workflow.self": "edit"},
    }, headers=_h(admin))
    assert created.status_code == 200, created.text
    role = created.json()
    assert role["is_system"] is False and role["is_active"] is True and "crm.customer_extra" not in role["levels"]
    assert role["member_count"] == 0 and role["reference_count"] == 0

    assert (await client.post("/api/v1/iam/roles", json={"code": "sales_assistant", "name": "重复"}, headers=_h(admin))).status_code == 409
    for bad in ("BadCode", "1abc", "销售"):
        assert (await client.post("/api/v1/iam/roles", json={"code": bad, "name": "测试"}, headers=_h(admin))).status_code == 422
    assert (await client.post("/api/v1/iam/roles", json={"code": "blank_name", "name": "   "}, headers=_h(admin))).status_code == 422

    updated = await client.put(f"/api/v1/iam/roles/{role['id']}", json={
        "name": "高级销售助理", "description": "客户与知识库", "is_active": False,
        "levels": {"crm.customer": "edit", "kb.knowledge": "read"},
    }, headers=_h(admin))
    assert updated.status_code == 200
    assert updated.json()["is_active"] is False and updated.json()["name"] == "高级销售助理"
    assert (await client.put(f"/api/v1/iam/roles/{role['id']}", json={"code": "renamed", "name": "高级销售助理"}, headers=_h(admin))).status_code == 422

    demo_id = await _user_id(session_factory, "demo")
    blocked = await client.post(f"/api/v1/iam/users/{demo_id}/roles", json={"role_code": role["code"]}, headers=_h(admin))
    assert blocked.status_code == 400 and "停用" in blocked.json()["message"]

    assert (await client.put(f"/api/v1/iam/roles/{role['id']}", json={"name": "高级销售助理", "is_active": True, "levels": {"crm.customer": "edit", "kb.knowledge": "read"}}, headers=_h(admin))).status_code == 200
    assigned = await client.post(f"/api/v1/iam/users/{demo_id}/roles", json={"role_code": role["code"]}, headers=_h(admin))
    assert assigned.status_code == 200
    listed = (await client.get("/api/v1/iam/roles", headers=_h(admin))).json()["items"]
    assert next(item for item in listed if item["id"] == role["id"])["member_count"] == 1
    async with session_factory() as db:
        actor = await build_actor(db, demo_id)
        assert actor.can("crm.customer", "edit") and actor.can("kb.knowledge", "read")

    bound_delete = await client.delete(f"/api/v1/iam/roles/{role['id']}", headers=_h(admin))
    assert bound_delete.status_code == 400 and "解绑" in bound_delete.json()["message"]
    assert (await client.delete(f"/api/v1/iam/users/{demo_id}/roles/{assigned.json()['id']}", headers=_h(admin))).status_code == 200
    assert (await client.delete(f"/api/v1/iam/roles/{role['id']}", headers=_h(admin))).status_code == 200

    async with session_factory() as db:
        actions = set((await db.execute(select(AuditEvent.action).where(AuditEvent.resource_id == role["id"]))).scalars().all())
    assert {"iam.role.create", "iam.role.update", "iam.role.delete"} <= actions


async def test_role_deactivation_and_system_and_workflow_protection(client, session_factory):
    admin = await _login(client)
    role = (await client.post("/api/v1/iam/roles", json={
        "code": "field_approver", "name": "现场审批人", "levels": {"workflow.self": "edit"},
    }, headers=_h(admin))).json()

    async with session_factory() as db:
        user = User(username="field_user", display_name="现场人员", password_hash=hash_password(PASSWORD), is_active=True)
        db.add(user)
        await db.flush()
        user_id = user.id
        db.add(UserRole(user_id=user_id, role_id=role["id"], scope_type="global"))
        await db.commit()

    definition = await client.post("/api/v1/workflow/definitions", json={
        "name": "现场角色审批流", "category": "人事",
        "graph": {
            "nodes": [
                {"id": "start", "type": "start"},
                {"id": "approve", "type": "approver", "config": {"title": "审批", "assignee_rules": [{"type": "role", "id": role["id"]}]}},
                {"id": "end", "type": "end"},
            ],
            "edges": [{"source": "start", "target": "approve"}, {"source": "approve", "target": "end"}],
        },
        "form_schema": [{"key": "reason", "label": "事由", "type": "text"}],
    }, headers=_h(admin))
    assert definition.status_code == 200, definition.text

    listed = (await client.get("/api/v1/iam/roles", headers=_h(admin))).json()["items"]
    assert next(item for item in listed if item["id"] == role["id"])["reference_count"] == 1
    async with session_factory() as db:
        await db.execute(UserRole.__table__.delete().where(UserRole.role_id == role["id"]))
        await db.commit()
    assert (await client.delete(f"/api/v1/iam/roles/{role['id']}", headers=_h(admin))).status_code == 409

    deactivated = await client.put(f"/api/v1/iam/roles/{role['id']}", json={"name": "现场审批人", "is_active": False, "levels": {"workflow.self": "edit"}}, headers=_h(admin))
    assert deactivated.status_code == 200
    async with session_factory() as db:
        actor = await build_actor(db, user_id)
        assert not actor.can("workflow.self", "read")
        assert await resolve_assignees(db, {"id": "approve", "type": "approver", "config": {"assignee_rules": [{"type": "role", "id": role["id"]}]}}, user_id) == []
    options = (await client.get("/api/v1/workflow/assignee-options", headers=_h(admin))).json()
    assert all(item["id"] != role["id"] for item in options["roles"])

    roles = (await client.get("/api/v1/iam/roles", headers=_h(admin))).json()["items"]
    system_admin = next(item for item in roles if item["code"] == "system_admin")
    member = next(item for item in roles if item["code"] == "member")
    assert (await client.delete(f"/api/v1/iam/roles/{member['id']}", headers=_h(admin))).status_code == 400
    assert (await client.put(f"/api/v1/iam/roles/{member['id']}", json={"name": "普通成员", "is_active": False}, headers=_h(admin))).status_code == 400
    assert (await client.put(f"/api/v1/iam/roles/{system_admin['id']}", json={"name": "系统管理员", "levels": {"crm.customer": "edit"}}, headers=_h(admin))).status_code == 400


async def test_permission_ceiling_blocks_role_escalation(client, session_factory):
    admin = await _login(client)
    async with session_factory() as db:
        role = Role(code="limited_role_manager", name="受限角色管理员", levels={"iam.roles": "edit", "iam.users": "edit", "crm.customer": "read"})
        user = User(username="limited_mgr", display_name="受限管理员", password_hash=hash_password(PASSWORD), is_active=True, is_system_admin=False)
        db.add_all([role, user])
        await db.flush()
        db.add(UserRole(user_id=user.id, role_id=role.id, scope_type="global"))
        await db.commit()

    token = await _login(client, "limited_mgr", PASSWORD)
    # 在自身权限范围内的自定义角色允许创建
    ok = await client.post("/api/v1/iam/roles", json={"code": "crm_reader_copy", "name": "客户只读副本", "levels": {"crm.customer": "read"}}, headers=_h(token))
    assert ok.status_code == 200, ok.text
    assert (await client.put(f"/api/v1/iam/roles/{ok.json()['id']}", json={"name": "客户只读副本", "levels": {"crm.customer": "edit"}}, headers=_h(token))).status_code == 403

    escalated = await client.post("/api/v1/iam/roles", json={"code": "evil_owner", "name": "越权角色", "levels": {"crm.customer": "owner"}}, headers=_h(token))
    assert escalated.status_code == 403
    roles = (await client.get("/api/v1/iam/roles", headers=_h(token))).json()["items"]
    crm_manager = next(item for item in roles if item["code"] == "crm_manager")
    demo_id = await _user_id(session_factory, "demo")
    assert (await client.post(f"/api/v1/iam/users/{demo_id}/roles", json={"role_code": crm_manager["code"]}, headers=_h(token))).status_code == 403
    assert (await client.post("/api/v1/iam/users", json={"username": "fake_super", "password": "Password1234", "is_system_admin": True}, headers=_h(token))).status_code == 403
