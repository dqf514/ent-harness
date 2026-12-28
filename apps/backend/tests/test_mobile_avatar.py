from io import BytesIO
from PIL import Image
from sqlalchemy import select

from app.core.security import create_file_token
from app.modules.iam.models import User


async def _login(client, username="admin", password="admin123"):
    response = await client.post("/api/v1/auth/login", json={"username": username, "password": password})
    return response.json()["access_token"]


def _h(token):
    return {"Authorization": f"Bearer {token}"}


def _image_bytes(fmt="PNG"):
    buffer = BytesIO()
    Image.new("RGB", (600, 300), (40, 110, 180)).save(buffer, format=fmt)
    return buffer.getvalue()


async def test_avatar_upload_replace_serve_and_delete(client, tmp_path, monkeypatch):
    from app.core.config import settings
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path))
    token = await _login(client)
    profile = await client.get("/api/v1/iam/profile", headers=_h(token))
    assert profile.json()["avatar_url"] == ""
    user_id = (await client.get("/api/v1/auth/me", headers=_h(token))).json()["actor"]["user_id"]

    first = await client.post("/api/v1/iam/profile/avatar", files={"file": ("avatar.png", _image_bytes("PNG"), "image/png")}, headers=_h(token))
    assert first.status_code == 200, first.text
    first_url = first.json()["avatar_url"]
    assert first_url
    fetched = await client.get(first_url)
    assert fetched.status_code == 200 and fetched.headers["content-type"].startswith("image/jpeg")
    with Image.open(BytesIO(fetched.content)) as image:
        assert image.size == (512, 512) and image.format == "JPEG"
    first_stored = tmp_path / "avatars" / user_id
    old_files = list(first_stored.glob("*.jpg"))
    assert len(old_files) == 1

    second = await client.post("/api/v1/iam/profile/avatar", files={"file": ("avatar.webp", _image_bytes("WEBP"), "image/webp")}, headers=_h(token))
    assert second.status_code == 200
    assert second.json()["avatar_url"] != first_url and not old_files[0].exists()
    assert (await client.get(second.json()["avatar_url"])).status_code == 200



async def test_avatar_cross_user_viewer_and_profile_preservation(client, session_factory, tmp_path, monkeypatch):
    from app.core.config import settings
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path))
    token = await _login(client)
    saved = await client.post("/api/v1/iam/profile/avatar", files={"file": ("a.jpg", _image_bytes("JPEG"), "image/jpeg")}, headers=_h(token))
    user_id = (await client.get("/api/v1/auth/me", headers=_h(token))).json()["actor"]["user_id"]
    demo_user_id = None
    async with session_factory() as db:
        demo_user_id = (await db.execute(select(User.id).where(User.username == "demo"))).scalar_one()
    own_viewer_token = create_file_token(demo_user_id)
    cross = await client.get(f"/api/v1/iam/avatars/{user_id}?t={own_viewer_token}")
    assert cross.status_code == 200
    stale_token = create_file_token(demo_user_id, session_version=999)
    assert (await client.get(f"/api/v1/iam/avatars/{user_id}?t={stale_token}")).status_code == 401
    assert (await client.get(f"/api/v1/iam/avatars/{user_id}?t=invalid")).status_code == 401

    bank = {"label": "工资卡", "bank_name": "测试银行", "account_name": "管理员", "account_number": "6222000011112222", "is_primary": True}
    contact = {"name": "家人", "relationship": "家属", "phone": "13900001111", "is_primary": True}
    profile = await client.get("/api/v1/iam/profile", headers=_h(token))
    current = profile.json()
    update = await client.put("/api/v1/iam/profile", json={"display_name": "新姓名", "phone": "13912345678", "bank_accounts": current["bank_accounts"] + [bank], "emergency_contacts": current["emergency_contacts"] + [contact]}, headers=_h(token))
    assert update.status_code == 200
    again = await client.put("/api/v1/iam/profile", json={"display_name": "再次修改", "phone": "13987654321", "bank_accounts": update.json()["bank_accounts"], "emergency_contacts": update.json()["emergency_contacts"]}, headers=_h(token))
    assert again.json()["bank_accounts"] and again.json()["emergency_contacts"]
    assert again.json()["avatar_url"] == saved.json()["avatar_url"]

    removed = await client.delete("/api/v1/iam/profile/avatar", headers=_h(token))
    assert removed.status_code == 200 and removed.json()["avatar_url"] == ""
    assert (await client.get(again.json()["avatar_url"])).status_code == 404


async def test_avatar_rejects_spoofed_svg_and_oversized_files(client, tmp_path, monkeypatch):
    from app.core.config import settings
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path))
    token = await _login(client)
    bad_text = await client.post("/api/v1/iam/profile/avatar", files={"file": ("fake.png", b"not-an-image", "image/png")}, headers=_h(token))
    assert bad_text.status_code == 422
    svg = await client.post("/api/v1/iam/profile/avatar", files={"file": ("x.svg", b'<svg xmlns="http://www.w3.org/2000/svg"></svg>', "image/svg+xml")}, headers=_h(token))
    assert svg.status_code == 422
    huge = await client.post("/api/v1/iam/profile/avatar", files={"file": ("big.png", b"x" * (8 * 1024 * 1024 + 10), "image/png")}, headers=_h(token))
    assert huge.status_code == 422
    root = tmp_path / "avatars"
    assert not root.exists() or not list(root.rglob("*.jpg"))
