"""知识库照片 AI 查找/看图与长 PDF 全文翻页读取测试。"""
import asyncio
import logging
logging.getLogger("httpx").setLevel(logging.ERROR)
from io import BytesIO

import pytest
from PIL import Image
from sqlalchemy import select

from app.core.actor import Actor
from app.core.attachments import Attachment
from app.core.config import settings
from app.core.errors import AppError
from app.modules.agent.runtime import bridge
from app.modules.agent.tools import _chat_attachment_read
from app.modules.iam.models import User
from app.modules.kb import service as kb_service
from app.modules.kb.tools import _kb_search


async def _login(client, username="admin", password="admin123"):
    result = await client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert result.status_code == 200, result.text
    return result.json()["access_token"]


def _h(token):
    return {"Authorization": f"Bearer {token}"}


def _png_bytes(color: str) -> bytes:
    buffer = BytesIO()
    Image.new("RGB", (64, 48), color).save(buffer, format="PNG")
    return buffer.getvalue()


def _mock_dsh(monkeypatch, captured):
    monkeypatch.setattr(settings, "dsh_agent_enabled", True)
    monkeypatch.setattr(bridge, "_model_supports_vision", True)
    monkeypatch.setattr(bridge, "_model_egress", "local")

    async def new_session(_user, _conversation_id="", _model_id=""):
        return f"dsh-{len(captured) + 1}"

    async def resume_session(_user, _session_id, _conversation_id="", _model_id=""):
        return None

    async def run_turn(_user, _session_id, blocks, _model_id=""):
        captured.append(blocks)
        yield {"kind": "event", "event": {"session_update": "agent_message_chunk", "content": {"type": "text", "text": "已分析照片与文档"}}}
        yield {"kind": "done", "final_response": "已分析照片与文档"}

    monkeypatch.setattr(bridge, "new_session", new_session)
    monkeypatch.setattr(bridge, "resume_session", resume_session)
    monkeypatch.setattr(bridge, "run_turn", run_turn)


async def _wait_done(client, conversation_id, token):
    for _ in range(200):
        detail = await client.get(f"/api/v1/agent/conversations/{conversation_id}", headers=_h(token))
        assert detail.status_code == 200, detail.text
        if detail.json()["messages"][-1]["status"] in ("done", "failed"):
            return detail.json()
        await asyncio.sleep(0.05)
    raise AssertionError("会话超时未完成")


async def _upload_kb_photo(client, kb_id, token, filename, color="red"):
    response = await client.post(
        f"/api/v1/kb/kbs/{kb_id}/upload",
        files={"file": (filename, _png_bytes(color), "image/png")},
        headers=_h(token),
    )
    assert response.status_code == 200, response.text
    return response.json()


async def test_kb_search_finds_photos_without_ocr_and_respects_acl(client, session_factory, monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path))
    admin = await _login(client)
    demo = await _login(client, "demo", "demo1234")
    kb = (await client.post("/api/v1/kb/kbs", json={"name": "现场照片库", "visibility": "team"}, headers=_h(admin))).json()
    doc = await _upload_kb_photo(client, kb["id"], admin, "一号车间全景照片.png")
    assert doc["content_type"] == "image/png"

    actor = Actor(user_id=doc["owner_id"], username="admin", display_name="admin", permissions={"kb.knowledge": "edit"})
    async with session_factory() as db:
        result = await kb_service.search(db, actor, "一号车间")
        assert any(item["is_image"] and item["document_id"] == doc["id"] for item in result["items"])
    images_only = await _kb_search(actor, {"query": "一号车间", "kind": "image"})
    assert images_only["count"] == 1 and images_only["items"][0]["filename"] == "一号车间全景照片.png"

    private_kb = (await client.post("/api/v1/kb/kbs", json={"name": "私人相册", "visibility": "owner"}, headers=_h(admin))).json()
    await _upload_kb_photo(client, private_kb["id"], admin, "私人秘密合影.png")
    demo_actor = Actor(user_id="demo-id", username="demo", display_name="demo", permissions={"kb.knowledge": "edit"})
    async with session_factory() as db:
        user = (await db.execute(select(User).where(User.username == "demo"))).scalar_one()
        demo_actor = Actor(user_id=user.id, username="demo", display_name="demo", permissions={"kb.knowledge": "edit"})
        private_found = await kb_service.find_image_documents(db, demo_actor, query="私人秘密合影")
        assert all(item["kb_id"] != private_kb["id"] for item in private_found)
    assert demo


