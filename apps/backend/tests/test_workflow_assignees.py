"""角色、人员标签、混合来源与旧流程兼容测试。"""
from sqlalchemy import select

from app.core.security import hash_password
from app.modules.iam.models import Role, User, UserRole


PASSWORD = "Review1234"


async def _login(client, username="admin", password="admin123"):
    response = await client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert response.status_code == 200, response.text
    return response.json()["access_token"]


def _h(token):
    return {"Authorization": f"Bearer {token}"}


async def _reviewers(session_factory, count=3, role_name="专项审批组"):
    async with session_factory() as db:
        role = Role(code=f"assignee_{role_name}", name=role_name, levels={"workflow.self": "edit"})
        db.add(role)
        await db.flush()
        users = []
        for index in range(1, count + 1):
            user = User(
                username=f"assignee_{index}", display_name=f"处理人{index}",
                password_hash=hash_password(PASSWORD), is_active=True,
            )
            db.add(user)
            await db.flush()
            db.add(UserRole(user_id=user.id, role_id=role.id, scope_type="global"))
            users.append(user)
        await db.commit()
        return role.id, [user.id for user in users]


async def _tag(client, token, name, member_ids, description="流程专项标签"):
    response = await client.post("/api/v1/iam/user-tags", json={
        "name": name, "description": description, "member_ids": member_ids,
    }, headers=_h(token))
    assert response.status_code == 200, response.text
    return response.json()


def _rule(kind, source_id=""):
    return {"type": kind, **({"id": source_id} if kind != "initiator" else {})}


def _node(node_id, kind="approver", rules=None, relation="or", legacy=None):
    return {"id": node_id, "type": kind, "config": {
        "title": node_id, "assignee_rules": rules or [], "assignee_ids": legacy or [], "apv_rel": relation,
    }}


async def _definition(client, token, nodes, settings=None, name="混合处理人流程"):
    response = await client.post("/api/v1/workflow/definitions", json={
        "name": name, "graph": {
            "nodes": [_node("start", "start"), *nodes, _node("end", "end")],
            "edges": [
                {"source": "start", "target": nodes[0]["id"]},
                *[{"source": nodes[index]["id"], "target": nodes[index + 1]["id"]} for index in range(len(nodes) - 1)],
                {"source": nodes[-1]["id"], "target": "end"},
            ],
        }, "form_schema": [], "settings": settings or {}, "status": "published",
    }, headers=_h(token))
    assert response.status_code == 200, response.text
    return response.json()["id"]


async def _start(client, token, definition_id, overrides=None):
    payload = {"definition_id": definition_id, "title": "混合来源申请", "form_data": {}}
    if overrides is not None:
        payload["approver_overrides"] = overrides
    response = await client.post("/api/v1/workflow/instances", json=payload, headers=_h(token))
    assert response.status_code == 200, response.text
    return response.json()


def _pending(detail, user_id=None):
    return [task for task in detail["tasks"] if task["status"] == "pending" and (user_id is None or task["assignee_id"] == user_id)]


async def _approve(client, user_index, task_id):
    token = await _login(client, f"assignee_{user_index}", PASSWORD)
    response = await client.post(f"/api/v1/workflow/tasks/{task_id}/decide", json={"approve": True, "comment": "同意"}, headers=_h(token))
    assert response.status_code == 200, response.text
    return response.json()


