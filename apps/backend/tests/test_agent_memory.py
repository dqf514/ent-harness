"""个人分层记忆的去重、预算、隐私与生命周期测试。"""
from app.modules.agent.memory import after_turn, build_memory_context, delete_fact, list_facts, save_fact, update_fact
from app.modules.agent.models import AgentSessionLink, AgentWorkingMemory
from app.modules.iam.service import build_actor
from app.modules.iam.models import User
from sqlalchemy import select


async def test_layered_memory_dedup_privacy_budget_and_forget(client, session_factory):
    login = await client.post("/api/v1/auth/login", json={"username": "admin", "password": "admin123"})
    assert login.status_code == 200
    async with session_factory() as db:
        user = (await db.execute(select(User).where(User.username == "admin"))).scalar_one()
        actor = await build_actor(db, user.id)
        link = AgentSessionLink(user_id=actor.user_id, dsh_session_id="dsh-memory-test", title="记忆测试")
        db.add(link)
        await db.flush()

        first = await save_fact(db, actor, "我偏好使用中文管理简报", kind="preference", pinned=True, importance=0.9, source_session_id=link.id)
        duplicate = await save_fact(db, actor, "我偏好使用中文管理简报", kind="preference", pinned=True, importance=0.9, source_session_id=link.id)
        assert duplicate["exists"] is True
        assert first["id"] == duplicate["id"]
        await after_turn(db, actor, link.id, "请记住：我的岗位是财务主管", "已记住你的岗位信息")
        context = await build_memory_context(db, actor, link.id, "请按我的岗位和语言偏好生成简报")
        assert "我偏好使用中文管理简报" in context
        assert "我的岗位是财务主管" in context
        assert "会话增量摘要" in context

        await after_turn(db, actor, link.id, "请记住：我的 API Key 是 sk-secret123456789", "不应保存")
        working = await db.get(AgentWorkingMemory, link.id)
        assert working is not None
        assert "secret123456789" not in working.summary
        facts = (await list_facts(db, actor))["items"]
        assert not any("secret123456789" in row["content"] for row in facts)

        for index in range(12):
            await after_turn(db, actor, link.id, f"第 {index} 轮问题" + "很长的问题" * 100, f"第 {index} 轮回答" + "很长的回答" * 100)
        working = await db.get(AgentWorkingMemory, link.id)
        assert working is not None
        assert len(working.summary) <= 1602
        assert working.turn_count == 14

        other = await save_fact(db, actor, "仅供当前管理员使用的项目代号", kind="project", pinned=False)
        other_actor = await build_actor(db, (await db.execute(select(User).where(User.username == "demo"))).scalar_one().id)
        other_context = await build_memory_context(db, other_actor, link.id, "项目代号")
        assert "仅供当前管理员" not in other_context
        assert "会话增量摘要" not in other_context

        pinned = await update_fact(db, actor, other["id"], pinned=True, importance=1)
        assert pinned["pinned"] is True
        await delete_fact(db, actor, other["id"])
        assert all(row["id"] != other["id"] for row in (await list_facts(db, actor))["items"])
