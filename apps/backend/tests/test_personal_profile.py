"""个人资料、多银行账号、紧急联系人、隐私与员工账号同步测试。"""
import json

from sqlalchemy import select

from app.modules.iam.models import UserBankAccount
from app.modules.platform.models import AuditEvent


async def _login(client, username="admin", password="admin123"):
    result = await client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert result.status_code == 200
    return result.json()["access_token"]


def _h(token):
    return {"Authorization": f"Bearer {token}"}


def _payload(**overrides):
    payload = {
        "display_name": "个人测试姓名",
        "phone": "13800001111",
        "bank_accounts": [
            {"label": "工资卡", "bank_name": "测试银行", "account_name": "个人测试姓名", "account_number": "622202000011112222", "is_primary": True},
            {"label": "备用卡", "bank_name": "第二银行", "account_number": "622202000033334444", "is_primary": True},
        ],
        "emergency_contacts": [
            {"name": "联系人甲", "relationship": "家人", "phone": "13900001111"},
            {"name": "联系人乙", "relationship": "朋友", "phone": "13900002222"},
        ],
    }
    payload.update(overrides)
    return payload


async def test_profile_multi_value_privacy_roles_and_validation(client, session_factory):
    admin = await _login(client)
    demo = await _login(client, "demo", "demo1234")
    saved = await client.put("/api/v1/iam/profile", json=_payload(), headers=_h(admin))
    assert saved.status_code == 200, saved.text
    profile = saved.json()
    assert profile["display_name"] == "个人测试姓名"
    assert len(profile["bank_accounts"]) == 2
    assert len(profile["emergency_contacts"]) == 2
    assert sum(item["is_primary"] for item in profile["bank_accounts"]) == 1
    assert sum(item["is_primary"] for item in profile["emergency_contacts"]) == 1
    assert any(role["code"] == "system_admin" and role["name"] for role in profile["roles"])
    assert "job_title" not in profile and "employee_no" not in profile

    demo_profile = await client.get("/api/v1/iam/profile", headers=_h(demo))
    assert demo_profile.status_code == 200
    assert demo_profile.json()["display_name"] != "个人测试姓名"
    assert demo_profile.json()["bank_accounts"] == []
    assert demo_profile.json()["emergency_contacts"] == []

    async with session_factory() as db:
        bank = (await db.execute(select(UserBankAccount))).scalars().first()
        assert bank.account_number_enc != "622202000011112222"
        assert "622202000011112222" not in bank.account_number_enc
        events = (await db.execute(select(AuditEvent).where(AuditEvent.action == "iam.profile.update"))).scalars().all()
        serialized = json.dumps([{"before": event.before, "after": event.after} for event in events], ensure_ascii=False)
        assert "622202000011112222" not in serialized
        assert "13800001111" not in serialized

    invalid = await client.put("/api/v1/iam/profile", json=_payload(bank_accounts=[{"bank_name": "测试银行", "account_number": "abc"}]), headers=_h(admin))
    assert invalid.status_code == 422
    role_write = await client.put("/api/v1/iam/profile", json=_payload(roles=[]), headers=_h(admin))
    assert role_write.status_code == 422
    unchanged = await client.get("/api/v1/iam/profile", headers=_h(admin))
    assert len(unchanged.json()["bank_accounts"]) == 2


async def test_employee_account_profile_two_way_sync(client):
    admin = await _login(client)
    org = (await client.get("/api/v1/iam/org", headers=_h(admin))).json()
    company = org["companies"][0]
    department = company["departments"][0]
    created = await client.post("/api/v1/people/employees", json={
        "name": "员工账号姓名", "company_id": company["id"], "department_id": department["id"],
        "user_id": (await client.get("/api/v1/auth/me", headers=_h(admin))).json()["actor"]["user_id"],
        "create_account": False, "phone": "13700001111", "hire_date": "2026-01-01",
    }, headers=_h(admin))
    assert created.status_code == 200, created.text
    employee_id = created.json()["employee"]["id"]

    profile = await client.get("/api/v1/iam/profile", headers=_h(admin))
    assert profile.json()["employee_linked"] is True
    assert profile.json()["phone"] == "13700001111"
    saved = await client.put("/api/v1/iam/profile", json=_payload(display_name="本人维护姓名", phone="13600001111", bank_accounts=[], emergency_contacts=[]), headers=_h(admin))
    assert saved.status_code == 200
    employee = await client.get(f"/api/v1/people/employees/{employee_id}", headers=_h(admin))
    assert employee.json()["employee"]["name"] == "本人维护姓名"
    assert employee.json()["employee"]["phone"] == "13600001111"

    updated = await client.patch(f"/api/v1/people/employees/{employee_id}", json={"name": "人事维护姓名", "phone": "13500001111"}, headers=_h(admin))
    assert updated.status_code == 200
    profile = await client.get("/api/v1/iam/profile", headers=_h(admin))
    assert profile.json()["display_name"] == "人事维护姓名"
    assert profile.json()["phone"] == "13500001111"
