"""账号安全、邮箱找回密码、默认角色与通知邮件的集成测试。"""
import re

from app.modules.platform import mailer


async def _login(client, username="admin", password="admin123") -> str:
    result = await client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert result.status_code == 200, result.text
    return result.json()["access_token"]


def _headers(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


async def _configure_smtp(client, token: str) -> None:
    result = await client.put(
        "/api/v1/platform/settings/smtp",
        json={
            "host": "smtp.example.com",
            "port": 587,
            "security": "starttls",
            "from_email": "notify@example.com",
        },
        headers=_headers(token),
    )
    assert result.status_code == 200


async def test_first_login_password_change_and_default_role_templates(client):
    token = await _login(client)
    headers = _headers(token)
    meta = (await client.get("/api/v1/platform/meta", headers=headers)).json()
    assert meta["actor"]["must_change_password"] is True
    assert meta["setup"]["setup_completed"] is False

    wrong = await client.post(
        "/api/v1/auth/change-password",
        json={"current_password": "wrong", "new_password": "newadmin123"},
        headers=headers,
    )
    assert wrong.status_code == 422
    assert wrong.json()["code"] == "invalid_password"

    weak = await client.post(
        "/api/v1/auth/change-password",
        json={"current_password": "admin123", "new_password": "onlyletters"},
        headers=headers,
    )
    assert weak.status_code == 422
    assert weak.json()["code"] == "weak_password"

    changed = await client.post(
        "/api/v1/auth/change-password",
        json={"current_password": "admin123", "new_password": "newadmin123"},
        headers=headers,
    )
    assert changed.status_code == 200
    meta = (await client.get("/api/v1/platform/meta", headers=headers)).json()
    assert meta["actor"]["must_change_password"] is False

    old_login = await client.post("/api/v1/auth/login", json={"username": "admin", "password": "admin123"})
    assert old_login.status_code == 401
    await _login(client, password="newadmin123")

    roles = (await client.get("/api/v1/iam/roles", headers=headers)).json()["items"]
    codes = {role["code"] for role in roles}
    assert {"workflow_admin", "inventory_manager", "meeting_manager", "data_manager", "ai_admin"} <= codes

    created = await client.post(
        "/api/v1/iam/users",
        json={"username": "first_user", "password": "initial123", "email": "first@example.com"},
        headers=headers,
    )
    assert created.status_code == 200
    first_login = await client.post(
        "/api/v1/auth/login", json={"username": "first_user", "password": "initial123"},
    )
    assert first_login.json()["actor"]["must_change_password"] is True
    duplicate_email = await client.post(
        "/api/v1/iam/users",
        json={"username": "duplicate_email", "password": "initial123", "email": "first@example.com"},
        headers=headers,
    )
    assert duplicate_email.status_code == 409
    assert duplicate_email.json()["code"] == "email_exists"


async def test_email_password_reset_is_hashed_single_use_and_branded(client, session_factory, monkeypatch):
    token = await _login(client)
    headers = _headers(token)
    brand = await client.post(
        "/api/v1/platform/setup/company",
        json={"name": "安全测试企业", "app_name": "安全协同", "public_base_url": "https://safe.example.com"},
        headers=headers,
    )
    assert brand.status_code == 200
    public = await client.get("/api/v1/platform/branding")
    assert public.json() == {"app_name": "安全协同", "company_name": "安全测试企业", "is_dev": True}
    await _configure_smtp(client, token)

    sent: list[tuple[str, str, str]] = []

    def fake_send(_config, recipient, subject, body):
        sent.append((recipient, subject, body))

    monkeypatch.setattr(mailer, "_send_sync", fake_send)
    unknown = await client.post("/api/v1/auth/password-reset/request", json={"email": "unknown@example.com"})
    assert unknown.status_code == 200
    assert sent == []

    requested = await client.post("/api/v1/auth/password-reset/request", json={"email": "ADMIN@example.com"})
    assert requested.status_code == 200
    assert len(sent) == 1
    recipient, subject, body = sent[0]
    assert recipient == "admin@example.com"
    assert "安全协同" in subject
    code = re.search(r"验证码为：(\d{6})", body).group(1)

    from sqlalchemy import select
    from app.modules.iam.models import EmailVerificationCode

    async with session_factory() as db:
        stored = (await db.execute(select(EmailVerificationCode))).scalars().all()
        assert len(stored) == 1
        assert code not in (stored[0].code_hash,)

    wrong = await client.post(
        "/api/v1/auth/password-reset/confirm",
        json={"email": "admin@example.com", "code": "000000", "new_password": "resetadmin123"},
    )
    assert wrong.status_code == 422
    confirmed = await client.post(
        "/api/v1/auth/password-reset/confirm",
        json={"email": "admin@example.com", "code": code, "new_password": "resetadmin123"},
    )
    assert confirmed.status_code == 200
    replay = await client.post(
        "/api/v1/auth/password-reset/confirm",
        json={"email": "admin@example.com", "code": code, "new_password": "resetadmin456"},
    )
    assert replay.status_code == 422

    old_login = await client.post("/api/v1/auth/login", json={"username": "admin", "password": "admin123"})
    assert old_login.status_code == 401
    old_session = await client.get("/api/v1/auth/me", headers=headers)
    assert old_session.status_code == 401
    assert old_session.json()["code"] == "session_revoked"
    await _login(client, password="resetadmin123")


async def test_password_reset_requires_smtp_and_limits_attempts(client, session_factory, monkeypatch):
    token = await _login(client)
    missing = await client.post("/api/v1/auth/password-reset/request", json={"email": "admin@example.com"})
    assert missing.status_code == 503
    await _configure_smtp(client, token)

    sent: list[str] = []

    def fake_send(_config, _recipient, _subject, body):
        sent.append(body)

    monkeypatch.setattr(mailer, "_send_sync", fake_send)
    await client.post("/api/v1/auth/password-reset/request", json={"email": "admin@example.com"})
    code = re.search(r"验证码为：(\d{6})", sent[0]).group(1)
    for _ in range(5):
        result = await client.post(
            "/api/v1/auth/password-reset/confirm",
            json={"email": "admin@example.com", "code": "000000", "new_password": "resetadmin123"},
        )
        assert result.status_code == 422
    exhausted = await client.post(
        "/api/v1/auth/password-reset/confirm",
        json={"email": "admin@example.com", "code": code, "new_password": "resetadmin123"},
    )
    assert exhausted.status_code == 422


async def test_workflow_sends_branded_task_email_and_survives_mail_failure(client, monkeypatch):
    token = await _login(client)
    headers = _headers(token)
    await client.post(
        "/api/v1/platform/setup/company",
        json={"name": "流程企业", "app_name": "流程协同", "public_base_url": "https://flow.example.com"},
        headers=headers,
    )
    await _configure_smtp(client, token)
    actor = (await client.get("/api/v1/auth/me", headers=headers)).json()["actor"]
    graph = {
        "nodes": [
            {"id": "start", "type": "start"},
            {"id": "approve", "type": "approver", "config": {"title": "负责人审批", "assignee_ids": [actor["user_id"]]}},
            {"id": "end", "type": "end"},
        ],
        "edges": [{"source": "start", "target": "approve"}, {"source": "approve", "target": "end"}],
    }
    definition = await client.post(
        "/api/v1/workflow/definitions",
        json={"name": "通知测试", "status": "published", "graph": graph},
        headers=headers,
    )
    sent: list[tuple[str, str, str]] = []

    def fake_send(_config, recipient, subject, body):
        sent.append((recipient, subject, body))

    monkeypatch.setattr(mailer, "_send_sync", fake_send)
    instance = await client.post(
        "/api/v1/workflow/instances",
        json={"definition_id": definition.json()["id"], "title": "采购申请", "form_data": {}},
        headers=headers,
    )
    assert instance.status_code == 200
    assert len(sent) == 1
    assert sent[0][0] == "admin@example.com"
    assert "流程协同" in sent[0][1]
    assert "https://flow.example.com/#/inbox" in sent[0][2]

    def broken_send(*_args):
        raise OSError("SMTP temporarily unavailable")

    monkeypatch.setattr(mailer, "_send_sync", broken_send)
    second = await client.post(
        "/api/v1/workflow/instances",
        json={"definition_id": definition.json()["id"], "title": "邮件故障不影响申请", "form_data": {}},
        headers=headers,
    )
    assert second.status_code == 200
