"""多角色、多分支、全控件和加签/重提工作流专项回归。"""
from sqlalchemy import select

from app.core.security import hash_password
from app.modules.iam.models import Department, Role, User, UserRole


_LOGIN_NAMES = {}


async def _login(client, username="admin", password="admin123"):
    username = _LOGIN_NAMES.get(username, username)
    response = await client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert response.status_code == 200, response.text
    return response.json()["access_token"]


def _h(token):
    return {"Authorization": f"Bearer {token}"}


async def _roles(session_factory):
    async with session_factory() as db:
        role = (await db.execute(select(Role).where(Role.code == "member"))).scalar_one()
        result = {}
        for index in range(1, 5):
            username = f"reviewer{index}"
            user = (await db.execute(select(User).where(User.username == username))).scalar_one_or_none()
            if user is None:
                user = User(username=username, display_name=f"审批人{index}", email=f"{username}@example.com", password_hash=hash_password("Review1234"), is_active=True)
                db.add(user)
                await db.flush()
                db.add(UserRole(user_id=user.id, role_id=role.id, scope_type="global"))
            result[f"u{index}"] = user.id
            _LOGIN_NAMES[user.id] = username
        await db.commit()
        return result


def _node(node_id, ntype, assignees=None, relation="or", title=None):
    return {"id": node_id, "type": ntype, "config": {"title": title or node_id, "assignee_ids": assignees or [], "apv_rel": relation}}


def _graph(nodes, edges):
    return {"nodes": nodes, "edges": [{"source": source, "target": target} for source, target in edges]}


async def _definition(client, token, graph, settings=None, form_schema=None, name="专项流程"):
    response = await client.post("/api/v1/workflow/definitions", json={"name": name, "graph": graph, "form_schema": form_schema or [], "settings": settings or {}, "status": "published"}, headers=_h(token))
    assert response.status_code == 200, response.text
    return response.json()["id"]


async def _start(client, token, definition_id, data=None, title="专项申请", on_behalf_of=None, overrides=None):
    payload = {"definition_id": definition_id, "title": title, "form_data": data if data is not None else {"amount": 0}}
    if on_behalf_of:
        payload["on_behalf_of"] = on_behalf_of
    if overrides:
        payload["approver_overrides"] = overrides
    response = await client.post("/api/v1/workflow/instances", json=payload, headers=_h(token))
    assert response.status_code == 200, response.text
    return response.json()


async def _approve(client, user_id, task_id, comment="同意", password="Review1234", approve=True):
    token = await _login(client, user_id, password)
    response = await client.post(f"/api/v1/workflow/tasks/{task_id}/decide", json={"approve": approve, "comment": comment}, headers=_h(token))
    assert response.status_code == 200, response.text
    return response.json()


def _pending(detail, user_id=None):
    return [task for task in detail["tasks"] if task["status"] == "pending" and (user_id is None or task["assignee_id"] == user_id)]


