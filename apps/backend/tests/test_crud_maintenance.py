"""全站维护入口对应的服务端权限、引用保护和成果文件回归。"""
from sqlalchemy import select

from app.core.config import settings
from app.modules.agent.artifacts import capture_artifacts
from app.modules.agent.models import AgentConversation, AgentMessage
from app.modules.crm.models import Customer
from app.modules.iam.models import User
from app.modules.iam.service import build_actor
from app.modules.sales.models import SalesContract


async def _login(client, username="admin", password="admin123"):
    result = await client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert result.status_code == 200
    return result.json()["access_token"]


def _h(token):
    return {"Authorization": f"Bearer {token}"}


async def test_inventory_edit_archive_reference_protection_and_delete(client):
    token = await _login(client)
    headers = _h(token)
    partner = await client.post("/api/v1/inventory/partners", json={"name": "测试供应商", "partner_type": "supplier"}, headers=headers)
    assert partner.status_code == 200
    partner_id = partner.json()["id"]
    updated = await client.patch(f"/api/v1/inventory/partners/{partner_id}", json={"contact_name": "王经理", "is_active": False}, headers=headers)
    assert updated.status_code == 200 and updated.json()["is_active"] is False
    active = await client.get("/api/v1/inventory/partners", headers=headers)
    assert active.json()["items"] == []
    archived = await client.get("/api/v1/inventory/partners?include_inactive=true", headers=headers)
    assert len(archived.json()["items"]) == 1
    await client.patch(f"/api/v1/inventory/partners/{partner_id}", json={"is_active": True}, headers=headers)

    contract = await client.post("/api/v1/inventory/contracts", json={"contract_no": "INV-DRAFT-1", "title": "草稿采购合同", "partner_id": partner_id, "amount": 1000, "start_date": "2026-01-01", "end_date": "2026-12-31"}, headers=headers)
    assert contract.status_code == 200, contract.text
    contract_id = contract.json()["id"]
    blocked = await client.delete(f"/api/v1/inventory/partners/{partner_id}", headers=headers)
    assert blocked.status_code == 409 and blocked.json()["code"] == "partner_in_use"
    changed = await client.patch(f"/api/v1/inventory/contracts/{contract_id}", json={"title": "修订采购合同", "amount": 1200}, headers=headers)
    assert changed.status_code == 200 and changed.json()["amount"] == 1200
    assert (await client.delete(f"/api/v1/inventory/contracts/{contract_id}", headers=headers)).status_code == 200
    assert (await client.delete(f"/api/v1/inventory/partners/{partner_id}", headers=headers)).status_code == 200

    material = await client.post("/api/v1/inventory/materials", json={"code": "MAT-1", "name": "测试物料", "stock_qty": 0}, headers=headers)
    material_id = material.json()["id"]
    renamed = await client.patch(f"/api/v1/inventory/materials/{material_id}", json={"name": "修订物料", "is_active": False}, headers=headers)
    assert renamed.status_code == 200 and renamed.json()["is_active"] is False
    assert (await client.delete(f"/api/v1/inventory/materials/{material_id}", headers=headers)).status_code == 200


