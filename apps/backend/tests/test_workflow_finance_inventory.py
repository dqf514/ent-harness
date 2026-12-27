async def _login(client, username="admin", password="admin123") -> str:
    res = await client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert res.status_code == 200
    return res.json()["access_token"]


def _h(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _graph() -> dict:
    return {
        "nodes": [
            {"id": "start", "type": "start"},
            {"id": "cond", "type": "condition", "config": {"title": "金额判断", "branches": [
                {"priority": 1, "expr": {"field": "form.amount", "op": "gt", "value": 1000}, "target": "boss"},
                {"priority": 2, "expr": {"field": "form.amount", "op": "lte", "value": 1000}, "target": "leader"},
            ]}},
            {"id": "leader", "type": "approver", "config": {"title": "主管审批", "assignee_ids": ["u-leader"], "apv_rel": "or"}},
            {"id": "boss", "type": "approver", "config": {"title": "老板审批", "assignee_ids": ["u-boss1", "u-boss2"], "apv_rel": "and"}},
            {"id": "end", "type": "end"},
        ],
        "edges": [
            {"source": "start", "target": "cond"},
            {"source": "leader", "target": "end"},
            {"source": "boss", "target": "end"},
        ],
    }


async def _create_users_and_def(client, headers) -> tuple[str, str, str]:
    # 用户与角色：给 admin 自己用；另建两个审批人
    for username in ("leader1", "boss1", "boss2"):
        res = await client.post(
            "/api/v1/iam/users",
            json={"username": username, "display_name": username, "password": "password123"},
            headers=headers,
        )
        assert res.status_code == 200

    users = (await client.get("/api/v1/iam/users", headers=headers)).json()["items"]
    uid = {u["username"]: u["id"] for u in users}

    definition = await client.post(
        "/api/v1/workflow/definitions",
        json={"name": "费用报销", "status": "published", "graph": _graph()},
        headers=headers,
    )
    assert definition.status_code == 200
    return uid["leader1"], uid["boss1"], definition.json()["id"]


async def test_workflow_condition_and_or_and_approval(client):
    admin = await _login(client)
    headers = _h(admin)
    leader1, boss1, def_id = await _create_users_and_def(client, headers)
    # 修正节点审批人：用真实用户 id
    graph = _graph()
    graph["nodes"][2]["config"]["assignee_ids"] = [leader1]
    graph["nodes"][3]["config"]["assignee_ids"] = [boss1, leader1]  # boss 会签用 boss1 + leader1 模拟
    await client.put(f"/api/v1/workflow/definitions/{def_id}", json={"graph": graph}, headers=headers)

    # 小额：走 leader（或签）
    inst = await client.post(
        "/api/v1/workflow/instances",
        json={"definition_id": def_id, "title": "打车报销", "form_data": {"amount": 200}},
        headers=headers,
    )
    assert inst.status_code == 200
    data = inst.json()
    assert data["instance"]["status"] == "running"
    assert len(data["tasks"]) == 1
    assert data["tasks"][0]["node_id"] == "leader"

    # admin 不是审批人，不能审批
    denied = await client.post(
        f"/api/v1/workflow/tasks/{data['tasks'][0]['id']}/decide",
        json={"approve": True, "comment": "ok"},
        headers=headers,
    )
    assert denied.status_code == 403

    # 审批人登录审批
    leader_token = await _login(client, "leader1", "password123")
    done = await client.post(
        f"/api/v1/workflow/tasks/{data['tasks'][0]['id']}/decide",
        json={"approve": True, "comment": "同意"},
        headers=_h(leader_token),
    )
    assert done.status_code == 200
    assert done.json()["instance"]["status"] == "approved"

    # 大额：走 boss 会签（两人都通过）
    inst2 = await client.post(
        "/api/v1/workflow/instances",
        json={"definition_id": def_id, "title": "大额报销", "form_data": {"amount": 5000}},
        headers=headers,
    )
    d2 = inst2.json()
    assert len(d2["tasks"]) == 2
    boss_token = await _login(client, "boss1", "password123")
    first = await client.post(
        f"/api/v1/workflow/tasks/{d2['tasks'][0]['id']}/decide",
        json={"approve": True, "comment": "同意"},
        headers=_h(boss_token),
    )
    assert first.status_code == 200
    assert first.json()["instance"]["status"] == "running"  # 会签还需另一人
    second = await client.post(
        f"/api/v1/workflow/tasks/{d2['tasks'][1]['id']}/decide",
        json={"approve": True, "comment": "同意"},
        headers=_h(leader_token),
    )
    assert second.status_code == 200
    assert second.json()["instance"]["status"] == "approved"


async def test_workflow_reject(client):
    admin = await _login(client)
    headers = _h(admin)
    leader1, _boss1, def_id = await _create_users_and_def(client, headers)
    graph = _graph()
    graph["nodes"][2]["config"]["assignee_ids"] = [leader1]
    await client.put(f"/api/v1/workflow/definitions/{def_id}", json={"graph": graph}, headers=headers)
    inst = await client.post(
        "/api/v1/workflow/instances",
        json={"definition_id": def_id, "title": "驳回测试", "form_data": {"amount": 100}},
        headers=headers,
    )
    task_id = inst.json()["tasks"][0]["id"]
    leader_token = await _login(client, "leader1", "password123")
    res = await client.post(
        f"/api/v1/workflow/tasks/{task_id}/decide",
        json={"approve": False, "comment": "金额不对"},
        headers=_h(leader_token),
    )
    assert res.status_code == 200
    assert res.json()["instance"]["status"] == "rejected"


async def test_finance_voucher_flow(client):
    token = await _login(client)
    headers = _h(token)

    accounts = (await client.get("/api/v1/finance/accounts", headers=headers)).json()["items"]
    by_code = {a["code"]: a["id"] for a in accounts}

    voucher = await client.post(
        "/api/v1/finance/vouchers",
        json={
            "voucher_date": "2026-12-01",
            "summary": "收到货款",
            "lines": [
                {"account_code": "1002", "summary": "银行存款", "debit": 10000, "credit": 0},
                {"account_code": "6001", "summary": "主营业务收入", "debit": 0, "credit": 10000},
            ],
        },
        headers=headers,
    )
    assert voucher.status_code == 200
    vid = voucher.json()["id"]
    assert voucher.json()["status"] == "draft"
    assert voucher.json()["total_debit"] == 10000

    unbalanced = await client.post(
        "/api/v1/finance/vouchers",
        json={
            "voucher_date": "2026-12-01",
            "lines": [
                {"account_code": "1002", "debit": 100, "credit": 0},
                {"account_code": "6001", "debit": 0, "credit": 50},
            ],
        },
        headers=headers,
    )
    assert unbalanced.status_code == 422

    submitted = await client.post(f"/api/v1/finance/vouchers/{vid}/submit", headers=headers)
    assert submitted.status_code == 200
    early_post = await client.post(f"/api/v1/finance/vouchers/{vid}/post", headers=headers)
    assert early_post.status_code == 400
    self_review = await client.post(f"/api/v1/finance/vouchers/{vid}/review", json={"approve": True}, headers=headers)
    assert self_review.status_code == 409

    reviewer = await client.post(
        "/api/v1/iam/users",
        json={"username": "accountant1", "display_name": "会计复核", "password": "password123"},
        headers=headers,
    )
    reviewer_id = reviewer.json()["id"]
    await client.post(f"/api/v1/iam/users/{reviewer_id}/roles", json={"role_code": "accountant"}, headers=headers)
    reviewer_token = await _login(client, "accountant1", "password123")
    reviewed = await client.post(
        f"/api/v1/finance/vouchers/{vid}/review", json={"approve": True}, headers=_h(reviewer_token),
    )
    assert reviewed.status_code == 200
    posted = await client.post(f"/api/v1/finance/vouchers/{vid}/post", headers=_h(reviewer_token))
    assert posted.status_code == 200
    assert posted.json()["status"] == "posted"

    tb = await client.get("/api/v1/finance/reports/trial-balance", headers=headers)
    assert tb.status_code == 200
    assert tb.json()["total_debit"] == tb.json()["total_credit"] == 10000
    assert by_code["1002"] in [l["account_id"] for l in posted.json()["lines"]]


async def test_inventory_and_datatable(client):
    token = await _login(client)
    headers = _h(token)

    material = await client.post(
        "/api/v1/inventory/materials",
        json={"code": "M-001", "name": "打印纸", "stock_qty": 5, "safety_stock": 10},
        headers=headers,
    )
    assert material.status_code == 200
    stats = await client.get("/api/v1/inventory/stats", headers=headers)
    assert stats.json()["low_stock"] == 1

    table = await client.post(
        "/api/v1/data-tables",
        json={"name": "供应商名录", "fields": [{"key": "name", "label": "名称"}, {"key": "level", "label": "等级"}]},
        headers=headers,
    )
    assert table.status_code == 200
    tid = table.json()["id"]
    rec = await client.post(
        f"/api/v1/data-tables/{tid}/records", json={"data": {"name": "甲公司", "level": "A"}}, headers=headers
    )
    assert rec.status_code == 200
    bad = await client.post(
        f"/api/v1/data-tables/{tid}/records", json={"data": {"unknown": 1}}, headers=headers
    )
    assert bad.status_code == 422
    detail = await client.get(f"/api/v1/data-tables/{tid}", headers=headers)
    assert len(detail.json()["records"]) == 1