async def test_parallel_branches_cc_and_handler(client, session_factory):
    admin = await _login(client)
    users = await _roles(session_factory)
    graph = _graph([
        _node("start", "start"), {"id": "route", "type": "condition", "config": {"title": "金额分支", "branches": [{"priority": 1, "expr": {"field": "amount", "op": "gte", "value": 1000}, "target": "senior"}], "default_target": "junior"}},
        _node("senior", "approver", [users["u1"], users["u2"]], "and", "会签"), _node("junior", "approver", [users["u1"]], "or", "普通审批"),
        _node("cc", "cc", [users["u3"]], title="抄送财务"), _node("handler", "handler", [users["u1"]], title="出纳办理"), _node("end", "end"),
    ], [("start", "route"), ("senior", "cc"), ("junior", "cc"), ("cc", "handler"), ("handler", "end")])
    definition_id = await _definition(client, admin, graph)
    detail = await _start(client, admin, definition_id, {"amount": 1500})
    instance_id = detail["instance"]["id"]
    assert len(_pending(detail)) == 2
    await _approve(client, users["u1"], _pending(detail, users["u1"])[0]["id"])
    detail = await _approve(client, users["u2"], _pending(detail, users["u2"])[0]["id"])
    assert detail["instance"]["status"] == "running"
    assert len(_pending(detail, users["u1"])) == 1
    assert any(task["decision"] == "cc" and task["assignee_id"] == users["u3"] for task in detail["tasks"])
    cc_token = await _login(client, users["u3"], "Review1234")
    cc_list = await client.get("/api/v1/workflow/tasks?status=cc", headers=_h(cc_token))
    assert any(item["instance_id"] == instance_id for item in cc_list.json()["items"])
    detail = await _approve(client, users["u1"], _pending(detail, users["u1"])[0]["id"])
    assert detail["instance"]["status"] == "approved" and detail["instance"]["finished_at"]

    small = await _start(client, admin, definition_id, {"amount": 100})
    assert len(_pending(small, users["u1"])) == 1
    small = await _approve(client, users["u1"], _pending(small, users["u1"])[0]["id"])
    assert small["instance"]["status"] == "running"
    small = await _approve(client, users["u1"], _pending(small, users["u1"])[0]["id"])
    assert small["instance"]["status"] == "approved"


async def test_before_and_after_add_sign_resume_correctly(client, session_factory):
    admin = await _login(client)
    users = await _roles(session_factory)
    graph = _graph([_node("start", "start"), _node("approve", "approver", [users["u1"], users["u2"]], "and", "会签加签"), _node("end", "end")], [("start", "approve"), ("approve", "end")])
    definition_id = await _definition(client, admin, graph)
    detail = await _start(client, admin, definition_id)
    first_task = _pending(detail, users["u1"])[0]
    token_u1 = await _login(client, users["u1"], "Review1234")
    added = await client.post(f"/api/v1/workflow/tasks/{first_task['id']}/add-sign", json={"user_id": users["u3"], "mode": "before"}, headers=_h(token_u1))
    assert added.status_code == 200, added.text
    current = added.json()
    assert next(task for task in current["tasks"] if task["id"] == first_task["id"])["status"] == "waiting"
    assert len(_pending(current, users["u3"])) == 1
    current = await _approve(client, users["u3"], _pending(current, users["u3"])[0]["id"])
    assert next(task for task in current["tasks"] if task["id"] == first_task["id"])["status"] == "pending"
    current = await _approve(client, users["u2"], _pending(current, users["u2"])[0]["id"])
    current = await _approve(client, users["u1"], _pending(current, users["u1"])[0]["id"])
    assert current["instance"]["status"] == "approved"

    second = await _start(client, admin, definition_id)
    original = _pending(second, users["u1"])[0]
    added = await client.post(f"/api/v1/workflow/tasks/{original['id']}/add-sign", json={"user_id": users["u3"], "mode": "after"}, headers=_h(token_u1))
    current = added.json()
    assert next(task for task in current["tasks"] if task["id"] == original["id"])["status"] == "pending"
    assert any(task["status"] == "waiting" and task["assignee_id"] == users["u3"] for task in current["tasks"])
    current = await _approve(client, users["u1"], original["id"])
    assert len(_pending(current, users["u3"])) == 1
    current = await _approve(client, users["u3"], _pending(current, users["u3"])[0]["id"])
    current = await _approve(client, users["u2"], _pending(current, users["u2"])[0]["id"])
    assert current["instance"]["status"] == "approved"

    other = await _start(client, admin, definition_id)
    forbidden = await client.post(f"/api/v1/workflow/tasks/{_pending(other, users['u1'])[0]['id']}/add-sign", json={"user_id": users["u4"], "mode": "before"}, headers=_h(await _login(client, users["u2"], "Review1234")))
    assert forbidden.status_code == 403


