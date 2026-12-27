"""聊天文档自动进入私密知识库及来源元数据测试。"""
from sqlalchemy import select

from app.modules.kb.models import Document, KnowledgeBase


async def _login(client, username="admin", password="admin123"):
    response = await client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert response.status_code == 200
    return response.json()["access_token"]


def _h(token):
    return {"Authorization": f"Bearer {token}"}


async def test_agent_attachment_enters_private_message_library_with_source(client, session_factory):
    token = await _login(client)
    created = await client.post("/api/v1/agent/conversations", json={}, headers=_h(token))
    conversation_id = created.json()["conversation"]["id"]
    uploaded = await client.post(
        f"/api/v1/agent/conversations/{conversation_id}/attachments",
        files=[("files", ("handbook.txt", "员工手册内容".encode(), "text/plain"))], headers=_h(token),
    )
    assert uploaded.status_code == 200, uploaded.text
    item = uploaded.json()["items"][0]
    assert item["knowledge_document_id"]
    async with session_factory() as db:
        kb = (await db.execute(select(KnowledgeBase).where(KnowledgeBase.name == "来自消息"))).scalar_one()
        assert kb.is_private is True and kb.visibility == "owner" and kb.allow_external_model is False
        document = await db.get(Document, item["knowledge_document_id"])
        assert document.kb_id == kb.id
        assert document.source_metadata["conversation_id"] == conversation_id
        assert document.source_metadata["sender_name"]
        assert document.source_metadata["uploaded_at"]
        assert document.ai_index is True and document.allow_external_model is False
    demo = await _login(client, "demo", "demo1234")
    other = await client.get(f"/api/v1/kb/kbs/{kb.id}", headers=_h(demo))
    assert other.status_code in (403, 404)


async def test_internal_chat_file_enters_message_library(client, session_factory):
    token = await _login(client)
    users = await client.get("/api/v1/chat/users", headers=_h(token))
    demo_id = next(item["id"] for item in users.json()["items"] if item["username"] == "demo")
    direct = await client.post("/api/v1/chat/conversations/direct", json={"user_id": demo_id}, headers=_h(token))
    conversation_id = direct.json()["id"]
    uploaded = await client.post("/api/v1/chat/upload", files={"file": ("meeting.txt", "会议记录与行动项".encode(), "text/plain")}, headers=_h(token))
    attachment = uploaded.json()
    sent = await client.post(f"/api/v1/chat/conversations/{conversation_id}/messages", json={
        "content": "请查看会议记录", "content_type": "file", "attachments": [attachment],
    }, headers=_h(token))
    assert sent.status_code == 200, sent.text
    async with session_factory() as db:
        document = (await db.execute(select(Document).where(Document.source_attachment_id == f"chat-{sent.json()['id']}-{attachment['stored']}"))).scalar_one()
        assert document.source_metadata["source_kind"] == "chat_message"
        assert document.source_metadata["conversation_id"] == conversation_id
        assert document.source_metadata["sender_name"]
        assert "会议记录" in document.text_content
