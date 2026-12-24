from collections.abc import AsyncIterator

from sqlalchemy import inspect, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from app.core.config import settings


class Base(DeclarativeBase):
    """全局 Declarative Base。模型表名带域前缀（iam_/ai_/crm_...）。"""


engine = create_async_engine(settings.database_url, future=True)
SessionLocal = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


async def get_db() -> AsyncIterator[AsyncSession]:
    async with SessionLocal() as session:
        yield session


def session_scope() -> AsyncSession:
    """供脱离请求上下文的代码（工具处理器、后台任务）获取会话。

    读取模块级 SessionLocal，测试可通过替换 `app.core.db.SessionLocal` 注入测试库。
    """
    return SessionLocal()


async def init_db() -> None:
    """开发/测试便捷建表；生产 schema 演进以 Alembic 为准。"""
    if not settings.auto_create_tables:
        return
    # 确保所有模块模型已注册到 metadata
    import app.modules  # noqa: F401

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        # 轻量兼容历史开发库：生产仍以 Alembic 管理变更
        for table, column, ddl in (
            ("fin_vouchers", "account_set_id", "VARCHAR(36)"),
            ("iam_users", "must_change_password", "BOOLEAN DEFAULT FALSE"),
            ("iam_users", "password_changed_at", "DATETIME"),
        ):
            columns = await conn.run_sync(lambda sync_conn: inspect(sync_conn).get_columns(table))
            if column not in {item["name"] for item in columns}:
                await conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}"))
        await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_fin_vouchers_account_set_id ON fin_vouchers (account_set_id)"))