async def test_sequential_and_repeat_auto_approve_do_not_stall(client, session_factory):
    admin = await _login(client)
    users = await _roles(session_factory)
    graph = _graph([_node("start", "start"), _node("seq", "approver", [users["u1"], users["u2"], users["u3"]], "sequential", "依次审批"), _node("end", "end")], [("start", "seq"), ("seq", "end")])
    definition_id = await _definition(client, admin, graph)
    detail = await _start(client, admin, definition_id)
    for user_id in (users["u1"], users["u2"], users["u3"]):
        assert len(_pending(detail, user_id)) == 1
        detail = await _approve(client, user_id, _pending(detail, user_id)[0]["id"])
    assert detail["instance"]["status"] == "approved"

    repeat_graph = _graph([_node("start", "start"), _node("first", "approver", [users["u1"]], title="第一次"), _node("second", "approver", [users["u1"]], title="第二次"), _node("end", "end")], [("start", "first"), ("first", "second"), ("second", "end")])
    repeat_definition = await _definition(client, admin, repeat_graph, {"repeat_approval": "first_only"}, name="重复审批自动继续")
    repeated = await _start(client, admin, repeat_definition)
    repeated = await _approve(client, users["u1"], _pending(repeated, users["u1"])[0]["id"])
    assert repeated["instance"]["status"] == "approved"


async def test_reject_resubmit_and_cancel_guards(client, session_factory):
    admin = await _login(client)
    users = await _roles(session_factory)
    graph = _graph([_node("start", "start"), _node("approve", "approver", [users["u1"]]), _node("end", "end")], [("start", "approve"), ("approve", "end")])
    definition_id = await _definition(client, admin, graph, {"require_comment_approve": True, "require_comment_reject": True})
    detail = await _start(client, admin, definition_id)
    task_id = _pending(detail, users["u1"])[0]["id"]
    token = await _login(client, users["u1"], "Review1234")
    missing = await client.post(f"/api/v1/workflow/tasks/{task_id}/decide", json={"approve": True, "comment": ""}, headers=_h(token))
    assert missing.status_code == 422
    rejected = await _approve(client, users["u1"], task_id, "资料不完整", approve=False)
    assert rejected["instance"]["status"] == "rejected"
    resubmitted = await client.post(f"/api/v1/workflow/instances/{rejected['instance']['id']}/resubmit", json={"title": "修订后重新提交", "form_data": rejected["instance"]["form_data"]}, headers=_h(admin))
    assert resubmitted.status_code == 200, resubmitted.text
    renewed = resubmitted.json()
    assert renewed["instance"]["id"] != rejected["instance"]["id"]
    assert renewed["instance"]["status"] == "running"
    assert any(item["action"] == "resubmit" for item in renewed["timeline"])
    cancelled = await client.post(f"/api/v1/workflow/instances/{renewed['instance']['id']}/cancel", json={"reason": "重复提交"}, headers=_h(admin))
    assert cancelled.status_code == 200
    again = await client.post(f"/api/v1/workflow/instances/{renewed['instance']['id']}/resubmit", json={}, headers=_h(admin))
    assert again.status_code == 200
    forbidden = await client.post(f"/api/v1/workflow/instances/{again.json()['instance']['id']}/cancel", json={"reason": "越权"}, headers=_h(await _login(client, users["u2"], "Review1234")))
    assert forbidden.status_code == 403


