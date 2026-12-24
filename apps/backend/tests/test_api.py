async def test_health(client):
    response = await client.get("/health")
    assert response.status_code == 200
    assert response.json()["ok"] is True


async def test_unauthorized_me(client):
    response = await client.get("/api/v1/auth/me")
    assert response.status_code == 401
    assert response.json()["code"] == "unauthorized"


async def test_login_and_me(client):
    response = await client.post(
        "/api/v1/auth/login", json={"username": "admin", "password": "admin123"}
    )
    assert response.status_code == 200
    data = response.json()
    assert data["access_token"]
    assert data["actor"]["username"] == "admin"
    assert data["actor"]["is_system_admin"] is True

    me = await client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {data['access_token']}"}
    )
    assert me.status_code == 200
    assert me.json()["actor"]["username"] == "admin"


async def test_login_wrong_password(client):
    response = await client.post(
        "/api/v1/auth/login", json={"username": "admin", "password": "wrong"}
    )
    assert response.status_code == 401
    assert response.json()["code"] == "invalid_credentials"


async def test_demo_member_effective_permissions(client):
    response = await client.post(
        "/api/v1/auth/login", json={"username": "demo", "password": "demo1234"}
    )
    assert response.status_code == 200
    actor = response.json()["actor"]
    assert actor["is_system_admin"] is False
    assert "member" in actor["role_codes"]
    assert actor["permissions"]["workflow.self"] == "edit"
    assert actor["permissions"]["crm.customer"] == "read"


async def test_platform_meta(client):
    login = await client.post(
        "/api/v1/auth/login", json={"username": "admin", "password": "admin123"}
    )
    token = login.json()["access_token"]
    response = await client.get(
        "/api/v1/platform/meta", headers={"Authorization": f"Bearer {token}"}
    )
    assert response.status_code == 200
    data = response.json()
    module_names = {m["name"] for m in data["modules"]}
    assert {"platform", "iam", "ai", "agent"} <= module_names
    permission_keys = {p["key"] for p in data["permissions"]}
    assert "iam.roles" in permission_keys
    assert "ai.gateway" in permission_keys
    tool_names = {t["name"] for t in data["tools"]}
    assert "platform_whoami" in tool_names


async def test_member_cannot_list_roles(client):
    login = await client.post(
        "/api/v1/auth/login", json={"username": "demo", "password": "demo1234"}
    )
    token = login.json()["access_token"]
    response = await client.get(
        "/api/v1/iam/roles", headers={"Authorization": f"Bearer {token}"}
    )
    assert response.status_code == 403
    assert response.json()["code"] == "forbidden"


async def test_admin_can_list_roles(client):
    login = await client.post(
        "/api/v1/auth/login", json={"username": "admin", "password": "admin123"}
    )
    token = login.json()["access_token"]
    response = await client.get(
        "/api/v1/iam/roles", headers={"Authorization": f"Bearer {token}"}
    )
    assert response.status_code == 200
    codes = {r["code"] for r in response.json()["items"]}
    assert {"system_admin", "member"} <= codes