async def test_crm_activities_and_sales_draft_guards(client, session_factory):
    token = await _login(client)
    headers = _h(token)
    customer = await client.post("/api/v1/crm/customers", json={"name": "维护测试客户"}, headers=headers)
    customer_id = customer.json()["id"]
    followup = await client.post(f"/api/v1/crm/customers/{customer_id}/followups", json={"content": "首次沟通", "next_step": "发方案"}, headers=headers)
    followup_id = followup.json()["id"]
    changed = await client.patch(f"/api/v1/crm/followups/{followup_id}", json={"content": "已修订沟通", "next_step": "下周复核"}, headers=headers)
    assert changed.status_code == 200 and changed.json()["content"] == "已修订沟通"
    opportunity = await client.post(f"/api/v1/crm/customers/{customer_id}/opportunities", json={"title": "年度采购", "amount": 5000, "stage": "lead"}, headers=headers)
    opportunity_id = opportunity.json()["id"]
    staged = await client.patch(f"/api/v1/crm/opportunities/{opportunity_id}", json={"stage": "proposal", "amount": 6800}, headers=headers)
    assert staged.status_code == 200 and staged.json()["stage"] == "proposal"
    task = await client.post("/api/v1/crm/tasks", json={"title": "回访", "customer_id": customer_id}, headers=headers)
    task_id = task.json()["id"]
    assert (await client.patch(f"/api/v1/crm/tasks/{task_id}", json={"status": "done"}, headers=headers)).status_code == 200
    assert (await client.delete(f"/api/v1/crm/tasks/{task_id}", headers=headers)).status_code == 200

    contract = await client.post("/api/v1/sales/contracts", json={"contract_no": "SALE-DRAFT-1", "customer_id": customer_id, "opportunity_id": opportunity_id, "title": "销售草稿", "amount": 6000, "start_date": "2026-01-01", "end_date": "2026-06-30", "submit": False}, headers=headers)
    assert contract.status_code == 200, contract.text
    contract_id = contract.json()["contract"]["id"]
    blocked_customer = await client.delete(f"/api/v1/crm/customers/{customer_id}", headers=headers)
    assert blocked_customer.status_code == 409 and blocked_customer.json()["code"] == "customer_in_use"
    blocked_opportunity = await client.delete(f"/api/v1/crm/opportunities/{opportunity_id}", headers=headers)
    assert blocked_opportunity.status_code == 409 and blocked_opportunity.json()["code"] == "opportunity_in_use"
    edited = await client.patch(f"/api/v1/sales/contracts/{contract_id}", json={"title": "销售草稿修订", "amount": 6500}, headers=headers)
    assert edited.status_code == 200 and edited.json()["contract"]["amount"] == 6500

    async with session_factory() as db:
        row = await db.get(SalesContract, contract_id)
        row.status = "active"
        await db.commit()
    milestone = await client.post(f"/api/v1/sales/contracts/{contract_id}/milestones", json={"title": "交付一期", "due_date": "2026-03-01", "amount": 3000}, headers=headers)
    milestone_id = milestone.json()["id"]
    changed_milestone = await client.patch(f"/api/v1/sales/milestones/{milestone_id}", json={"amount": 3500, "title": "交付一期修订"}, headers=headers)
    assert changed_milestone.status_code == 200 and changed_milestone.json()["amount"] == 3500
    too_much = await client.patch(f"/api/v1/sales/milestones/{milestone_id}", json={"amount": 7000}, headers=headers)
    assert too_much.status_code == 422
    assert (await client.delete(f"/api/v1/sales/milestones/{milestone_id}", headers=headers)).status_code == 200


async def test_kb_update_reindex_privacy_and_delete(client):
    token = await _login(client)
    headers = _h(token)
    kb = await client.post("/api/v1/kb/kbs", json={"name": "制度维护库", "visibility": "team"}, headers=headers)
    kb_id = kb.json()["id"]
    updated = await client.patch(f"/api/v1/kb/kbs/{kb_id}", json={"name": "仅本人制度库", "visibility": "owner", "allow_external_model": False}, headers=headers)
    assert updated.status_code == 200 and updated.json()["visibility"] == "owner"
    document = await client.post(f"/api/v1/kb/kbs/{kb_id}/documents", json={"title": "差旅制度", "content": "旧住宿标准关键词", "ai_index": True}, headers=headers)
    doc_id = document.json()["id"]
    changed = await client.patch(f"/api/v1/kb/documents/{doc_id}", json={"title": "差旅制度新版", "content": "全新报销流程", "ai_index": False}, headers=headers)
    assert changed.status_code == 200 and changed.json()["ai_index"] is False
    search = await client.get("/api/v1/kb/search?q=旧住宿标准关键词", headers=headers)
    assert search.json()["items"] == []
    demo = await _login(client, "demo", "demo1234")
    private_result = await client.get(f"/api/v1/kb/kbs/{kb_id}", headers=_h(demo))
    assert private_result.status_code in (403, 404)
    assert (await client.delete(f"/api/v1/kb/documents/{doc_id}", headers=headers)).status_code == 200
    assert (await client.delete(f"/api/v1/kb/kbs/{kb_id}", headers=headers)).status_code == 200