async def test_all_form_controls_and_validation(client, session_factory):
    admin = await _login(client)
    users = await _roles(session_factory)
    async with session_factory() as db:
        department = (await db.execute(select(Department))).scalars().first()
    simple_graph = _graph([_node("start", "start"), _node("end", "end")], [("start", "end")])
    simple_id = await _definition(client, admin, simple_graph, name="自动完成流程")
    related = await _start(client, admin, simple_id)
    schema = [
        {"key": "intro", "label": "说明", "type": "description", "content": "全控件测试"},
        {"key": "title", "label": "标题", "type": "text", "required": True},
        {"key": "memo", "label": "备注", "type": "textarea"},
        {"key": "amount", "label": "金额", "type": "money", "required": True},
        {"key": "days", "label": "天数", "type": "duration"},
        {"key": "total", "label": "合计", "type": "formula", "expression": "amount + days * 10"},
        {"key": "date", "label": "日期", "type": "date"},
        {"key": "datetime", "label": "时间", "type": "datetime"},
        {"key": "category", "label": "类别", "type": "select", "options": ["采购", "差旅"]},
        {"key": "tags", "label": "标签", "type": "multiselect", "options": ["紧急", "季度"]},
        {"key": "urgent", "label": "紧急", "type": "boolean"},
        {"key": "approver", "label": "审批人", "type": "member"},
        {"key": "department", "label": "部门", "type": "department"},
        {"key": "location", "label": "地点", "type": "location"},
        {"key": "files", "label": "附件", "type": "attachment"},
        {"key": "related", "label": "关联申请", "type": "related_instance"},
        {"key": "items", "label": "明细", "type": "detail", "fields": [{"key": "name", "label": "名称", "type": "text", "required": True}, {"key": "price", "label": "单价", "type": "money"}]},
        {"key": "phone", "label": "手机号", "type": "phone"},
        {"key": "bank", "label": "银行账号", "type": "bank_account"},
    ]
    definition_id = await _definition(client, admin, simple_graph, form_schema=schema, name="全控件流程")
    form = {
        "title": "全控件申请", "memo": "多行文本", "amount": 100.5, "days": 2, "date": "2026-12-27", "datetime": "2026-12-27T10:30",
        "category": "采购", "tags": ["紧急", "季度"], "urgent": False, "approver": users["u1"], "department": department.id,
        "location": "上海", "files": [{"name": "proof.pdf"}], "related": related["instance"]["id"],
        "items": [{"name": "电脑", "price": 20.5}], "phone": "13800000000", "bank": "6222 0000 1111", "unexpected": "不得进入变量",
    }
    detail = await _start(client, admin, definition_id, form, title="全控件申请")
    data = detail["instance"]["form_data"]
    assert data["total"] == 120.5 and data["urgent"] is False and "unexpected" not in data
    assert data["items"][0]["price"] == 20.5 and data["related"] == related["instance"]["id"]
    for key, value in [("title", ""), ("category", ["采购"]), ("bank", "abc")]:
        invalid = dict(form)
        invalid[key] = value
        response = await client.post("/api/v1/workflow/instances", json={"definition_id": definition_id, "title": "非法输入", "form_data": invalid}, headers=_h(admin))
        assert response.status_code == 422, (key, response.text)
    invalid = dict(form)
    invalid["items"] = [{"name": "电脑", "price": "NaN"}]
    response = await client.post("/api/v1/workflow/instances", json={"definition_id": definition_id, "title": "非法明细", "form_data": invalid}, headers=_h(admin))
    assert response.status_code == 422


async def test_delegate_and_approver_override(client, session_factory):
    admin = await _login(client)
    users = await _roles(session_factory)
    graph = _graph([_node("start", "start"), _node("approve", "approver", [users["u2"]]), _node("end", "end")], [("start", "approve"), ("approve", "end")])
    definition_id = await _definition(client, admin, graph, {"allow_delegate": True, "allow_edit_approver": True})
    async with session_factory() as db:
        demo_id = (await db.execute(select(User).where(User.username == "demo"))).scalar_one().id
    detail = await _start(client, admin, definition_id, {"amount": 1}, on_behalf_of=demo_id, overrides={"approve": [users["u1"]]})
    assert _pending(detail, users["u1"])
    locked_id = await _definition(client, admin, graph, {"allow_delegate": False, "allow_edit_approver": False}, name="固定审批人")
    forbidden = await client.post("/api/v1/workflow/instances", json={"definition_id": locked_id, "title": "越权修改", "form_data": {}, "approver_overrides": {"approve": [users["u2"]]}}, headers=_h(admin))
    assert forbidden.status_code == 403