async def test_tag_management_permissions_and_reference_protection(client, session_factory):
    admin = await _login(client)
    users = (await client.get("/api/v1/iam/users", headers=_h(admin))).json()["items"]
    admin_id = next(item["id"] for item in users if item["username"] == "admin")
    demo_id = next(item["id"] for item in users if item["username"] == "demo")
    tag = await _tag(client, admin, "财务复核", [admin_id, demo_id, demo_id])
    assert tag["member_count"] == 2 and len(tag["members"]) == 2
    assert all("username" not in member for member in tag["members"])
    duplicate = await client.post("/api/v1/iam/user-tags", json={"name": " 财务复核 ", "member_ids": []}, headers=_h(admin))
    assert duplicate.status_code == 409
    missing = await client.post("/api/v1/iam/user-tags", json={"name": "无效成员", "member_ids": ["missing"]}, headers=_h(admin))
    assert missing.status_code == 404

    updated = await client.put(f"/api/v1/iam/user-tags/{tag['id']}", json={
        "name": "财务复核组", "description": "两人复核", "member_ids": [demo_id], "is_active": True,
    }, headers=_h(admin))
    assert updated.status_code == 200 and updated.json()["member_count"] == 1
    definition_id = await _definition(client, admin, [_node("approve", rules=[_rule("tag", tag["id"])])])
    blocked = await client.delete(f"/api/v1/iam/user-tags/{tag['id']}", headers=_h(admin))
    assert blocked.status_code == 409 and "流程模板引用" in blocked.json()["message"]
    invalid = await client.post("/api/v1/workflow/definitions", json={
        "name": "无效来源", "graph": {"nodes": [_node("start", "start"), _node("approve", rules=[_rule("tag", "missing")]), _node("end", "end")], "edges": [{"source": "start", "target": "approve"}, {"source": "approve", "target": "end"}]},
    }, headers=_h(admin))
    assert invalid.status_code == 422

    async with session_factory() as db:
        role = Role(code="referenced_empty_role", name="引用保护角色", levels={})
        db.add(role)
        await db.flush()
        role_id = role.id
        await db.commit()
    await _definition(client, admin, [_node("approve", rules=[_rule("role", role_id)])], name="角色引用流程")
    role_delete = await client.delete(f"/api/v1/iam/roles/{role_id}", headers=_h(admin))
    assert role_delete.status_code == 409
    unused = await _tag(client, admin, "未使用标签", [])
    deleted = await client.delete(f"/api/v1/iam/user-tags/{unused['id']}", headers=_h(admin))
    assert deleted.status_code == 200
    demo = await _login(client, "demo", "demo1234")
    forbidden = await client.get("/api/v1/iam/user-tags", headers=_h(demo))
    assert forbidden.status_code == 403
    assert definition_id


async def test_designer_options_do_not_require_user_admin_permission(client, session_factory):
    admin = await _login(client)
    role_id, user_ids = await _reviewers(session_factory, 2, "选项角色")
    tag = await _tag(client, admin, "选项标签", user_ids)
    async with session_factory() as db:
        designer_role = Role(code="workflow_only_designer", name="流程设计专员", levels={"workflow.design": "owner", "workflow.self": "edit"})
        designer = User(username="workflow_designer", display_name="流程设计专员", password_hash=hash_password(PASSWORD), is_active=True)
        db.add_all([designer_role, designer])
        await db.flush()
        db.add(UserRole(user_id=designer.id, role_id=designer_role.id, scope_type="global"))
        await db.commit()
    token = await _login(client, "workflow_designer", PASSWORD)
    options = await client.get("/api/v1/workflow/assignee-options", headers=_h(token))
    assert options.status_code == 200, options.text
    payload = options.json()
    assert all("username" not in user for user in payload["users"])
    assert all("levels" not in role for role in payload["roles"])
    assert next(role for role in payload["roles"] if role["id"] == role_id)["member_count"] == 2
    assert next(item for item in payload["tags"] if item["id"] == tag["id"])["member_count"] == 2
    demo = await _login(client, "demo", "demo1234")
    assert (await client.get("/api/v1/workflow/assignee-options", headers=_h(demo))).status_code == 403


async def test_role_or_and_sign_with_active_member_filter(client, session_factory):
    admin = await _login(client)
    role_id, user_ids = await _reviewers(session_factory, 3)
    async with session_factory() as db:
        inactive = await db.get(User, user_ids[2])
        inactive.is_active = False
        await db.commit()
    or_id = await _definition(client, admin, [_node("approve", rules=[_rule("role", role_id)], relation="or")], name="角色或签")
    detail = await _start(client, admin, or_id)
    assert {task["assignee_id"] for task in _pending(detail)} == set(user_ids[:2])
    detail = await _approve(client, 1, _pending(detail, user_ids[0])[0]["id"])
    assert detail["instance"]["status"] == "approved"
    assert next(task for task in detail["tasks"] if task["assignee_id"] == user_ids[1])["status"] == "skipped"

    and_id = await _definition(client, admin, [_node("approve", rules=[_rule("role", role_id)], relation="and")], name="角色会签")
    detail = await _start(client, admin, and_id)
    detail = await _approve(client, 1, _pending(detail, user_ids[0])[0]["id"])
    assert detail["instance"]["status"] == "running" and len(_pending(detail)) == 1
    detail = await _approve(client, 2, _pending(detail, user_ids[1])[0]["id"])
    assert detail["instance"]["status"] == "approved"


