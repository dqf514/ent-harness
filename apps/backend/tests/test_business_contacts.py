"""客户与往来单位多联系人、业务归属、快照和迁移测试。"""
from sqlalchemy import select

from app.modules.crm.models import Customer, CustomerContact
from app.modules.iam.models import User
from app.modules.inventory.models import Partner, PartnerContact


async def _login(client, username="admin", password="admin123"):
    response = await client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert response.status_code == 200, response.text
    return response.json()["access_token"]


def _h(token):
    return {"Authorization": f"Bearer {token}"}


async def _customer(client, token, name="远山科技", private=False):
    response = await client.post("/api/v1/crm/customers", json={
        "name": name, "contact_name": "李经理", "contact_phone": "13800000001", "contact_email": "li@example.com", "is_private": private,
    }, headers=_h(token))
    assert response.status_code == 200, response.text
    return response.json()


async def _contact(client, token, customer_id, name, phone, email="", primary=False):
    response = await client.post(f"/api/v1/crm/customers/{customer_id}/contacts", json={
        "name": name, "job_title": "财务经理", "department": "财务部", "phone": phone, "email": email, "is_primary": primary,
    }, headers=_h(token))
    assert response.status_code == 200, response.text
    return response.json()


async def _partner(client, token, name="优选供应商"):
    response = await client.post("/api/v1/inventory/partners", json={
        "name": name, "partner_type": "supplier", "contact_name": "采购甲", "phone": "13800000011", "email": "purchase@example.com",
    }, headers=_h(token))
    assert response.status_code == 200, response.text
    return response.json()


async def _partner_contact(client, token, partner_id, name, phone, primary=False):
    response = await client.post(f"/api/v1/inventory/partners/{partner_id}/contacts", json={
        "name": name, "phone": phone, "job_title": "销售经理", "is_primary": primary,
    }, headers=_h(token))
    assert response.status_code == 200, response.text
    return response.json()


async def test_customer_multiple_contacts_primary_search_and_legacy_sync(client):
    token = await _login(client)
    customer = await _customer(client, token)
    customer_id = customer["id"]
    assert customer["contact_count"] == 1 and customer["contact_name"] == "李经理"
    second = await _contact(client, token, customer_id, "王会计", "13800000002", "wang@example.com")
    duplicate = await client.post(f"/api/v1/crm/customers/{customer_id}/contacts", json={"name": "王会计", "phone": "13800000002", "email": "wang@example.com"}, headers=_h(token))
    assert duplicate.status_code == 409
    search = await client.get("/api/v1/crm/customers?q=wang%40example.com", headers=_h(token))
    assert search.json()["total"] == 1 and search.json()["items"][0]["contact_count"] == 2

    promoted = await client.patch(f"/api/v1/crm/contacts/{second['id']}", json={"is_primary": True}, headers=_h(token))
    assert promoted.status_code == 200 and promoted.json()["is_primary"]
    detail = await client.get(f"/api/v1/crm/customers/{customer_id}", headers=_h(token))
    assert detail.json()["customer"]["contact_name"] == "王会计"
    assert sum(item["is_primary"] for item in detail.json()["contacts"]) == 1

    disabled = await client.patch(f"/api/v1/crm/contacts/{second['id']}", json={"is_active": False}, headers=_h(token))
    assert disabled.status_code == 200
    detail = await client.get(f"/api/v1/crm/customers/{customer_id}", headers=_h(token))
    assert detail.json()["customer"]["contact_name"] == "李经理"
    invalid = await client.patch(f"/api/v1/crm/contacts/{second['id']}", json={"is_primary": True}, headers=_h(token))
    assert invalid.status_code == 422

    legacy = await client.patch(f"/api/v1/crm/customers/{customer_id}", json={"contact_name": "李总经理", "contact_phone": "13800000003"}, headers=_h(token))
    assert legacy.status_code == 200 and legacy.json()["contact_name"] == "李总经理"
    contacts = (await client.get(f"/api/v1/crm/customers/{customer_id}/contacts", headers=_h(token))).json()["items"]
    primary = next(item for item in contacts if item["is_primary"])
    assert primary["phone"] == "13800000003"
    first_id = primary["id"]
    await client.patch(f"/api/v1/crm/contacts/{first_id}", json={"is_active": False}, headers=_h(token))
    detail = await client.get(f"/api/v1/crm/customers/{customer_id}", headers=_h(token))
    assert detail.json()["customer"]["contact_name"] == ""
    assert not any(item["is_primary"] for item in detail.json()["contacts"])


