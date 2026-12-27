async def _login(client, username="admin", password="admin123") -> str:
    res = await client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert res.status_code == 200
    return res.json()["access_token"]


def _h(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


async def test_meeting_lifecycle(client):
    token = await _login(client)
    headers = _h(token)

    created = await client.post(
        "/api/v1/meeting/meetings",
        json={"title": "周会", "description": "每周同步", "duration_minutes": 30},
        headers=headers,
    )
    assert created.status_code == 200
    meeting = created.json()
    mid = meeting["id"]
    assert meeting["meeting_code"]
    assert meeting["status"] == "scheduled"

    listed = await client.get("/api/v1/meeting/meetings", headers=headers)
    assert listed.status_code == 200
    assert any(m["id"] == mid for m in listed.json()["items"])

    joined = await client.post(f"/api/v1/meeting/meetings/{mid}/join", json={"password": ""}, headers=headers)
    assert joined.status_code == 200
    assert joined.json()["role"] == "host"
    assert joined.json()["livekit_configured"] is False

    rec = await client.post(
        f"/api/v1/meeting/meetings/{mid}/recordings",
        json={"title": "周会录制", "transcript": "大家讨论了预算和排期。"},
        headers=headers,
    )
    assert rec.status_code == 200
    rid = rec.json()["id"]

    ai = await client.post(f"/api/v1/meeting/recordings/{rid}/ai", headers=headers)
    assert ai.status_code == 200
    assert ai.json()["ai_status"] == "pending"

    saved = await client.put(
        f"/api/v1/meeting/recordings/{rid}/minutes",
        json={"summary": "会议纪要：确认预算与排期。"},
        headers=headers,
    )
    assert saved.status_code == 200
    assert saved.json()["ai_status"] == "done"

    ended = await client.post(f"/api/v1/meeting/meetings/{mid}/end", headers=headers)
    assert ended.status_code == 200
    assert ended.json()["status"] == "ended"


async def test_join_by_code_and_related_history(client):
    admin = await _login(client)
    created = await client.post("/api/v1/meeting/meetings", json={"title": "快速会议", "allow_guest": True}, headers=_h(admin))
    meeting = created.json()
    demo = await _login(client, "demo", "demo1234")
    before = await client.get("/api/v1/meeting/meetings", headers=_h(demo))
    assert before.json()["items"] == []
    joined = await client.post("/api/v1/meeting/join-code", json={"meeting_code": meeting["meeting_code"], "password": ""}, headers=_h(demo))
    assert joined.status_code == 200, joined.text
    assert joined.json()["role"] == "participant"
    after = await client.get("/api/v1/meeting/meetings", headers=_h(demo))
    assert [item["id"] for item in after.json()["items"]] == [meeting["id"]]
    unknown = await client.post("/api/v1/meeting/join-code", json={"meeting_code": "000000000"}, headers=_h(demo))
    assert unknown.status_code == 404


def test_livekit_token_issuance(monkeypatch):
    from app.core.config import settings
    from app.modules.meeting import lk

    monkeypatch.setattr(settings, "livekit_api_key", "devkey")
    monkeypatch.setattr(settings, "livekit_api_secret", "devsecret-at-least-32-characters-long")
    token = lk.issue_token(identity="u1", name="User", room="ent-123456789", role="host", meeting_code="123456789")
    payload = lk.verify_jwt(token)
    assert payload["sub"] == "u1"
    assert payload["video"]["room"] == "ent-123456789"
    assert payload["video"]["roomAdmin"] is True


async def test_meeting_requires_permission(client):
    demo = await _login(client, "demo", "demo1234")
    res = await client.post("/api/v1/meeting/meetings", json={"title": "x"}, headers=_h(demo))
    assert res.status_code == 403


async def test_meeting_sso_ticket_is_single_use(client, monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "meeting_sso_service_key", "test-meeting-sso-key")
    admin = await _login(client)
    issued = await client.get("/api/v1/meeting/sso/ticket", headers=_h(admin))
    assert issued.status_code == 200, issued.text
    ticket = issued.json()["ticket"]
    denied = await client.post("/api/v1/auth/sso/verify", json={"ticket": ticket}, headers={"X-API-Key": "wrong"})
    assert denied.status_code == 401
    verified = await client.post("/api/v1/auth/sso/verify", json={"ticket": ticket}, headers={"X-API-Key": "test-meeting-sso-key"})
    assert verified.status_code == 200
    assert verified.json()["code"] == 0
    assert verified.json()["data"]["username"] == "admin"
    replay = await client.post("/api/v1/auth/sso/verify", json={"ticket": ticket}, headers={"X-API-Key": "test-meeting-sso-key"})
    assert replay.status_code == 401
    assert replay.json()["code"] == 20024
