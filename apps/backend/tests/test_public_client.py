"""官网首次注册、客户端登录交接与安装包下载安全测试。"""
import json
import importlib

import pytest
from sqlalchemy import select

from app.modules.iam.models import ClientHandoff

site_router = importlib.import_module("app.modules.platform.site_router")


async def test_legacy_company_does_not_open_public_registration(client, session_factory):
    from app.core.settings_store import SystemSetting

    async with session_factory() as db:
        brand = await db.get(SystemSetting, "brand")
        await db.delete(brand)
        await db.commit()
    site = await client.get("/api/v1/public/site")
    assert site.status_code == 200
    assert site.json()["registration_available"] is False


async def test_production_rejects_default_secret(monkeypatch):
    from app.core.config import settings
    from app.main import create_app

    monkeypatch.setattr(settings, "env", "production")
    monkeypatch.setattr(settings, "secret_key", "change-me-in-production-please-use-a-long-random-string")
    app = create_app()
    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        async with app.router.lifespan_context(app):
            pass


async def test_first_web_registration_creates_owner_and_closes_registration(client):
    site = await client.get("/api/v1/public/site")
    assert site.status_code == 200
    assert site.json()["registration_available"] is True

    registered = await client.post("/api/v1/public/register", json={
        "company_name": "新客户企业",
        "display_name": "企业负责人",
        "email": "owner@newco.example.com",
        "password": "ownerpass123",
    })
    assert registered.status_code == 200, registered.text
    payload = registered.json()
    assert payload["actor"]["is_system_admin"] is True
    assert payload["actor"]["must_change_password"] is False
    headers = {"Authorization": f"Bearer {payload['access_token']}"}
    meta = (await client.get("/api/v1/platform/meta", headers=headers)).json()
    assert meta["setup"]["company"]["name"] == "新客户企业"
    assert meta["setup"]["setup_completed"] is False

    # 官网注册替代全新安装的默认引导账号。
    bootstrap = await client.post("/api/v1/auth/login", json={"username": "admin", "password": "admin123"})
    assert bootstrap.status_code == 401
    closed = await client.get("/api/v1/public/site")
    assert closed.json()["registration_available"] is False
    duplicate = await client.post("/api/v1/public/register", json={
        "company_name": "另一企业", "display_name": "另一用户", "email": "other@example.com", "password": "otherpass123",
    })
    assert duplicate.status_code == 403


async def test_client_handoff_is_single_use_and_restores_identity(client, session_factory):
    login = await client.post("/api/v1/auth/login", json={"username": "admin", "password": "admin123"})
    token = login.json()["access_token"]
    issued = await client.post("/api/v1/auth/client-handoff", headers={"Authorization": f"Bearer {token}"})
    assert issued.status_code == 200
    ticket = issued.json()["ticket"]
    assert ticket.startswith("ent_connect_")
    assert issued.json()["expires_in"] == 120

    async with session_factory() as db:
        row = (await db.execute(select(ClientHandoff))).scalar_one()
        assert row.code_hash != ticket
        assert ticket not in row.code_hash

    exchanged = await client.post("/api/v1/auth/client-handoff/exchange", json={"ticket": ticket})
    assert exchanged.status_code == 200
    desktop_token = exchanged.json()["access_token"]
    me = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {desktop_token}"})
    assert me.status_code == 200
    assert me.json()["actor"]["username"] == "admin"
    replay = await client.post("/api/v1/auth/client-handoff/exchange", json={"ticket": ticket})
    assert replay.status_code == 422
    assert replay.json()["code"] == "handoff_expired"


async def test_download_manifest_and_file_whitelist(client, tmp_path, monkeypatch):
    installer = tmp_path / "entharness-0.1.0-win-x64.exe"
    installer.write_bytes(b"test-installer-content")
    (tmp_path / "downloads.json").write_text(json.dumps({"items": [{
        "platform": "windows", "arch": "x64", "version": "0.1.0",
        "filename": installer.name, "size": installer.stat().st_size, "sha256": "abc123",
    }]}), encoding="utf-8")
    (tmp_path / "latest.yml").write_text("version: 0.1.0\npath: entharness-0.1.0-win-x64.exe\n", encoding="utf-8")
    (tmp_path / f"{installer.name}.blockmap").write_bytes(b"blockmap")
    monkeypatch.setattr(site_router, "_download_dir", lambda: tmp_path)

    site = (await client.get("/api/v1/public/site")).json()
    assert site["downloads"][0]["filename"] == installer.name
    download = await client.get(f"/api/v1/public/downloads/{installer.name}")
    assert download.status_code == 200
    assert download.content == b"test-installer-content"
    assert download.headers["x-content-type-options"] == "nosniff"
    missing = await client.get("/api/v1/public/downloads/other.exe")
    assert missing.status_code == 404
    latest = await client.get("/api/v1/public/client-updates/latest.yml")
    assert latest.status_code == 200
    assert latest.headers["cache-control"] == "no-cache, no-store, must-revalidate"
    blockmap = await client.get(f"/api/v1/public/client-updates/{installer.name}.blockmap")
    assert blockmap.status_code == 200
    assert blockmap.content == b"blockmap"
    stale = await client.get("/api/v1/public/client-updates/entharness-0.0.1-win-x64.exe")
    assert stale.status_code == 404