async def test_private_customer_and_partner_contact_permissions_and_primary(client):
    admin = await _login(client)
    customer = await _customer(client, admin, "私密客户", private=True)
    contact = (await client.get(f"/api/v1/crm/customers/{customer['id']}/contacts", headers=_h(admin))).json()["items"][0]
    demo = await _login(client, "demo", "demo1234")
    assert (await client.get(f"/api/v1/crm/customers/{customer['id']}/contacts", headers=_h(demo))).status_code == 403
    assert (await client.patch(f"/api/v1/crm/contacts/{contact['id']}", json={"job_title": "越权"}, headers=_h(demo))).status_code == 403
    assert (await client.delete(f"/api/v1/crm/contacts/{contact['id']}", headers=_h(demo))).status_code == 403

    partner = await _partner(client, admin)
    second = await _partner_contact(client, admin, partner["id"], "销售乙", "13800000012", primary=True)
    partners = (await client.get("/api/v1/inventory/partners", headers=_h(admin))).json()["items"]
    row = next(item for item in partners if item["id"] == partner["id"])
    assert row["contact_count"] == 2 and row["contact_name"] == "销售乙"
    await client.patch(f"/api/v1/inventory/contacts/{second['id']}", json={"is_active": False}, headers=_h(admin))
    row = next(item for item in (await client.get("/api/v1/inventory/partners", headers=_h(admin))).json()["items"] if item["id"] == partner["id"])
    assert row["contact_name"] == "采购甲"
    invalid = await client.post(f"/api/v1/inventory/partners/{partner['id']}/contacts", json={"name": "错误邮箱", "email": "invalid"}, headers=_h(admin))
    assert invalid.status_code == 422


async def test_followup_and_sales_contract_contact_snapshot_and_delete_guard(client):
    token = await _login(client)
    customer = await _customer(client, token)
    other = await _customer(client, token, "另一客户")
    other_contact = (await client.get(f"/api/v1/crm/customers/{other['id']}/contacts", headers=_h(token))).json()["items"][0]
    second = await _contact(client, token, customer["id"], "王会计", "13800000002")
    followup = await client.post(f"/api/v1/crm/customers/{customer['id']}/followups", json={"content": "与财务核对回款", "contact_id": second["id"]}, headers=_h(token))
    assert followup.status_code == 200 and followup.json()["contact_name_snapshot"] == "王会计"
    cross = await client.post(f"/api/v1/crm/customers/{customer['id']}/followups", json={"content": "跨单位", "contact_id": other_contact["id"]}, headers=_h(token))
    assert cross.status_code == 422
    await client.patch(f"/api/v1/crm/contacts/{second['id']}", json={"name": "王财务总监"}, headers=_h(token))
    detail = await client.get(f"/api/v1/crm/customers/{customer['id']}", headers=_h(token))
    assert detail.json()["followups"][0]["contact_name_snapshot"] == "王会计"
    blocked = await client.delete(f"/api/v1/crm/contacts/{second['id']}", headers=_h(token))
    assert blocked.status_code == 409

    contract_payload = {"contract_no": "SC-CONTACT-1", "customer_id": customer["id"], "contact_id": second["id"], "title": "联系人合同", "amount": 1000, "start_date": "2026-12-01", "end_date": "2027-01-01", "submit": False}
    contract = await client.post("/api/v1/sales/contracts", json=contract_payload, headers=_h(token))
    assert contract.status_code == 200, contract.text
    assert contract.json()["contract"]["contact_name_snapshot"] == "王财务总监"
    await client.patch(f"/api/v1/crm/contacts/{second['id']}", json={"name": "王新财务"}, headers=_h(token))
    saved_contract = await client.get(f"/api/v1/sales/contracts/{contract.json()['contract']['id']}", headers=_h(token))
    assert saved_contract.json()["contract"]["contact_name_snapshot"] == "王财务总监"
    invalid = await client.post("/api/v1/sales/contracts", json={**contract_payload, "contract_no": "SC-CONTACT-2", "contact_id": other_contact["id"]}, headers=_h(token))
    assert invalid.status_code == 422


