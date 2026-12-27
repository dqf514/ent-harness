"""高级表单控件、数据表选项与审批规则执行测试。"""
from app.modules.workflow.service import create_definition


async def _login(client, username="admin", password="admin123"):
    result = await client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert result.status_code == 200
    return result.json()["access_token"]


def _h(token): return {"Authorization": f"Bearer {token}"}


def _graph(nodes):
    return {"nodes": nodes, "edges": [{"source": "start", "target": nodes[1]["id"]}, {"source": nodes[1]["id"], "target": nodes[2]["id"]}]}


async def test_form_data_source_formula_and_advanced_controls(client):
    admin = await _login(client)
    table = await client.post("/api/v1/data-tables", json={"name": "成本中心", "fields": [{"key": "code", "label": "编码", "type": "text", "required": True}, {"key": "name", "label": "名称", "type": "text", "required": True}]}, headers=_h(admin))
    table_id = table.json()["id"]
    await client.post(f"/api/v1/data-tables/{table_id}/records", json={"data": {"code": "RD", "name": "研发中心"}}, headers=_h(admin))
    actor = (await client.get("/api/v1/auth/me", headers=_h(admin))).json()["actor"]
    schema = [
        {"key": "cost_center", "label": "成本中心", "type": "select", "required": True, "width": 4, "data_source": {"type": "table", "table_id": table_id, "value_field": "code", "label_field": "name"}},
        {"key": "quantity", "label": "数量", "type": "number", "required": True, "width": 4},
        {"key": "price", "label": "单价", "type": "money", "required": True, "width": 4},
        {"key": "total", "label": "合计", "type": "formula", "expression": "quantity * price", "width": 6},
        {"key": "owner", "label": "负责人", "type": "member", "width": 6},
        {"key": "items", "label": "明细", "type": "detail", "width": 12, "fields": [{"key": "name", "label": "名称", "type": "text", "required": True}, {"key": "amount", "label": "金额", "type": "money"}]},
    ]
    options = await client.post("/api/v1/workflow/data-options", json=schema, headers=_h(admin))
    assert options.status_code == 200
    assert options.json()["cost_center"] == [{"value": "RD", "label": "研发中心"}]
    assert any(item["value"] == actor["user_id"] for item in options.json()["owner"])

    graph = _graph([
        {"id": "start", "type": "start"},
        {"id": "manager", "type": "approver", "config": {"title": "审批", "assignee_ids": []}},
        {"id": "end", "type": "end"},
    ])
    definition = await client.post("/api/v1/workflow/definitions", json={"name": "高级控件流程", "status": "published", "graph": graph, "form_schema": schema, "settings": {"empty_assignee": "auto_approve", "repeat_approval": "first_only", "allow_cancel": False}}, headers=_h(admin))
    assert definition.status_code == 200, definition.text
    definition_id = definition.json()["id"]
    invalid = await client.post("/api/v1/workflow/instances", json={"definition_id": definition_id, "title": "无效选项", "form_data": {"cost_center": "UNKNOWN", "quantity": 2, "price": 5, "owner": actor["user_id"], "items": [{"name": "电脑", "amount": 10}]}}, headers=_h(admin))
    assert invalid.status_code == 422
    started = await client.post("/api/v1/workflow/instances", json={"definition_id": definition_id, "title": "高级控件申请", "form_data": {"cost_center": "RD", "quantity": 2, "price": 5, "owner": actor["user_id"], "items": [{"name": "电脑", "amount": 10}]}}, headers=_h(admin))
    assert started.status_code == 200, started.text
    assert started.json()["instance"]["form_data"]["total"] == 10
    assert started.json()["instance"]["status"] == "approved"
    assert started.json()["instance"]["definition_settings"]["allow_cancel"] is False
    cancelled = await client.post(f"/api/v1/workflow/instances/{started.json()['instance']['id']}/cancel", json={"reason": "不允许"}, headers=_h(admin))
    assert cancelled.status_code == 400
    assert cancelled.json()["code"] == "instance_not_running"


async def test_repeat_approval_and_required_reject_comment(client):
    admin = await _login(client)
    actor = (await client.get("/api/v1/auth/me", headers=_h(admin))).json()["actor"]
    graph = {
        "nodes": [
            {"id": "start", "type": "start"},
            {"id": "first", "type": "approver", "config": {"title": "一级审批", "assignee_ids": [actor["user_id"]]}},
            {"id": "second", "type": "approver", "config": {"title": "二级审批", "assignee_ids": [actor["user_id"]]}},
            {"id": "end", "type": "end"},
        ],
        "edges": [{"source": "start", "target": "first"}, {"source": "first", "target": "second"}, {"source": "second", "target": "end"}],
    }
    definition = await client.post("/api/v1/workflow/definitions", json={"name": "重复审批规则", "status": "published", "graph": graph, "form_schema": [], "settings": {"repeat_approval": "first_only", "require_comment_reject": True, "allow_cancel": False}}, headers=_h(admin))
    started = await client.post("/api/v1/workflow/instances", json={"definition_id": definition.json()["id"], "title": "重复审批", "form_data": {}}, headers=_h(admin))
    tasks = started.json()["tasks"]
    assert len([task for task in tasks if task["status"] == "pending"]) == 1
    task = next(task for task in tasks if task["status"] == "pending")
    cancelled = await client.post(f"/api/v1/workflow/instances/{started.json()['instance']['id']}/cancel", json={"reason": "禁止"}, headers=_h(admin))
    assert cancelled.status_code == 403
    assert cancelled.json()["code"] == "cancel_disabled"
    rejected = await client.post(f"/api/v1/workflow/tasks/{task['id']}/decide", json={"approve": False, "comment": ""}, headers=_h(admin))
    assert rejected.status_code == 422
    assert rejected.json()["code"] == "comment_required"
    approved = await client.post(f"/api/v1/workflow/tasks/{task['id']}/decide", json={"approve": True, "comment": "同意"}, headers=_h(admin))
    assert approved.status_code == 200
    assert any(task["status"] == "done" and "自动同意" in task["comment"] for task in approved.json()["tasks"])
    assert approved.json()["instance"]["status"] == "approved"
