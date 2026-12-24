"""企业初始化、SMTP 配置与账套联动的集成测试。"""
from app.modules.platform import mailer


async def _login(client):
    result = await client.post("/api/v1/auth/login", json={"username": "admin", "password": "admin123"})
    return result.json()["access_token"]


def _h(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


async def test_full_company_onboarding_flow(client, session_factory, monkeypatch):
    token = await _login(client)
    headers = _h(token)

    reset = await client.post("/api/v1/platform/setup/reset", headers=headers)
    assert reset.status_code == 200
    assert reset.json()["setup_completed"] is False

    invalid = await client.post(
        "/api/v1/platform/setup/company",
        json={"name": "新办企业", "public_base_url": "not-a-url"},
        headers=headers,
    )
    assert invalid.status_code == 422

    company = await client.post(
        "/api/v1/platform/setup/company",
        json={
            "name": "新办企业",
            "code": "NEWCO",
            "app_name": "新办协同",
            "public_base_url": "https://ent.example.com/",
            "email": "owner@example.com",
            "new_password": "owner12345",
        },
        headers=headers,
    )
    assert company.status_code == 200
    assert company.json()["status"]["steps"]["company"] is True
    assert company.json()["status"]["company"]["public_base_url"] == "https://ent.example.com"

    smtp = await client.put(
        "/api/v1/platform/settings/smtp",
        json={
            "host": "smtp.example.com",
            "port": 587,
            "security": "starttls",
            "username": "notify@example.com",
            "password": "smtp-secret",
            "from_email": "notify@example.com",
            "from_name": "新办协同",
        },
        headers=headers,
    )
    assert smtp.status_code == 200
    assert smtp.json()["password_set"] is True
    assert "smtp-secret" not in str(smtp.json())

    sent: list[tuple[dict, str | None, str, str]] = []

    def fake_send(config, recipient, subject, body):
        sent.append((config, recipient, subject, body))

    monkeypatch.setattr(mailer, "_send_sync", fake_send)
    tested = await client.post(
        "/api/v1/platform/settings/smtp/test",
        json={"recipient": "owner@example.com"},
        headers=headers,
    )
    assert tested.status_code == 200
    assert len(sent) == 1

    organization = await client.post(
        "/api/v1/platform/setup/organization",
        json={
            "departments": [{"name": "总部"}, {"name": "研发中心"}],
            "users": [
                {
                    "username": "new_employee",
                    "display_name": "新员工",
                    "email": "employee@example.com",
                    "password": "employee123",
                    "send_invite": True,
                }
            ],
        },
        headers=headers,
    )
    assert organization.status_code == 200
    assert organization.json()["invited"] == ["new_employee"]
    assert organization.json()["status"]["steps"]["organization"] is True
    assert len(sent) == 2

    finance = await client.post(
        "/api/v1/platform/setup/finance",
        json={"name": "新办企业账套", "code": "NEWCO", "currency": "CNY", "voucher_prefix": "记"},
        headers=headers,
    )
    assert finance.status_code == 200
    assert finance.json()["status"]["steps"]["finance"] is True

    completed = await client.post("/api/v1/platform/setup/complete", headers=headers)
    assert completed.status_code == 200
    assert completed.json()["setup_completed"] is True
    assert completed.json()["account_set"]["code"] == "NEWCO"

    accounts = (await client.get("/api/v1/finance/accounts", headers=headers)).json()["items"]
    voucher = await client.post(
        "/api/v1/finance/vouchers",
        json={
            "voucher_date": "2026-01-01",
            "summary": "开办费",
            "lines": [
                {"account_id": accounts[0]["id"], "summary": "现金", "debit": 100, "credit": 0},
                {"account_id": accounts[-1]["id"], "summary": "管理费用", "debit": 0, "credit": 100},
            ],
        },
        headers=headers,
    )
    assert voucher.status_code == 200
    assert voucher.json()["voucher_no"].startswith("记-")
    assert voucher.json()["account_set_id"] == finance.json()["account_set_id"]
