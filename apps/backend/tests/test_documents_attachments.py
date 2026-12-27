"""原始文档解析、多附件与 AI 内容治理测试。"""
from io import BytesIO
from pathlib import Path

from sqlalchemy import select

from app.core.config import settings
from app.modules.iam.models import User
from app.modules.iam.service import build_actor
from app.modules.kb.service import search as knowledge_search


async def _login(client, username="admin", password="admin123"):
    result = await client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert result.status_code == 200, result.text
    return result.json()["access_token"]


def _h(token):
    return {"Authorization": f"Bearer {token}"}


async def test_office_pdf_image_upload_and_original_access(client, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path))
    token = await _login(client)
    kb = await client.post("/api/v1/kb/kbs", json={"name": "原始文档库"}, headers=_h(token))
    kb_id = kb.json()["id"]

    from docx import Document

    document = Document()
    document.add_heading("企业采购制度", level=1)
    document.add_paragraph("单笔采购超过五万元必须经过总经理审批。")
    buffer = BytesIO()
    document.save(buffer)
    uploaded = await client.post(
        f"/api/v1/kb/kbs/{kb_id}/upload",
        files={"file": ("采购制度.docx", buffer.getvalue(), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
        data={"ai_index": "true", "allow_external_model": "false"},
        headers=_h(token),
    )
    assert uploaded.status_code == 200, uploaded.text
    doc = uploaded.json()
    assert doc["status"] == "ready"
    assert doc["extraction_method"] == "docx"
    assert doc["ai_index"] is True
    original = await client.get(doc["url"])
    assert original.status_code == 200
    assert original.content.startswith(b"PK")
    hits = (await client.get("/api/v1/kb/search?q=五万元", headers=_h(token))).json()["items"]
    assert any(hit["document_title"] == "采购制度.docx" for hit in hits)

    from openpyxl import Workbook
    from pptx import Presentation

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "回款计划"
    sheet.append(["客户", "应收金额"])
    sheet.append(["远山科技", 88000])
    spreadsheet = BytesIO()
    workbook.save(spreadsheet)
    xlsx = await client.post(f"/api/v1/kb/kbs/{kb_id}/upload", files={"file": ("回款计划.xlsx", spreadsheet.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")}, headers=_h(token))
    assert xlsx.status_code == 200
    assert xlsx.json()["status"] == "ready"
    assert any(hit["document_title"] == "回款计划.xlsx" for hit in (await client.get("/api/v1/kb/search?q=88000", headers=_h(token))).json()["items"])

    presentation = Presentation()
    slide = presentation.slides.add_slide(presentation.slide_layouts[1])
    slide.shapes.title.text = "销售制度"
    slide.placeholders[1].text = "合同生效后方可安排交付"
    deck = BytesIO()
    presentation.save(deck)
    pptx = await client.post(f"/api/v1/kb/kbs/{kb_id}/upload", files={"file": ("销售制度.pptx", deck.getvalue(), "application/vnd.openxmlformats-officedocument.presentationml.presentation")}, headers=_h(token))
    assert pptx.status_code == 200
    assert pptx.json()["status"] == "ready"
    assert any(hit["document_title"] == "销售制度.pptx" for hit in (await client.get("/api/v1/kb/search?q=安排交付", headers=_h(token))).json()["items"])

    html = await client.post(f"/api/v1/kb/kbs/{kb_id}/upload", files={"file": ("制度网页.html", "<html><script>alert('x')</script><h1>报销标准</h1><p>住宿费按城市级别执行</p></html>".encode(), "text/html")}, headers=_h(token))
    assert html.status_code == 200
    html_hits = (await client.get("/api/v1/kb/search?q=住宿费", headers=_h(token))).json()["items"]
    assert any(hit["document_title"] == "制度网页.html" for hit in html_hits)
    assert "alert" not in (await client.get(f"/api/v1/kb/documents/{html.json()['id']}", headers=_h(token))).json()["text_content"]

    from pypdf import PdfWriter

    writer = PdfWriter()
    writer.add_blank_page(width=300, height=300)
    pdf = BytesIO()
    writer.write(pdf)
    scanned = await client.post(
        f"/api/v1/kb/kbs/{kb_id}/upload",
        files={"file": ("扫描件.pdf", pdf.getvalue(), "application/pdf")},
        headers=_h(token),
    )
    assert scanned.status_code == 200
    assert scanned.json()["status"] == "partial"
    assert "文本层" in scanned.json()["error"]

    from PIL import Image

    image = BytesIO()
    Image.new("RGB", (80, 40), "white").save(image, format="PNG")
    picture = await client.post(
        f"/api/v1/kb/kbs/{kb_id}/upload",
        files={"file": ("空白图片.png", image.getvalue(), "image/png")},
        headers=_h(token),
    )
    assert picture.status_code == 200
    assert picture.json()["status"] == "partial"
    assert (await client.get(picture.json()["url"])).status_code == 200


async def test_multiple_attachments_ai_index_and_privacy_controls(client, session_factory, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path))
    admin = await _login(client)
    org = (await client.get("/api/v1/iam/org", headers=_h(admin))).json()
    company = org["companies"][0]
    department = company["departments"][0]
    employee = await client.post("/api/v1/people/employees", json={
        "name": "附件员工", "company_id": company["id"], "department_id": department["id"], "hire_date": "2026-01-01",
    }, headers=_h(admin))
    employee_id = employee.json()["employee"]["id"]
    files = [
        ("files", ("采购审批.md", "# 采购审批\n特殊密钥检索词 Alpha-73921", "text/markdown")),
        ("files", ("补充说明.txt", "普通补充说明 Beta-66118", "text/plain")),
    ]
    uploaded = await client.post(
        f"/api/v1/attachments/people_employee/{employee_id}",
        files=files,
        data={"visibility": "resource", "ai_index": "true", "allow_external_model": "true"},
        headers=_h(admin),
    )
    assert uploaded.status_code == 200, uploaded.text
    assert len(uploaded.json()["items"]) == 2
    listed = (await client.get(f"/api/v1/attachments/people_employee/{employee_id}", headers=_h(admin))).json()["items"]
    assert len(listed) == 2
    assert all(item["parse_status"] == "ready" for item in listed)

    private = await client.post(
        f"/api/v1/attachments/people_employee/{employee_id}",
        files={"files": ("私密备注.md", "仅本人内容 Private-99117", "text/markdown")},
        data={"visibility": "owner", "ai_index": "true", "allow_external_model": "false"},
        headers=_h(admin),
    )
    assert private.status_code == 200
    private_id = private.json()["items"][0]["id"]

    reader = await client.post("/api/v1/iam/users", json={"username": "attachment_reader", "password": "password123"}, headers=_h(admin))
    reader_id = reader.json()["id"]
    await client.post(f"/api/v1/iam/users/{reader_id}/roles", json={"role_code": "hr_specialist"}, headers=_h(admin))
    await client.post(f"/api/v1/iam/users/{reader_id}/roles", json={"role_code": "kb_editor"}, headers=_h(admin))
    reader = await _login(client, "attachment_reader", "password123")
    from app.core.security import create_file_token

    forbidden = await client.get(f"/api/v1/attachments/file/{private_id}?t={create_file_token(reader_id)}")
    assert forbidden.status_code == 403
    reader_list = (await client.get(f"/api/v1/attachments/people_employee/{employee_id}", headers=_h(reader))).json()["items"]
    assert len(reader_list) == 2

    admin_hits = (await client.get("/api/v1/kb/search?q=Private-99117", headers=_h(admin))).json()["items"]
    assert len(admin_hits) == 1
    reader_hits = (await client.get("/api/v1/kb/search?q=Private-99117", headers=_h(reader))).json()["items"]
    assert reader_hits == []

    async with session_factory() as db:
        from app.modules.iam.models import User
        user = (await db.execute(select(User).where(User.username == "admin"))).scalar_one()
        admin_actor = await build_actor(db, user.id)
        external_hits = await knowledge_search(db, admin_actor, "Alpha-73921", model_egress="external")
        assert any(hit["document_title"] == "采购审批.md" for hit in external_hits["items"])
        private_external = await knowledge_search(db, admin_actor, "Private-99117", model_egress="external")
        assert private_external["items"] == []

    first_id = uploaded.json()["items"][0]["id"]
    deleted = await client.delete(f"/api/v1/attachments/{first_id}", headers=_h(admin))
    assert deleted.status_code == 200
    remaining = (await client.get(f"/api/v1/attachments/people_employee/{employee_id}", headers=_h(admin))).json()["items"]
    assert len(remaining) == 2
