"""会话级写授权、本人确认与对象隔离。"""
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core import db as db_module
from app.core.db import Base
from app.core.errors import AppError, Forbidden
from app.modules.agent.models import AgentApproval, AgentConversation
from app.modules.agent.service import decide_approval, execute_workspace_mutation, retry_approval
from app.modules.iam.models import User, UserEmergencyContact
from app.modules.iam.service import build_actor, seed_defaults
from app.modules.kb.schemas import KBCreate
from app.modules.kb.service import create_kb


async def _login(client, username="demo", password="demo1234"):
    response = await client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert response.status_code == 200
    return response.json()["access_token"]


def _h(token):
    return {"Authorization": f"Bearer {token}"}


async def _actor(db, username="demo"):
    user = (await db.execute(select(User).where(User.username == username))).scalar_one()
    return await build_actor(db, user.id)


async def test_conversation_grant_single_approval_and_private_contact(client, session_factory):
    token = await _login(client)
    created = await client.post("/api/v1/agent/conversations", json={}, headers=_h(token))
    conversation_id = created.json()["conversation"]["id"]
    invalid = await client.put(f"/api/v1/agent/conversations/{conversation_id}/grants", json={"grants": ["profile:delete"]}, headers=_h(token))
    assert invalid.status_code == 422
    granted = await client.put(f"/api/v1/agent/conversations/{conversation_id}/grants", json={"grants": ["profile:create", "profile:update"]}, headers=_h(token))
    assert granted.status_code == 200 and set(granted.json()["grants"]) == {"profile:create", "profile:update"}

    async with session_factory() as db:
        actor = await _actor(db)
        result = await execute_workspace_mutation(db, actor, "profile.contact.create", {"name": "Jenny Xu", "phone": "13901663774", "relationship": "朋友"}, conversation_id)
        assert result["status"] == "executed" and result["scope"] == "conversation_grant"
        contact_id = result["result"]["id"]
        updated = await execute_workspace_mutation(db, actor, "profile.contact.update", {"contact_id": contact_id, "relationship": "紧急朋友"}, conversation_id)
        assert updated["status"] == "executed"
        deletion = await execute_workspace_mutation(db, actor, "profile.contact.delete", {"contact_id": contact_id}, conversation_id)
        assert deletion["status"] == "pending_approval"
        decided = await decide_approval(db, actor, deletion["approval_id"], True)
        assert decided["status"] == "approved", decided


async def test_without_grant_requires_owner_confirmation_and_other_session_cannot_borrow(client, session_factory):
    token = await _login(client)
    created = await client.post("/api/v1/agent/conversations", json={}, headers=_h(token))
    conversation_id = created.json()["conversation"]["id"]
    async with session_factory() as db:
        actor = await _actor(db)
        result = await execute_workspace_mutation(db, actor, "profile.contact.create", {"name": "仅测试联系人", "phone": "13800000000"}, conversation_id)
        assert result["status"] == "pending_approval"
        contacts = (await db.execute(select(UserEmergencyContact).where(UserEmergencyContact.user_id == actor.user_id))).scalars().all()
        assert contacts == []
        decided = await decide_approval(db, actor, result["approval_id"], True)
        assert decided["status"] == "approved"
        assert decided["result"]["name"] == "仅测试联系人"

        admin = await _actor(db, "admin")
        borrowed = await execute_workspace_mutation(db, admin, "profile.contact.create", {"name": "不能借用", "phone": "13800000001"}, conversation_id)
        assert borrowed["status"] == "pending_approval"
        try:
            await decide_approval(db, admin, borrowed["approval_id"], True)
            raise AssertionError("其他用户的会话不得用于本人确认")
        except AppError as exc:
            assert exc.code == "approval_context_invalid"


async def test_mutation_permission_is_never_escalated(client, session_factory):
    token = await _login(client)
    created = await client.post("/api/v1/agent/conversations", json={}, headers=_h(token))
    conversation_id = created.json()["conversation"]["id"]
    async with session_factory() as db:
        actor = await _actor(db)
        try:
            await execute_workspace_mutation(db, actor, "inventory.material.create", {"code": "NO-PERM", "name": "无权物料"}, conversation_id)
            raise AssertionError("会话授权不得扩大原角色权限")
        except Forbidden as exc:
            assert exc.detail["permission"] == "inventory.materials"


async def test_file_backed_sqlite_approval_execution_and_retry(tmp_path, monkeypatch):
    """审批连接与业务连接分离时，不得因未提交写事务造成 database is locked。"""
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path}/approval-execution.db")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    monkeypatch.setattr(db_module, "SessionLocal", factory)
    try:
        async with factory() as db:
            await seed_defaults(db)
            await db.commit()
            actor = await _actor(db, "admin")
            kb = await create_kb(db, actor, KBCreate(name="文件锁测试库"))
            conversation = AgentConversation(user_id=actor.user_id, title="文件锁回归")
            db.add(conversation)
            await db.commit()
            created = await execute_workspace_mutation(db, actor, "kb.document.create", {"kb_id": kb["id"], "title": "员工手册", "content": "第一章 总则"}, conversation.id)
            assert created["status"] == "pending_approval"
            decided = await decide_approval(db, actor, created["approval_id"], True)
            assert decided["status"] == "approved", decided["error"]

            approval = await db.get(AgentApproval, created["approval_id"])
            approval.status = "failed"
            approval.error = "模拟基础设施故障"
            await db.commit()
            retried = await retry_approval(db, actor, approval.id)
            assert retried["status"] == "approved", retried["error"]
    finally:
        await engine.dispose()
