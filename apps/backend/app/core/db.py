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
            ("iam_users", "session_version", "INTEGER DEFAULT 0"),
            ("iam_users", "avatar_path", "VARCHAR(500) DEFAULT ''"),
            ("iam_roles", "is_active", "BOOLEAN DEFAULT TRUE"),
            ("wf_instances", "definition_version", "INTEGER DEFAULT 1"),
            ("wf_instances", "definition_snapshot", "JSON"),
            ("wf_instances", "form_schema_snapshot", "JSON DEFAULT '[]'"),
            ("wf_instances", "definition_settings", "JSON"),
            ("wf_definitions", "settings", "JSON"),
            ("fin_vouchers", "source_type", "VARCHAR(32) DEFAULT 'manual'"),
            ("fin_vouchers", "source_id", "VARCHAR(36)"),
            ("fin_vouchers", "updated_at", "DATETIME"),
            ("fin_vouchers", "reviewed_by", "VARCHAR(36)"),
            ("fin_vouchers", "reviewed_at", "DATETIME"),
            ("fin_vouchers", "review_comment", "TEXT DEFAULT ''"),
            ("fin_vouchers", "posted_by", "VARCHAR(36)"),
            ("kb_documents", "storage_path", "VARCHAR(500) DEFAULT ''"),
            ("kb_documents", "extraction_method", "VARCHAR(32) DEFAULT 'text'"),
            ("kb_documents", "page_count", "INTEGER DEFAULT 0"),
            ("kb_documents", "ai_index", "BOOLEAN DEFAULT TRUE"),
            ("kb_documents", "allow_external_model", "BOOLEAN DEFAULT FALSE"),
            ("kb_documents", "source_attachment_id", "VARCHAR(64) DEFAULT ''"),
            ("kb_documents", "source_metadata", "JSON DEFAULT '{}'"),
            ("kb_knowledge_bases", "visibility", "VARCHAR(16) DEFAULT 'team'"),
            ("kb_knowledge_bases", "allow_external_model", "BOOLEAN DEFAULT FALSE"),
            ("core_attachments", "text_content", "TEXT DEFAULT ''"),
            ("core_attachments", "parse_status", "VARCHAR(20) DEFAULT 'pending'"),
            ("core_attachments", "extraction_method", "VARCHAR(32) DEFAULT ''"),
            ("core_attachments", "parse_message", "VARCHAR(500) DEFAULT ''"),
            ("core_attachments", "visibility", "VARCHAR(16) DEFAULT 'resource'"),
            ("core_attachments", "ai_index", "BOOLEAN DEFAULT FALSE"),
            ("core_attachments", "allow_external_model", "BOOLEAN DEFAULT FALSE"),
            ("agent_memories", "content_hash", "VARCHAR(64) DEFAULT ''"),
            ("agent_memories", "kind", "VARCHAR(20) DEFAULT 'fact'"),
            ("agent_memories", "scope", "VARCHAR(32) DEFAULT 'global'"),
            ("agent_memories", "importance", "FLOAT DEFAULT 0.5"),
            ("agent_memories", "confidence", "FLOAT DEFAULT 0.8"),
            ("agent_memories", "pinned", "BOOLEAN DEFAULT FALSE"),
            ("agent_memories", "source_session_id", "VARCHAR(36)"),
            ("agent_memories", "last_accessed_at", "DATETIME"),
            ("agent_memories", "access_count", "INTEGER DEFAULT 0"),
            ("agent_memories", "expires_at", "DATETIME"),
            ("inv_materials", "is_active", "BOOLEAN DEFAULT TRUE"),
            ("inv_partners", "is_active", "BOOLEAN DEFAULT TRUE"),
            ("chat_members", "hidden_at", "DATETIME"),
            ("chat_members", "pinned_at", "DATETIME"),
            ("ai_models", "supports_vision", "BOOLEAN DEFAULT FALSE"),
            ("agent_conversations", "grants", "JSON DEFAULT '[]'"),
            ("agent_approvals", "conversation_id", "VARCHAR(36)"),
            ("crm_followups", "contact_id", "VARCHAR(36)"),
            ("crm_followups", "contact_name_snapshot", "VARCHAR(100) DEFAULT ''"),
            ("sales_contracts", "contact_id", "VARCHAR(36)"),
            ("sales_contracts", "contact_name_snapshot", "VARCHAR(100) DEFAULT ''"),
            ("inv_contracts", "contact_id", "VARCHAR(36)"),
            ("inv_contracts", "contact_name_snapshot", "VARCHAR(100) DEFAULT ''"),
        ):
            columns = await conn.run_sync(lambda sync_conn: inspect(sync_conn).get_columns(table))
            if column not in {item["name"] for item in columns}:
                await conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}"))
        await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_fin_vouchers_account_set_id ON fin_vouchers (account_set_id)"))