async def test_mixed_sequential_dedupes_and_override_replaces_dynamic_sources(client, session_factory):
    admin = await _login(client)
    role_id, user_ids = await _reviewers(session_factory, 3)
    tag = await _tag(client, admin, "依次复核", user_ids[:2])
    admin_id = (await client.get("/api/v1/auth/me", headers=_h(admin))).json()["actor"]["user_id"]
    rules = [_rule("user", user_ids[0]), _rule("tag", tag["id"]), _rule("role", role_id), _rule("initiator")]
    definition_id = await _definition(
        client, admin, [_node("approve", rules=rules, relation="sequential")],
        {"allow_edit_approver": True}, "混合依次审批",
    )
    detail = await _start(client, admin, definition_id)
    for index, user_id in enumerate([*user_ids, admin_id], start=1):
        assert [task["assignee_id"] for task in _pending(detail)] == [user_id]
        detail = await (_approve(client, index, _pending(detail)[0]["id"]) if user_id != admin_id else _approve_admin(client, admin, _pending(detail)[0]["id"]))
    assert detail["instance"]["status"] == "approved"
    assert len([task for task in detail["tasks"] if task["decision"] == "approved"]) == 4

    overridden = await _start(client, admin, definition_id, {"approve": [user_ids[2]]})
    assert [task["assignee_id"] for task in _pending(overridden)] == [user_ids[2]]
    snapshot_node = overridden["instance"]
    assert snapshot_node["definition_version"] == 1


async def _approve_admin(client, token, task_id):
    response = await client.post(f"/api/v1/workflow/tasks/{task_id}/decide", json={"approve": True, "comment": "同意"}, headers=_h(token))
    assert response.status_code == 200, response.text
    return response.json()


async def test_tag_membership_resolves_at_node_entry_without_rewriting_tasks(client, session_factory):
    admin = await _login(client)
    _role_id, user_ids = await _reviewers(session_factory, 3)
    tag = await _tag(client, admin, "动态成员", [user_ids[1]])
    definition_id = await _definition(client, admin, [
        _node("first", legacy=[user_ids[0]]),
        _node("second", rules=[_rule("tag", tag["id"])]),
    ])
    detail = await _start(client, admin, definition_id)
    await client.put(f"/api/v1/iam/user-tags/{tag['id']}", json={"name": "动态成员", "member_ids": [user_ids[2]], "is_active": True}, headers=_h(admin))
    detail = await _approve(client, 1, _pending(detail, user_ids[0])[0]["id"])
    assert [task["assignee_id"] for task in _pending(detail)] == [user_ids[2]]
    await client.put(f"/api/v1/iam/user-tags/{tag['id']}", json={"name": "动态成员", "member_ids": [user_ids[1]], "is_active": True}, headers=_h(admin))
    unchanged = await client.get(f"/api/v1/workflow/instances/{detail['instance']['id']}", headers=_h(admin))
    assert [task["assignee_id"] for task in _pending(unchanged.json())] == [user_ids[2]]
    second = await _start(client, admin, definition_id)
    second = await _approve(client, 1, _pending(second, user_ids[0])[0]["id"])
    assert [task["assignee_id"] for task in _pending(second)] == [user_ids[1]]


async def test_tag_cc_legacy_nodes_and_empty_source_policies(client, session_factory):
    admin = await _login(client)
    role_id, user_ids = await _reviewers(session_factory, 3)
    tag = await _tag(client, admin, "抄送组", user_ids[1:])
    definition_id = await _definition(client, admin, [
        _node("first", legacy=[user_ids[0]]),
        _node("copy", "cc", [_rule("tag", tag["id"]), _rule("role", role_id)]),
    ])
    detail = await _start(client, admin, definition_id)
    detail = await _approve(client, 1, _pending(detail, user_ids[0])[0]["id"])
    assert detail["instance"]["status"] == "approved"
    cc_users = {task["assignee_id"] for task in detail["tasks"] if task["decision"] == "cc"}
    assert cc_users == set(user_ids)

    empty = await _tag(client, admin, "空标签", [])
    auto_id = await _definition(
        client, admin, [_node("approve", rules=[_rule("tag", empty["id"])])],
        {"empty_assignee": "auto_approve"}, "空标签自动同意",
    )
    automatic = await _start(client, admin, auto_id)
    assert automatic["instance"]["status"] == "approved"
    fallback_id = await _definition(client, admin, [_node("approve", rules=[_rule("tag", empty["id"])])], name="空标签回退发起人")
    fallback = await _start(client, admin, fallback_id)
    admin_id = fallback["instance"]["created_by"]
    assert [task["assignee_id"] for task in _pending(fallback)] == [admin_id]