async def test_inventory_contract_contact_snapshot_and_unreferenced_delete(client):
    token = await _login(client)
    partner = await _partner(client, token)
    other = await _partner(client, token, "另一供应商")
    other_contact = (await client.get(f"/api/v1/inventory/partners/{other['id']}/contacts", headers=_h(token))).json()["items"][0]
    second = await _partner_contact(client, token, partner["id"], "销售乙", "13800000012")
    payload = {"contract_no": "IC-CONTACT-1", "title": "采购联系人合同", "partner_id": partner["id"], "contact_id": second["id"], "amount": 500, "status": "draft", "start_date": "2026-12-01", "end_date": "2027-01-01"}
    created = await client.post("/api/v1/inventory/contracts", json=payload, headers=_h(token))
    assert created.status_code == 200, created.text
    assert created.json()["contact_name_snapshot"] == "销售乙"
    await client.patch(f"/api/v1/inventory/contacts/{second['id']}", json={"name": "销售总监"}, headers=_h(token))
    contracts = (await client.get("/api/v1/inventory/contracts", headers=_h(token))).json()["items"]
    assert next(item for item in contracts if item["contract_no"] == "IC-CONTACT-1")["contact_name_snapshot"] == "销售乙"
    assert (await client.delete(f"/api/v1/inventory/contacts/{second['id']}", headers=_h(token))).status_code == 409
    cross = await client.post("/api/v1/inventory/contracts", json={**payload, "contract_no": "IC-CONTACT-2", "contact_id": other_contact["id"]}, headers=_h(token))
    assert cross.status_code == 422
    deleted = await client.delete(f"/api/v1/inventory/contacts/{other_contact['id']}", headers=_h(token))
    assert deleted.status_code == 200
    partners = (await client.get("/api/v1/inventory/partners", headers=_h(token))).json()["items"]
    assert next(item for item in partners if item["id"] == other["id"])["contact_name"] == ""


async def test_legacy_contact_migration_is_idempotent(client, session_factory):
    async with session_factory() as db:
        admin_id = (await db.execute(select(User.id).where(User.username == "admin"))).scalar_one()
        customer = Customer(name="迁移客户", contact_name="历史联系人", contact_phone="13800000100", owner_id=admin_id)
        partner = Partner(name="迁移供应商", contact_name="历史采购", phone="13800000101")
        db.add_all([customer, partner])
        await db.commit()
        customer_id, partner_id = customer.id, partner.id
        from app.modules.crm.contact_service import migrate_legacy_contacts as migrate_customers
        from app.modules.inventory.contact_service import migrate_legacy_contacts as migrate_partners

        await migrate_customers(db, admin_id)
        await migrate_partners(db, admin_id)
        await migrate_customers(db, admin_id)
        await migrate_partners(db, admin_id)
        await db.commit()
        customer_contacts = (await db.execute(select(CustomerContact).where(CustomerContact.customer_id == customer_id))).scalars().all()
        partner_contacts = (await db.execute(select(PartnerContact).where(PartnerContact.partner_id == partner_id))).scalars().all()
        assert len(customer_contacts) == 1 and customer_contacts[0].is_primary
        assert len(partner_contacts) == 1 and partner_contacts[0].is_primary
