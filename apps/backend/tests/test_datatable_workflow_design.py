"""数据结构设计与流程设计器后端的回归测试。"""


def _h(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


async def _login(client) -> str:
    res = await client.post("/api/v1/auth/login", json={"username": "admin", "password": "admin123"})
    return res.json()["access_token"]


async def test_datatable_schema_records_and_field_guards(client):
    token = await _login(client)
    headers = _h(token)
    fields = [
        {"key": "name", "label": "名称", "type": "text", "required": True},
        {"key": "amount", "label": "金额", "type": "number", "required": True},
        {"key": "status", "label": "状态", "type": "select", "options": ["草稿", "已确认"]},
    ]
    created = await client.post(
        "/api/v1/data-tables",
        json={"name": "合同台账", "description": "设计测试", "fields": fields},
        headers=headers,
    )
    assert created.status_code == 200
    table_id = created.json()["id"]

    missing = await client.post(
        f"/api/v1/data-tables/{table_id}/records",
        json={"data": {"name": "测试", "status": "草稿"}},
        headers=headers,
    )
    assert missing.status_code == 422
    invalid = await client.post(
        f"/api/v1/data-tables/{table_id}/records",
        json={"data": {"name": "测试", "amount": 100, "status": "未知"}},
        headers=headers,
    )
    assert invalid.status_code == 422
    valid = await client.post(
        f"/api/v1/data-tables/{table_id}/records",
        json={"data": {"name": "测试", "amount": 100, "status": "草稿"}},
        headers=headers,
    )
    assert valid.status_code == 200

    # 有历史记录使用的字段不能直接删除，先调整结构再保存其他字段属性
    guard = await client.put(
        f"/api/v1/data-tables/{table_id}",
        json={"name": "合同台账", "description": "设计测试", "fields": fields[:2]},
        headers=headers,
    )
    assert guard.status_code == 409
    fields[1]["label"] = "合同金额"
    updated = await client.put(
        f"/api/v1/data-tables/{table_id}",
        json={"name": "合同台账（新）", "description": "设计测试", "fields": fields},
        headers=headers,
    )
    assert updated.status_code == 200
    assert updated.json()["fields"][1]["label"] == "合同金额"

    assert (await client.delete(f"/api/v1/data-tables/{table_id}", headers=headers)).status_code == 200
    assert (await client.get(f"/api/v1/data-tables/{table_id}", headers=headers)).status_code == 404


async def test_workflow_designer_graph_validation(client):
    token = await _login(client)
    headers = _h(token)
    valid_graph = {
        "nodes": [
            {"id": "start", "type": "start", "x": 10, "y": 10, "config": {"title": "开始"}},
            {
                "id": "cond",
                "type": "condition",
                "x": 200,
                "y": 10,
                "config": {
                    "title": "金额判断",
                    "branches": [
                        {"priority": 1, "expr": {"field": "form.amount", "op": "gt", "value": 1000}, "target": "boss"}
                    ],
                    "default_target": "normal",
                },
            },
            {"id": "boss", "type": "approver", "config": {"title": "负责人", "apv_rel": "or", "assignee_ids": []}},
            {"id": "normal", "type": "approver", "config": {"title": "主管", "apv_rel": "or", "assignee_ids": []}},
            {"id": "end", "type": "end", "config": {"title": "结束"}},
        ],
        "edges": [
            {"source": "start", "target": "cond"},
            {"source": "boss", "target": "end"},
            {"source": "normal", "target": "end"},
        ],
    }
    created = await client.post(
        "/api/v1/workflow/definitions",
        json={"name": "设计器流程", "graph": valid_graph, "status": "draft"},
        headers=headers,
    )
    assert created.status_code == 200
    definition_id = created.json()["id"]

    bad_cycle = {
        "nodes": [
            {"id": "start", "type": "start"},
            {"id": "a", "type": "approver", "config": {"title": "A", "apv_rel": "or"}},
            {"id": "end", "type": "end"},
        ],
        "edges": [{"source": "start", "target": "a"}, {"source": "a", "target": "start"}],
    }
    rejected = await client.put(
        f"/api/v1/workflow/definitions/{definition_id}", json={"graph": bad_cycle}, headers=headers
    )
    assert rejected.status_code == 422

    bad_edge = {**valid_graph, "edges": [{"source": "start", "target": "not-exist"}]}
    rejected_edge = await client.put(
        f"/api/v1/workflow/definitions/{definition_id}", json={"graph": bad_edge}, headers=headers
    )
    assert rejected_edge.status_code == 422