async def test_conversation_finds_and_sees_kb_photos_and_followup(client, session_factory, monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path))
    captured = []
    _mock_dsh(monkeypatch, captured)
    admin = await _login(client)
    kb = (await client.post("/api/v1/kb/kbs", json={"name": "巡检照片库", "visibility": "team"}, headers=_h(admin))).json()
    doc_a = await _upload_kb_photo(client, kb["id"], admin, "1号泵房照片.png", "red")
    doc_b = await _upload_kb_photo(client, kb["id"], admin, "2号仓库照片.png", "blue")

    conv_id = (await client.post("/api/v1/agent/conversations", json={}, headers=_h(admin))).json()["conversation"]["id"]
    started = await client.post(f"/api/v1/agent/conversations/{conv_id}/turns", json={"message": "知识库有些照片，帮我找找分析一下"}, headers=_h(admin))
    assert started.status_code == 200, started.text
    detail = await _wait_done(client, conv_id, admin)
    assert detail["messages"][-1]["status"] == "done", detail["messages"][-1]
    blocks = captured[0]
    image_blocks = [b for b in blocks if getattr(b, "type", "") == "image"]
    assert len(image_blocks) == 2, [getattr(b, "type", "") for b in blocks]
    prompt_text = blocks[0].text
    assert "1号泵房照片.png" in prompt_text and "2号仓库照片.png" in prompt_text and "不要说" in prompt_text
    user_msg = next(m for m in detail["messages"] if m["role"] == "user")
    kb_refs = [item for item in user_msg["attachments"] if item.get("source") == "kb"]
    assert {item["id"] for item in kb_refs} == {doc_a["id"], doc_b["id"]}
    assert all("/kb/documents/" in item["url"] for item in kb_refs)
    assert any("已关联 2 张知识库照片" in a.get("title", "") for a in detail["messages"][-1]["activities"])

    # 追问“第一张是什么”自动复用上一轮看过的照片原图
    await client.post(f"/api/v1/agent/conversations/{conv_id}/turns", json={"message": "第一张图里主要是什么？"}, headers=_h(admin))
    detail2 = await _wait_done(client, conv_id, admin)
    assert detail2["messages"][-1]["status"] == "done"
    followup_images = [b for b in captured[1] if getattr(b, "type", "") == "image"]
    assert len(followup_images) >= 1


async def test_kb_photo_ai_index_and_egress_and_explicit_selection(client, session_factory, monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path))
    captured = []
    _mock_dsh(monkeypatch, captured)
    admin = await _login(client)
    kb = (await client.post("/api/v1/kb/kbs", json={"name": "受控照片库", "visibility": "team"}, headers=_h(admin))).json()
    no_index = await _upload_kb_photo(client, kb["id"], admin, "不参与检索的照片.png", "green")
    patched = await client.patch(f"/api/v1/kb/documents/{no_index['id']}", json={"ai_index": False}, headers=_h(admin))
    assert patched.status_code == 200 and patched.json()["ai_index"] is False

    conv_id = (await client.post("/api/v1/agent/conversations", json={}, headers=_h(admin))).json()["conversation"]["id"]
    await client.post(f"/api/v1/agent/conversations/{conv_id}/turns", json={"message": "知识库照片帮我看看"}, headers=_h(admin))
    await _wait_done(client, conv_id, admin)
    assert not [b for b in captured[0] if getattr(b, "type", "") == "image"]

    # 外部模型未开启出境授权时自动检索不带照片；显式指定则明确拒绝
    monkeypatch.setattr(bridge, "_model_egress", "external")
    explicit = await client.post(f"/api/v1/agent/conversations/{conv_id}/turns", json={"kb_document_ids": [no_index["id"]], "message": "分析这张"}, headers=_h(admin))
    assert explicit.status_code == 200
    failed = await _wait_done(client, conv_id, admin)
    assert failed["messages"][-1]["status"] == "failed"
    assert "未允许发送给外部模型" in failed["messages"][-1]["error"]

    # 内部模型下即使 ai_index=False，用户显式点选照片仍可看图（按 get_document 语义）
    monkeypatch.setattr(bridge, "_model_egress", "local")
    explicit_local = await client.post(f"/api/v1/agent/conversations/{conv_id}/turns", json={"kb_document_ids": [no_index["id"]]}, headers=_h(admin))
    assert explicit_local.status_code == 200
    detail = await _wait_done(client, conv_id, admin)
    assert detail["messages"][-1]["status"] == "done"
    assert [b for b in captured[-1] if getattr(b, "type", "") == "image"]


