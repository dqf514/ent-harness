async def _login(client, username="admin", password="admin123") -> str:
    res = await client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert res.status_code == 200
    return res.json()["access_token"]


def _h(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


async def test_crm_customer_lifecycle(client):
    token = await _login(client)
    headers = _h(token)

    created = await client.post(
        "/api/v1/crm/customers",
        json={"name": "远山科技", "industry": "软件", "contact_name": "李经理", "contact_phone": "13800000000"},
        headers=headers,
    )
    assert created.status_code == 200
    customer = created.json()
    cid = customer["id"]
    assert customer["name"] == "远山科技"

    listed = await client.get("/api/v1/crm/customers?q=远山", headers=headers)
    assert listed.status_code == 200
    assert listed.json()["total"] == 1

    updated = await client.patch(
        f"/api/v1/crm/customers/{cid}", json={"status": "active", "notes": "重点客户"}, headers=headers
    )
    assert updated.status_code == 200
    assert updated.json()["status"] == "active"

    followup = await client.post(
        f"/api/v1/crm/customers/{cid}/followups",
        json={"content": "首次拜访", "next_step": "下周提交方案"},
        headers=headers,
    )
    assert followup.status_code == 200

    detail = await client.get(f"/api/v1/crm/customers/{cid}", headers=headers)
    assert detail.status_code == 200
    assert len(detail.json()["followups"]) == 1

    stats = await client.get("/api/v1/crm/stats", headers=headers)
    assert stats.status_code == 200
    assert stats.json()["customers"] == 1

    deleted = await client.delete(f"/api/v1/crm/customers/{cid}", headers=headers)
    assert deleted.status_code == 409
    assert deleted.json()["code"] == "customer_has_activity"

    followup_deleted = await client.delete(f"/api/v1/crm/followups/{followup.json()['id']}", headers=headers)
    assert followup_deleted.status_code == 200
    deleted = await client.delete(f"/api/v1/crm/customers/{cid}", headers=headers)
    assert deleted.status_code == 200


async def test_crm_member_cannot_create_customer(client):
    # demo 只有 crm.customer: read
    token = await _login(client, "demo", "demo1234")
    res = await client.post("/api/v1/crm/customers", json={"name": "x"}, headers=_h(token))
    assert res.status_code == 403
    assert res.json()["code"] == "forbidden"


async def test_crm_private_customer_hidden_from_others(client):
    admin = await _login(client)
    demo = await _login(client, "demo", "demo1234")
    created = await client.post(
        "/api/v1/crm/customers",
        json={"name": "私密客户", "is_private": True},
        headers=_h(admin),
    )
    cid = created.json()["id"]
    # demo 没有编辑权限，先给 demo 一个销售主管角色
    roles = (await client.get("/api/v1/iam/roles", headers=_h(admin))).json()["items"]
    crm_role = next(r for r in roles if r["code"] == "crm_manager")
    users = (await client.get("/api/v1/iam/users", headers=_h(admin))).json()["items"]
    demo_user = next(u for u in users if u["username"] == "demo")
    assigned = await client.post(
        f"/api/v1/iam/users/{demo_user['id']}/roles",
        json={"role_code": crm_role["code"]},
        headers=_h(admin),
    )
    assert assigned.status_code == 200

    listed = await client.get("/api/v1/crm/customers", headers=_h(demo))
    assert all(item["id"] != cid for item in listed.json()["items"])


async def test_kb_lifecycle_and_search(client):
    token = await _login(client)
    headers = _h(token)

    kb = await client.post("/api/v1/kb/kbs", json={"name": "制度库"}, headers=headers)
    assert kb.status_code == 200
    kb_id = kb.json()["id"]

    doc = await client.post(
        f"/api/v1/kb/kbs/{kb_id}/documents",
        json={"title": "差旅制度", "content": "员工出差需提前申请，住宿标准每晚 500 元以内。" * 30},
        headers=headers,
    )
    assert doc.status_code == 200
    assert doc.json()["chunks"] >= 1

    found = await client.get("/api/v1/kb/search?q=住宿标准", headers=headers)
    assert found.status_code == 200
    assert found.json()["items"]
    assert found.json()["items"][0]["document_title"] == "差旅制度"


async def test_iam_role_matrix_update_and_user_assignment(client):
    token = await _login(client)
    headers = _h(token)

    created = await client.post(
        "/api/v1/iam/roles",
        json={"code": "auditor", "name": "审计员", "levels": {"platform.audit": "read"}},
        headers=headers,
    )
    assert created.status_code == 200
    role_id = created.json()["id"]

    updated = await client.put(
        f"/api/v1/iam/roles/{role_id}",
        json={"name": "审计员", "description": "只读审计", "levels": {"platform.audit": "read", "crm.customer": "read"}},
        headers=headers,
    )
    assert updated.status_code == 200
    assert updated.json()["levels"]["crm.customer"] == "read"

    deleted = await client.delete(f"/api/v1/iam/roles/{role_id}", headers=headers)
    assert deleted.status_code == 200
