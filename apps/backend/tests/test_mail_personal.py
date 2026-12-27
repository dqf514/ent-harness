"""个人邮件本地同步、整理、出境、草稿发送与隔离测试（不访问真实邮箱）。"""
from sqlalchemy import select

from app.core.errors import AppError
from app.modules.iam.models import User
from app.modules.iam.service import build_actor
from app.modules.mail import service
from app.modules.mail.models import MailFolder, MailMessage


async def _login(client, username="demo", password="demo1234"):
    response = await client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert response.status_code == 200
    return response.json()["access_token"]


def _h(token):
    return {"Authorization": f"Bearer {token}"}


async def _actor(db, username="demo"):
    user = (await db.execute(select(User).where(User.username == username))).scalar_one()
    return await build_actor(db, user.id)


async def test_mail_sync_rules_folders_and_privacy(client, session_factory, monkeypatch):
    token = await _login(client)
    headers = _h(token)
    account = await client.post("/api/v1/mail/accounts", json={
        "name": "个人工作邮箱", "email": "demo@example.com", "protocol": "imap",
        "host": "imap.example.com", "smtp_host": "smtp.example.com", "password": "local-test-secret",
    }, headers=headers)
    assert account.status_code == 200, account.text
    account_id = account.json()["id"]
    assert account.json()["has_secret"] is True
    assert "password" not in account.json() and "secret_enc" not in account.json()
    folders = await client.get(f"/api/v1/mail/accounts/{account_id}/folders", headers=headers)
    assert len(folders.json()["items"]) == 6
    parent = await client.post(f"/api/v1/mail/accounts/{account_id}/folders", json={"name": "项目", "parent_id": None}, headers=headers)
    child = await client.post(f"/api/v1/mail/accounts/{account_id}/folders", json={"name": "发票", "parent_id": parent.json()["id"]}, headers=headers)
    folder_id = child.json()["id"]
    assert (await client.delete(f"/api/v1/mail/folders/{parent.json()['id']}", headers=headers)).status_code == 409
    cycle = await client.patch(f"/api/v1/mail/folders/{parent.json()['id']}", json={"parent_id": folder_id}, headers=headers)
    assert cycle.status_code == 422

    rule = await client.post("/api/v1/mail/rules", json={
        "account_id": account_id, "name": "发票自动归档", "priority": 10,
        "conditions": {"subject_contains": "发票", "unread_only": True},
        "actions": {"move_folder_id": folder_id, "star": True},
    }, headers=headers)
    assert rule.status_code == 200, rule.text
    fake_messages = [
        {"remote_id": "1", "subject": "十二月发票", "from_address": "billing@example.com", "from_name": "财务", "to": ["demo@example.com"], "text_body": "请查收发票", "snippet": "请查收发票", "html_body": "<p>发票</p><script>alert(1)</script><img src='https://tracker.example/x'>", "has_attachments": False, "received_at": "2026-12-26T10:00:00Z"},
        {"remote_id": "2", "subject": "周末安排", "from_address": "friend@example.com", "text_body": "聚餐", "snippet": "聚餐", "is_read": False, "received_at": "2026-12-26T09:00:00Z"},
    ]
    monkeypatch.setattr(service, "fetch_imap_messages", lambda _account: fake_messages)
    async with session_factory() as db:
        actor = await _actor(db)
        result = await service.sync_account(db, actor, account_id)
        assert result["synced"] == 2
        messages = (await db.execute(select(MailMessage).where(MailMessage.account_id == account_id).order_by(MailMessage.remote_id))).scalars().all()
        assert messages[0].folder_id == folder_id and messages[0].is_starred is True
        assert messages[1].folder_id != folder_id
        invoice_id = messages[0].id
        try:
            await service.get_message(db, actor, invoice_id, model_egress="external")
            raise AssertionError("未授权邮件不得出境")
        except AppError as exc:
            assert exc.code == "mail_egress_denied"
        assert (await service.list_messages(db, actor, model_egress="external"))["items"] == []
        await service.set_message_egress(db, actor, invoice_id, True)
        external = await service.get_message(db, actor, invoice_id, model_egress="external")
        assert "script" not in external["html_body"] and "tracker.example" not in external["html_body"]

    search = await client.get(f"/api/v1/mail/messages?account_id={account_id}&q=发票", headers=headers)
    assert search.status_code == 200 and search.json()["total"] == 1
    marked = await client.post(f"/api/v1/mail/messages/{invoice_id}/mark", json={"is_read": True}, headers=headers)
    assert marked.status_code == 200 and marked.json()["is_read"] is True
    admin = await _login(client, "admin", "admin123")
    other = await client.get(f"/api/v1/mail/accounts/{account_id}", headers=_h(admin))
    assert other.status_code == 404


