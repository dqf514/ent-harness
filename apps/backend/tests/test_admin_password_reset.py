"""系统管理员重置密码、会话吊销与临时密码测试。"""
import json

from sqlalchemy import select

from app.modules.platform.models import AuditEvent


async def _login(client, username="admin", password="admin123"):
    result = await client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert result.status_code == 200, result.text
    return result.json()["access_token"]


def _h(token):
    return {"Authorization": f"Bearer {token}"}


async def test_admin_reset_revokes_old_sessions_and_requires_password_change(client, session_factory):
    admin = await _login(client)
    created = await client.post("/api/v1/iam/users", json={"username": "reset_user", "password": "initial123"}, headers=_h(admin))
    assert created.status_code == 200
    user_id = created.json()["id"]
    old_token = await _login(client, "reset_user", "initial123")
    pat = await client.post("/api/v1/iam/tokens", json={"name": "重置前令牌"}, headers=_h(old_token))
    assert pat.status_code == 200

    reset = await client.post(f"/api/v1/iam/users/{user_id}/password-reset", json={}, headers=_h(admin))
    assert reset.status_code == 200, reset.text
    result = reset.json()
    temporary = result["temporary_password"]
    assert result["generated"] is True
    assert result["revoked_personal_tokens"] == 1
    assert result["must_change_password"] is True

    old_session = await client.get("/api/v1/auth/me", headers=_h(old_token))
    assert old_session.status_code == 401
    assert old_session.json()["code"] == "session_revoked"
    old_pat = await client.get("/api/v1/auth/me", headers=_h(pat.json()["token"]))
    assert old_pat.status_code == 401
    from app.core.security import create_file_token

    old_file = await client.get(f"/api/v1/attachments/file/not-found?t={create_file_token(user_id)}")
    assert old_file.status_code == 401
    old_password = await client.post("/api/v1/auth/login", json={"username": "reset_user", "password": "initial123"})
    assert old_password.status_code == 401

    new_token = await _login(client, "reset_user", temporary)
    new_session = await client.get("/api/v1/auth/me", headers=_h(new_token))
    assert new_session.status_code == 200
    assert new_session.json()["actor"]["must_change_password"] is True
    changed = await client.post("/api/v1/auth/change-password", json={"current_password": temporary, "new_password": "userNew123"}, headers=_h(new_token))
    assert changed.status_code == 200
    await _login(client, "reset_user", "userNew123")

    async with session_factory() as db:
        event = (await db.execute(select(AuditEvent).where(AuditEvent.action == "iam.user.password_reset"))).scalars().one()
        serialized = json.dumps({"before": event.before, "after": event.after}, ensure_ascii=False)
        assert temporary not in serialized
        assert "userNew123" not in serialized
        assert event.after["session_version_incremented"] is True


async def test_admin_reset_authorization_manual_password_and_inactive_user(client):
    admin = await _login(client)
    demo = await _login(client, "demo", "demo1234")
    admin_id = (await client.get("/api/v1/auth/me", headers=_h(admin))).json()["actor"]["user_id"]
    denied = await client.post(f"/api/v1/iam/users/{admin_id}/password-reset", json={}, headers=_h(demo))
    assert denied.status_code == 403
    own = await client.post(f"/api/v1/iam/users/{admin_id}/password-reset", json={}, headers=_h(admin))
    assert own.status_code == 400
    assert own.json()["code"] == "cannot_reset_self"

    created = await client.post("/api/v1/iam/users", json={"username": "manual_reset", "password": "initial123"}, headers=_h(admin))
    user_id = created.json()["id"]
    weak = await client.post(f"/api/v1/iam/users/{user_id}/password-reset", json={"new_password": "onlyletters"}, headers=_h(admin))
    assert weak.status_code == 422
    manual = await client.post(f"/api/v1/iam/users/{user_id}/password-reset", json={"new_password": "manualNew123"}, headers=_h(admin))
    assert manual.status_code == 200
    assert manual.json()["generated"] is False
    assert manual.json()["temporary_password"] is None
    await _login(client, "manual_reset", "manualNew123")

    disabled = await client.patch(f"/api/v1/iam/users/{user_id}", json={"is_active": False}, headers=_h(admin))
    assert disabled.status_code == 200
    inactive = await client.post(f"/api/v1/iam/users/{user_id}/password-reset", json={}, headers=_h(admin))
    assert inactive.status_code == 409
    assert inactive.json()["code"] == "user_inactive"
