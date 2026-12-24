"""登录方式、验证码与记住登录状态的测试。"""
import hashlib
import importlib

import jwt
from sqlalchemy import select

from app.modules.iam.captcha import verify_captcha as real_verify_captcha
from app.modules.iam.models import LoginCaptcha


async def _captcha_and_set_known_answer(client, session_factory, answer="TEST5") -> str:
    result = await client.get("/api/v1/auth/captcha")
    assert result.status_code == 200
    payload = result.json()
    assert payload["image"].startswith("data:image/svg+xml;base64,")
    captcha_id = payload["captcha_id"]
    async with session_factory() as db:
        captcha = await db.get(LoginCaptcha, captcha_id)
        assert captcha is not None
        captcha.code_hash = hashlib.sha256(answer.encode("utf-8")).hexdigest()
        await db.commit()
    return captcha_id


async def test_captcha_required_consumed_and_email_bypass(client, session_factory):
    module = importlib.import_module("app.modules.iam.router")
    module.verify_captcha = real_verify_captcha

    captcha_id = await _captcha_and_set_known_answer(client, session_factory)
    ok = await client.post(
        "/api/v1/auth/login",
        json={"username": "admin", "password": "admin123", "captcha_id": captcha_id, "captcha_answer": "TEST5"},
    )
    assert ok.status_code == 200

    # 一次性验证码不能重复使用
    reused = await client.post(
        "/api/v1/auth/login",
        json={"username": "admin", "password": "admin123", "captcha_id": captcha_id, "captcha_answer": "TEST5"},
    )
    assert reused.status_code == 422
    assert reused.json()["code"] == "captcha_expired"

    wrong_id = await _captcha_and_set_known_answer(client, session_factory)
    wrong = await client.post(
        "/api/v1/auth/login",
        json={"username": "admin", "password": "admin123", "captcha_id": wrong_id, "captcha_answer": "WRONG"},
    )
    assert wrong.status_code == 422
    assert wrong.json()["code"] == "invalid_captcha"

    # 邮箱登录不强制图形验证码
    email = await client.post(
        "/api/v1/auth/login",
        json={"username": "admin@example.com", "password": "admin123", "login_mode": "email"},
    )
    assert email.status_code == 200
    assert email.json()["actor"]["username"] == "admin"


async def test_remember_me_token_expiry(client, session_factory):
    module = importlib.import_module("app.modules.iam.router")
    module.verify_captcha = real_verify_captcha
    captcha_id = await _captcha_and_set_known_answer(client, session_factory)
    result = await client.post(
        "/api/v1/auth/login",
        json={
            "username": "admin",
            "password": "admin123",
            "captcha_id": captcha_id,
            "captcha_answer": "TEST5",
            "remember_me": True,
        },
    )
    assert result.status_code == 200
    token = result.json()["access_token"]
    payload = jwt.decode(token, options={"verify_signature": False})
    assert payload["exp"] - payload["iat"] == 30 * 24 * 3600

    # 邮箱登录未勾选记住状态时保持默认短时效
    short = await client.post(
        "/api/v1/auth/login",
        json={"username": "admin@example.com", "password": "admin123", "login_mode": "email"},
    )
    short_payload = jwt.decode(short.json()["access_token"], options={"verify_signature": False})
    assert short_payload["exp"] - short_payload["iat"] == 24 * 3600