async def test_mail_draft_attachment_send_and_delete_guards(client, session_factory, monkeypatch):
    token = await _login(client)
    headers = _h(token)
    account = await client.post("/api/v1/mail/accounts", json={"name": "发信账号", "email": "sender@example.com", "protocol": "imap", "host": "imap.example.com", "smtp_host": "smtp.example.com", "password": "secret"}, headers=headers)
    account_id = account.json()["id"]
    draft = await client.post("/api/v1/mail/drafts", json={"account_id": account_id, "to": ["customer@example.com"], "subject": "报价确认", "text_body": "请查收附件", "html_body": "<p>请查收附件</p><script>bad()</script>"}, headers=headers)
    assert draft.status_code == 200, draft.text
    message_id = draft.json()["id"]
    uploaded = await client.post(f"/api/v1/mail/messages/{message_id}/attachments", files=[("files", ("quote.txt", b"test quote", "text/plain"))], headers=headers)
    assert uploaded.status_code == 200 and uploaded.json()["attachments"][0]["name"] == "quote.txt"
    sent_payloads = []
    monkeypatch.setattr(service, "send_smtp_message", lambda account, payload: sent_payloads.append(payload))
    sent = await client.post(f"/api/v1/mail/drafts/{message_id}/send", headers=headers)
    assert sent.status_code == 200, sent.text
    assert sent.json()["is_draft"] is False and sent.json()["sent_at"]
    assert sent_payloads[0]["to"] == ["customer@example.com"]
    assert sent_payloads[0]["attachments"][0]["content"] == b"test quote"
    assert "script" not in sent_payloads[0]["html_body"]

    deleted = await client.delete(f"/api/v1/mail/messages/{message_id}", headers=headers)
    assert deleted.status_code == 200 and deleted.json()["trashed"] is True
    permanent = await client.delete(f"/api/v1/mail/messages/{message_id}", headers=headers)
    assert permanent.status_code == 200 and permanent.json()["deleted"] is True
    missing = await client.get(f"/api/v1/mail/messages/{message_id}", headers=headers)
    assert missing.status_code == 404


async def test_mail_send_failure_keeps_draft(client, monkeypatch):
    token = await _login(client)
    headers = _h(token)
    account = await client.post("/api/v1/mail/accounts", json={"name": "失败测试", "email": "fail@example.com", "protocol": "imap", "host": "imap.example.com", "smtp_host": "smtp.example.com"}, headers=headers)
    draft = await client.post("/api/v1/mail/drafts", json={"account_id": account.json()["id"], "to": ["person@example.com"], "subject": "保留草稿", "text_body": "内容"}, headers=headers)
    message_id = draft.json()["id"]
    def fail(_account, _payload):
        raise OSError("SMTP unavailable")
    monkeypatch.setattr(service, "send_smtp_message", fail)
    response = await client.post(f"/api/v1/mail/drafts/{message_id}/send", headers=headers)
    assert response.status_code == 502 and response.json()["code"] == "mail_send_failed"
    current = await client.get(f"/api/v1/mail/messages/{message_id}", headers=headers)
    assert current.status_code == 200 and current.json()["is_draft"] is True
