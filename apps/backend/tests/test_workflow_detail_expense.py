"""费用明细：列配置、行公式、选项、附件与发起快照测试。"""


async def _login(client):
    response = await client.post("/api/v1/auth/login", json={"username": "admin", "password": "admin123"})
    return response.json()["access_token"]


def _h(token):
    return {"Authorization": f"Bearer {token}"}


def _schema():
    return [{
        "key": "items", "label": "费用清单", "type": "detail", "required": True,
        "min_rows": 1, "max_rows": 3, "show_summary": True,
        "fields": [
            {"key": "name", "label": "费用项目", "type": "text", "required": True},
            {"key": "category", "label": "费用类别", "type": "select", "options": ["差旅费", "办公费"], "required": True},
            {"key": "quantity", "label": "数量", "type": "number", "required": True},
            {"key": "price", "label": "单价", "type": "money", "required": True},
            {"key": "amount", "label": "金额", "type": "formula", "expression": "quantity * price", "precision": 2, "summary": True},
            {"key": "owner", "label": "经办人", "type": "member"},
            {"key": "receipt", "label": "票据", "type": "attachment", "accept": ".pdf,image/*"},
        ],
    }]


async def _definition(client, token, schema=None):
    response = await client.post("/api/v1/workflow/definitions", json={
        "name": "费用报销明细", "form_schema": _schema() if schema is None else schema,
        "graph": {"nodes": [{"id": "start", "type": "start", "config": {}}, {"id": "end", "type": "end", "config": {}}], "edges": [{"source": "start", "target": "end"}]},
        "settings": {}, "status": "published",
    }, headers=_h(token))
    assert response.status_code == 200, response.text
    return response.json()["id"]


async def test_expense_detail_rows_formula_options_and_snapshot(client):
    token = await _login(client)
    schema = _schema()
    options = await client.post("/api/v1/workflow/data-options", json=schema, headers=_h(token))
    assert options.status_code == 200
    assert {item["value"] for item in options.json()["items.category"]} == {"差旅费", "办公费"}
    assert options.json()["items.owner"]
    definition_id = await _definition(client, token, schema)
    me = await client.get("/api/v1/auth/me", headers=_h(token))
    admin_id = me.json()["actor"]["user_id"]
    rows = [
        {"name": "高铁票", "category": "差旅费", "quantity": 2, "price": 10.555, "amount": 999999, "owner": admin_id, "receipt": [{"name": "ticket.pdf"}], "unexpected": "不得保存"},
        {"name": "打印纸", "category": "办公费", "quantity": 1, "price": 5, "amount": 0},
    ]
    created = await client.post("/api/v1/workflow/instances", json={"definition_id": definition_id, "title": "费用申请", "form_data": {"items": rows}}, headers=_h(token))
    assert created.status_code == 200, created.text
    detail = created.json()
    saved = detail["instance"]["form_data"]["items"]
    assert saved[0]["amount"] == 21.11 and saved[1]["amount"] == 5.0
    assert "unexpected" not in saved[0]
    assert detail["instance"]["form_schema_snapshot"][0]["fields"][4]["expression"] == "quantity * price"

    for invalid_rows in (
        [], [{}], [rows[0], rows[1], rows[0], rows[1]],
        [{**rows[0], "category": "不存在的类别"}],
        [{**rows[0], "quantity": "NaN"}],
        [{**rows[0], "receipt": "ticket.pdf"}],
        "not-a-list",
    ):
        response = await client.post("/api/v1/workflow/instances", json={"definition_id": definition_id, "title": "非法明细", "form_data": {"items": invalid_rows}}, headers=_h(token))
        assert response.status_code == 422, response.text


async def test_detail_definition_requires_valid_columns_and_row_limits(client):
    token = await _login(client)
    missing_columns = _schema()
    missing_columns[0]["fields"] = []
    response = await client.post("/api/v1/workflow/definitions", json={
        "name": "空明细", "form_schema": missing_columns,
        "graph": {"nodes": [{"id": "start", "type": "start"}, {"id": "end", "type": "end"}], "edges": [{"source": "start", "target": "end"}]},
    }, headers=_h(token))
    assert response.status_code == 422
    invalid_limit = _schema()
    invalid_limit[0]["min_rows"] = 4
    response = await client.post("/api/v1/workflow/definitions", json={
        "name": "行数错误", "form_schema": invalid_limit,
        "graph": {"nodes": [{"id": "start", "type": "start"}, {"id": "end", "type": "end"}], "edges": [{"source": "start", "target": "end"}]},
    }, headers=_h(token))
    assert response.status_code == 422
