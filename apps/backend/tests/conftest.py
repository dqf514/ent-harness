import httpx
import importlib
import pytest_asyncio
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

import app.modules  # noqa: F401 — 注册全部模型
from app.core import db as db_module
from app.core.db import Base, get_db
from app.main import create_app
from app.modules.iam.service import seed_defaults


@pytest_asyncio.fixture
async def engine():
    eng = create_async_engine(
        "sqlite+aiosqlite://",
        poolclass=StaticPool,
        connect_args={"check_same_thread": False},
    )
    async with eng.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield eng
    await eng.dispose()


@pytest_asyncio.fixture
async def session_factory(engine):
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as session:
        await seed_defaults(session)
        from app.modules.finance.service import seed_defaults as seed_finance_defaults

        await seed_finance_defaults(session)
        await session.commit()
    return factory


@pytest_asyncio.fixture
async def client(session_factory):
    app = create_app()

    async def override_get_db():
        async with session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    # 工具处理器等脱离请求的会话也指向测试库
    original_local = db_module.SessionLocal
    db_module.SessionLocal = session_factory
    transport = httpx.ASGITransport(app=app)
    # 大量旧测试不带验证码；统一在客户端层补充测试验证码，生产逻辑不变
    iam_router_module = importlib.import_module("app.modules.iam.router")

    async def fake_verify_captcha(_db, _captcha_id, answer):
        from app.core.errors import AppError

        if answer != "TEST5":
            raise AppError("invalid_captcha", "验证码不正确", 422)

    iam_router_module.verify_captcha = fake_verify_captcha
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        original_post = c.post

        async def post_with_captcha(url, **kwargs):
            payload = kwargs.get("json")
            if (
                str(url).endswith("/auth/login")
                and isinstance(payload, dict)
                and payload.get("login_mode", "username") == "username"
                and "captcha_id" not in payload
            ):
                kwargs["json"] = {**payload, "captcha_id": "test-captcha", "captcha_answer": "TEST5"}
            return await original_post(url, **kwargs)

        c.post = post_with_captcha  # type: ignore[method-assign]
        yield c
    db_module.SessionLocal = original_local
