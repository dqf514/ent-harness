async def _login(client, username="admin", password="admin123") -> str:
    res = await client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert res.status_code == 200
    return res.json()["access_token"]


def _h(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


async def test_personal_token_lifecycle(client):
    token = await _login(client)
    headers = _h(token)
    created = await client.post("/api/v1/iam/tokens", json={"name": "cli", "expires_days": 30}, headers=headers)
    assert created.status_code == 200
    raw = created.json()["token"]
    assert raw.startswith("ent_")
    tid = created.json()["id"]

    me = await client.get("/api/v1/auth/me", headers=_h(raw))
    assert me.status_code == 200
    assert me.json()["actor"]["username"] == "admin"

    listed = await client.get("/api/v1/iam/tokens", headers=headers)
    assert any(t["id"] == tid for t in listed.json()["items"])

    revoked = await client.delete(f"/api/v1/iam/tokens/{tid}", headers=headers)
    assert revoked.status_code == 200
    me2 = await client.get("/api/v1/auth/me", headers=_h(raw))
    assert me2.status_code == 401


async def test_customer_360_includes_workflow_instances(client):
    token = await _login(client)
    headers = _h(token)
    customer = (await client.post("/api/v1/crm/customers", json={"name": "360 客户"}, headers=headers)).json()
    me = (await client.get("/api/v1/auth/me", headers=headers)).json()["actor"]["user_id"]
    graph = {
        "nodes": [
            {"id": "start", "type": "start"},
            {"id": "a", "type": "approver", "config": {"title": "审批", "assignee_ids": [me], "apv_rel": "or"}},
            {"id": "end", "type": "end"},
        ],
        "edges": [{"source": "start", "target": "a"}, {"source": "a", "target": "end"}],
    }
    definition = (
        await client.post("/api/v1/workflow/definitions", json={"name": "合同审批", "graph": graph, "status": "published"}, headers=headers)
    ).json()
    await client.post(
        "/api/v1/workflow/instances",
        json={"definition_id": definition["id"], "title": "客户合同", "form_data": {"customer_id": customer["id"]}},
        headers=headers,
    )
    res = await client.get(f"/api/v1/crm/customers/{customer['id']}/360", headers=headers)
    assert res.status_code == 200
    assert len(res.json()["workflow_instances"]) == 1
    assert res.json()["workflow_instances"][0]["title"] == "客户合同"