async def test_agent_artifact_capture_access_and_conversation_cleanup(client, session_factory, monkeypatch, tmp_path):
    token = await _login(client)
    headers = _h(token)
    monkeypatch.setattr(settings, "dsh_workspace_root", str(tmp_path / "workspace"))
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path / "uploads"))
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    report = workspace / "report.html"
    report.write_text("<h1>安全成果</h1>", encoding="utf-8")
    outside = tmp_path / "outside.html"
    outside.write_text("不得收集", encoding="utf-8")
    created = await client.post("/api/v1/agent/conversations", json={}, headers=headers)
    conversation_id = created.json()["conversation"]["id"]
    async with session_factory() as db:
        conversation = await db.get(AgentConversation, conversation_id)
        message = AgentMessage(conversation_id=conversation_id, role="assistant", content="报告已生成", activities=[{"type": "file", "rawInput": {"path": str(report)}}, {"type": "file", "rawInput": {"path": str(outside)}}])
        db.add(message)
        await db.flush()
        user = (await db.execute(select(User).where(User.username == "admin"))).scalar_one()
        actor = await build_actor(db, user.id)
        await capture_artifacts(db, actor, conversation, message)
        message_id = message.id
        await db.commit()
    artifacts = await client.get(f"/api/v1/agent/artifacts?conversation_id={conversation_id}", headers=headers)
    assert len(artifacts.json()["items"]) == 1
    item = artifacts.json()["items"][0]
    assert item["message_id"] == message_id and item["name"] == "report.html"
    assert "outside" not in item["source_name"]
    file_result = await client.get(item["url"])
    assert file_result.status_code == 200 and "安全成果" in file_result.text
    renamed = await client.patch(f"/api/v1/agent/conversations/{conversation_id}", json={"title": "成果研究"}, headers=headers)
    assert renamed.status_code == 200 and renamed.json()["title"] == "成果研究"
    assert (await client.delete(f"/api/v1/agent/conversations/{conversation_id}", headers=headers)).status_code == 200
    assert not list((tmp_path / "uploads" / "agent_artifacts").rglob("report.html"))
    remaining = await client.get("/api/v1/agent/artifacts", headers=headers)
    assert remaining.json()["items"] == []


async def test_chat_hide_is_per_user_and_new_message_restores(client):
    admin = await _login(client)
    demo = await _login(client, "demo", "demo1234")
    users = await client.get("/api/v1/chat/users", headers=_h(admin))
    demo_id = next(item["id"] for item in users.json()["items"] if item["username"] == "demo")
    direct = await client.post("/api/v1/chat/conversations/direct", json={"user_id": demo_id}, headers=_h(admin))
    conversation_id = direct.json()["id"]
    assert (await client.delete(f"/api/v1/chat/conversations/{conversation_id}", headers=_h(admin))).status_code == 200
    hidden = await client.get("/api/v1/chat/conversations", headers=_h(admin))
    assert all(item["id"] != conversation_id for item in hidden.json()["items"])
    other_view = await client.get("/api/v1/chat/conversations", headers=_h(demo))
    assert any(item["id"] == conversation_id for item in other_view.json()["items"])
    sent = await client.post(f"/api/v1/chat/conversations/{conversation_id}/messages", json={"content": "新消息"}, headers=_h(demo))
    assert sent.status_code == 200
    restored = await client.get("/api/v1/chat/conversations", headers=_h(admin))
    assert any(item["id"] == conversation_id for item in restored.json()["items"])


async def test_finance_used_account_lock_and_current_set_guard(client):
    token = await _login(client)
    headers = _h(token)
    accounts = await client.get("/api/v1/finance/accounts", headers=headers)
    debit = next(item for item in accounts.json()["items"] if item["code"] == "1001")
    credit = next(item for item in accounts.json()["items"] if item["code"] == "2202")
    voucher = await client.post("/api/v1/finance/vouchers", json={"voucher_date": "2026-01-15", "summary": "测试分录", "lines": [{"account_id": debit["id"], "debit": 10, "credit": 0}, {"account_id": credit["id"], "debit": 0, "credit": 10}]}, headers=headers)
    assert voucher.status_code == 200, voucher.text
    locked = await client.patch(f"/api/v1/finance/accounts/{debit['id']}", json={"code": "100199"}, headers=headers)
    assert locked.status_code == 409 and locked.json()["code"] == "account_has_vouchers"
    renamed = await client.patch(f"/api/v1/finance/accounts/{debit['id']}", json={"name": "库存现金（修订）"}, headers=headers)
    assert renamed.status_code == 200 and renamed.json()["name"] == "库存现金（修订）"
    created_set = await client.post("/api/v1/finance/account-sets", json={"name": "测试账套", "code": "TEST-SET", "currency": "CNY"}, headers=headers)
    assert created_set.status_code == 200
    sets = await client.get("/api/v1/finance/account-sets", headers=headers)
    current = next(item for item in sets.json()["items"] if item["is_current"])
    blocked = await client.patch(f"/api/v1/finance/account-sets/{current['id']}", json={"is_active": False}, headers=headers)
    assert blocked.status_code == 409 and blocked.json()["code"] == "current_account_set"
    assert (await client.delete(f"/api/v1/finance/vouchers/{voucher.json()['id']}", headers=headers)).status_code == 200