async def test_long_pdf_excerpt_covers_later_pages_and_page_tool(client, session_factory, monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path))
    captured = []
    _mock_dsh(monkeypatch, captured)
    admin = await _login(client)
    conv_id = (await client.post("/api/v1/agent/conversations", json={}, headers=_h(admin))).json()["conversation"]["id"]
    async with session_factory() as db:
        user = (await db.execute(select(User).where(User.username == "admin"))).scalar_one()
        page_texts = [f"[第 {p} 页]\n第{p}页测试段落：" + ("普通背景内容。" * 260) + (f"特殊条款ALPHA-{p}。" if p == 37 else "") for p in range(1, 41)]
        long_text = "\n\n".join(page_texts)
        assert len(long_text) > 60_000
        row = Attachment(
            resource_type="agent_conversation", resource_id=conv_id, original_name="40页合同.pdf",
            stored_path=str(tmp_path / "fake.pdf"), content_type="application/pdf", size=1000,
            text_content=long_text, parse_status="ready", visibility="owner", uploaded_by=user.id, allow_external_model=False,
        )
        db.add(row)
        await db.commit()
        att_id = row.id

    started = await client.post(f"/api/v1/agent/conversations/{conv_id}/turns", json={"message": "请总结这份全文合同，关注第37页的特殊条款", "attachment_ids": [att_id]}, headers=_h(admin))
    assert started.status_code == 200
    detail = await _wait_done(client, conv_id, admin)
    assert detail["messages"][-1]["status"] == "done"
    prompt_text = captured[0][0].text
    assert "全文共" in prompt_text and "chat_attachment_read" in prompt_text
    assert "特殊条款ALPHA-37" in prompt_text  # 超过旧 12,000 字截断位置的第 37 页内容现在可见
    assert "普通背景内容。" in prompt_text[prompt_text.rfind("特殊条款"):] or "[第 40 页]" in prompt_text  # 后续页面也有覆盖

    async with session_factory() as db:
        user = (await db.execute(select(User).where(User.username == "admin"))).scalar_one()
        actor = Actor(user_id=user.id, username="admin", display_name="admin", permissions={"agent.chat": "edit"})
    page_result = await _chat_attachment_read(actor, {"attachment_id": att_id, "start_page": 36, "end_page": 39, "_conversation_id": conv_id, "_model_egress": "local"})
    assert page_result["total_pages"] == 40 and "特殊条款ALPHA-37" in page_result["text"]
    assert "第20页测试段落" not in page_result["text"] and "第2页测试段落" not in page_result["text"]

    with pytest.raises(AppError):
        await _chat_attachment_read(actor, {"attachment_id": att_id, "start_page": 1, "end_page": 2, "_conversation_id": "other-conv"})
    with pytest.raises(AppError):
        await _chat_attachment_read(Actor(user_id="someone-else", username="other", display_name="other"), {"attachment_id": att_id, "_conversation_id": conv_id})
    with pytest.raises(AppError):
        await _chat_attachment_read(actor, {"attachment_id": att_id, "start_page": 1, "end_page": 2, "_conversation_id": conv_id, "_model_egress": "external"})
