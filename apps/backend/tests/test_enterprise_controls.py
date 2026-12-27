"""财务、人事、销售、流程与内审的岗位级端到端场景测试。"""
from app.modules.platform.models import AuditEvent
from sqlalchemy import select


async def _login(client, username="admin", password="admin123"):
    result = await client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert result.status_code == 200, result.text
    return result.json()["access_token"]


def _h(token):
    return {"Authorization": f"Bearer {token}"}


async def _user(client, admin_token, username, role):
    result = await client.post("/api/v1/iam/users", json={"username": username, "display_name": username, "password": "password123"}, headers=_h(admin_token))
    assert result.status_code == 200, result.text
    user_id = result.json()["id"]
    assigned = await client.post(f"/api/v1/iam/users/{user_id}/roles", json={"role_code": role}, headers=_h(admin_token))
    assert assigned.status_code == 200, assigned.text
    return user_id, await _login(client, username, "password123")


def _graph(assignee_id, field_required=True):
    return {
        "nodes": [
            {"id": "start", "type": "start"},
            {"id": "approve", "type": "approver", "config": {"title": "岗位审批", "assignee_ids": [assignee_id]}},
            {"id": "end", "type": "end"},
        ],
        "edges": [{"source": "start", "target": "approve"}, {"source": "approve", "target": "end"}],
    }


async def test_workflow_snapshot_form_cancel_and_audit_tamper_detection(client, session_factory):
    admin = await _login(client)
    leader, leader_token = await _user(client, admin, "wf_leader", "member")
    boss, boss_token = await _user(client, admin, "wf_boss", "member")
    definition = await client.post("/api/v1/workflow/definitions", json={
        "name": "内控采购申请", "status": "published", "graph": _graph(leader),
        "form_schema": [
            {"key": "amount", "label": "金额", "type": "number", "required": True},
            {"key": "kind", "label": "采购类型", "type": "select", "options": ["物料", "服务"], "required": True},
        ],
    }, headers=_h(admin))
    assert definition.status_code == 200
    definition_id = definition.json()["id"]

    invalid = await client.post("/api/v1/workflow/instances", json={"definition_id": definition_id, "title": "缺少字段", "form_data": {"amount": 100}}, headers=_h(admin))
    assert invalid.status_code == 422
    assert invalid.json()["code"] == "form_required"
    started = await client.post("/api/v1/workflow/instances", json={"definition_id": definition_id, "title": "原版本申请", "form_data": {"amount": 100, "kind": "物料"}}, headers=_h(admin))
    assert started.status_code == 200, started.text
    original = started.json()
    assert original["instance"]["definition_version"] == 1
    assert original["tasks"][0]["assignee_id"] == leader

    updated = await client.put(f"/api/v1/workflow/definitions/{definition_id}", json={"graph": _graph(boss)}, headers=_h(admin))
    assert updated.status_code == 200
    assert updated.json()["version"] == 2
    denied = await client.post(f"/api/v1/workflow/tasks/{original['tasks'][0]['id']}/decide", json={"approve": True}, headers=_h(boss_token))
    assert denied.status_code == 403
    approved = await client.post(f"/api/v1/workflow/tasks/{original['tasks'][0]['id']}/decide", json={"approve": True, "comment": "按原版本审批"}, headers=_h(leader_token))
    assert approved.status_code == 200
    assert approved.json()["instance"]["status"] == "approved"

    second = await client.post("/api/v1/workflow/instances", json={"definition_id": definition_id, "title": "新版本申请", "form_data": {"amount": 200, "kind": "服务"}}, headers=_h(admin))
    assert second.json()["instance"]["definition_version"] == 2
    assert second.json()["tasks"][0]["assignee_id"] == boss
    cannot_cancel = await client.post(f"/api/v1/workflow/instances/{second.json()['instance']['id']}/cancel", json={"reason": "越权撤销"}, headers=_h(boss_token))
    assert cannot_cancel.status_code == 403
    cancelled = await client.post(f"/api/v1/workflow/instances/{second.json()['instance']['id']}/cancel", json={"reason": "申请资料有误"}, headers=_h(admin))
    assert cancelled.status_code == 200
    assert cancelled.json()["instance"]["status"] == "cancelled"

    verified = await client.get("/api/v1/platform/audit/verify", headers=_h(admin))
    assert verified.status_code == 200
    assert verified.json()["valid"] is True
    async with session_factory() as db:
        event = (await db.execute(select(AuditEvent).order_by(AuditEvent.sequence))).scalars().first()
        event.resource_label = "被篡改的历史记录"
        await db.commit()
    tampered = await client.get("/api/v1/platform/audit/verify", headers=_h(admin))
    assert tampered.json()["valid"] is False


async def test_finance_sod_cash_and_period_controls(client):
    admin = await _login(client)
    _accountant_id, accountant = await _user(client, admin, "finance_reviewer", "accountant")
    accounts = (await client.get("/api/v1/finance/accounts", headers=_h(admin))).json()["items"]
    account_map = {row["code"]: row["id"] for row in accounts}
    created = await client.post("/api/v1/finance/vouchers", json={
        "voucher_date": "2026-12-01", "summary": "测试收入", "submit": True,
        "lines": [{"account_code": "1002", "debit": 1000}, {"account_code": "6001", "credit": 1000}],
    }, headers=_h(admin))
    assert created.status_code == 200, created.text
    voucher_id = created.json()["id"]
    self_review = await client.post(f"/api/v1/finance/vouchers/{voucher_id}/review", json={"approve": True}, headers=_h(admin))
    assert self_review.status_code == 409
    reviewed = await client.post(f"/api/v1/finance/vouchers/{voucher_id}/review", json={"approve": True}, headers=_h(accountant))
    assert reviewed.status_code == 200
    posted = await client.post(f"/api/v1/finance/vouchers/{voucher_id}/post", headers=_h(accountant))
    assert posted.status_code == 200

    cash_accounts = (await client.get("/api/v1/finance/cash/accounts", headers=_h(admin))).json()["items"]
    bank = next(row for row in cash_accounts if row["account_id"] == account_map["1002"])
    cash = await client.post("/api/v1/finance/cash/transactions", json={
        "cash_account_id": bank["id"], "offset_account_id": account_map["6001"], "direction": "in",
        "amount": 500, "business_date": "2026-12-02", "summary": "其他收款", "reference_no": "CASH-001",
    }, headers=_h(admin))
    assert cash.status_code == 200, cash.text
    cash_voucher = cash.json()["voucher_id"]
    await client.post(f"/api/v1/finance/vouchers/{cash_voucher}/review", json={"approve": True}, headers=_h(accountant))
    await client.post(f"/api/v1/finance/vouchers/{cash_voucher}/post", headers=_h(accountant))

    closed = await client.post("/api/v1/finance/periods/close", json={"year": 2026, "month": 12}, headers=_h(admin))
    assert closed.status_code == 200, closed.text
    blocked = await client.post("/api/v1/finance/vouchers", json={
        "voucher_date": "2026-12-03", "lines": [{"account_code": "1002", "debit": 10}, {"account_code": "6001", "credit": 10}],
    }, headers=_h(admin))
    assert blocked.status_code == 409
    assert blocked.json()["code"] == "period_closed"
    reopened = await client.post("/api/v1/finance/periods/reopen", json={"year": 2026, "month": 12, "reason": "内审发现调整事项"}, headers=_h(admin))
    assert reopened.status_code == 200
    trial = (await client.get("/api/v1/finance/reports/trial-balance", headers=_h(admin))).json()
    assert trial["total_debit"] == trial["total_credit"] == 1500
    account_set = await client.post("/api/v1/finance/account-sets", json={"name": "历史迁移账套", "code": "MIGRATE", "voucher_prefix": "记"}, headers=_h(admin))
    assert account_set.status_code == 200
    migrated = await client.post("/api/v1/finance/vouchers", json={
        "voucher_date": "2026-12-04", "summary": "迁移后编号",
        "lines": [{"account_code": "1002", "debit": 10}, {"account_code": "6001", "credit": 10}],
    }, headers=_h(admin))
    assert migrated.status_code == 200, migrated.text
    assert migrated.json()["voucher_no"].endswith("0003")


async def test_people_lifecycle_disables_account_and_tokens(client):
    admin = await _login(client)
    org = (await client.get("/api/v1/iam/org", headers=_h(admin))).json()
    company = org["companies"][0]
    department = company["departments"][0]
    second_dept = await client.post("/api/v1/iam/org/departments", json={"company_id": company["id"], "name": "客户成功部"}, headers=_h(admin))
    assert second_dept.status_code == 200
    created = await client.post("/api/v1/people/employees", json={
        "name": "入职员工", "company_id": company["id"], "department_id": department["id"],
        "create_account": True, "username": "people_user", "password": "initial123", "email": "people@example.com",
        "job_title": "客服专员", "hire_date": "2026-01-01", "probation_end_date": "2026-12-31",
    }, headers=_h(admin))
    assert created.status_code == 200, created.text
    employee = created.json()["employee"]
    assert employee["status"] == "probation"
    employee_token = await _login(client, "people_user", "initial123")
    pat = await client.post("/api/v1/iam/tokens", json={"name": "员工集成令牌"}, headers=_h(employee_token))
    raw_pat = pat.json()["token"]

    transferred = await client.post(f"/api/v1/people/employees/{employee['id']}/transfer", json={
        "department_id": second_dept.json()["id"], "job_title": "客户成功主管", "effective_date": "2026-06-01", "reason": "组织调整",
    }, headers=_h(admin))
    assert transferred.status_code == 200
    assert transferred.json()["employee"]["department_name"] == "客户成功部"
    passed = await client.post(f"/api/v1/people/employees/{employee['id']}/probation-pass", json={"effective_date": "2026-06-15"}, headers=_h(admin))
    assert passed.status_code == 200
    assert passed.json()["employee"]["status"] == "active"
    contract = await client.post(f"/api/v1/people/employees/{employee['id']}/contracts", json={
        "contract_no": "LABOR-001", "start_date": "2026-01-01", "end_date": "2028-12-31", "signed_date": "2026-01-01",
    }, headers=_h(admin))
    assert contract.status_code == 200

    offboarded = await client.post(f"/api/v1/people/employees/{employee['id']}/offboard", json={"effective_date": "2026-12-20", "reason": "个人原因离职"}, headers=_h(admin))
    assert offboarded.status_code == 200, offboarded.text
    assert offboarded.json()["employee"]["account_active"] is False
    assert offboarded.json()["contracts"][0]["status"] == "terminated"
    old_login = await client.post("/api/v1/auth/login", json={"username": "people_user", "password": "initial123"})
    assert old_login.status_code == 401
    pat_me = await client.get("/api/v1/auth/me", headers=_h(raw_pat))
    assert pat_me.status_code == 401
    stats = (await client.get("/api/v1/people/stats", headers=_h(admin))).json()
    assert stats["offboarded_this_month"] == 1


async def test_sales_contract_invoice_receipt_finance_closed_loop(client):
    admin = await _login(client)
    _sales_id, sales = await _user(client, admin, "sales_owner", "salesperson")
    _director_id, director = await _user(client, admin, "sales_director_user", "sales_director")
    _cashier_id, cashier = await _user(client, admin, "sales_cashier", "cashier")
    _accountant_id, accountant = await _user(client, admin, "sales_accountant", "accountant")
    customer = await client.post("/api/v1/crm/customers", json={"name": "闭环客户有限公司", "contact_name": "客户负责人"}, headers=_h(sales))
    assert customer.status_code == 200
    customer_id = customer.json()["id"]
    contract = await client.post("/api/v1/sales/contracts", json={
        "contract_no": "SALE-2026-001", "customer_id": customer_id, "title": "企业平台建设合同",
        "amount": 12000, "start_date": "2026-01-01", "end_date": "2026-12-31", "submit": True,
    }, headers=_h(sales))
    assert contract.status_code == 200, contract.text
    contract_id = contract.json()["contract"]["id"]
    cannot_approve = await client.post(f"/api/v1/sales/contracts/{contract_id}/approve", headers=_h(sales))
    assert cannot_approve.status_code == 403
    approved = await client.post(f"/api/v1/sales/contracts/{contract_id}/approve", headers=_h(director))
    assert approved.status_code == 200
    assert approved.json()["contract"]["status"] == "active"

    for index, title in enumerate(("蓝图确认", "系统交付"), start=1):
        milestone = await client.post(f"/api/v1/sales/contracts/{contract_id}/milestones", json={"title": title, "due_date": f"2026-0{index}-28", "amount": 6000, "sort_order": index}, headers=_h(sales))
        assert milestone.status_code == 200
    excessive = await client.post(f"/api/v1/sales/contracts/{contract_id}/milestones", json={"title": "超额节点", "due_date": "2026-03-30", "amount": 1}, headers=_h(sales))
    assert excessive.status_code == 422

    invoice = await client.post(f"/api/v1/sales/contracts/{contract_id}/invoices", json={
        "invoice_no": "INV-001", "amount": 12000, "tax_amount": 1200,
        "invoice_date": "2026-02-01", "due_date": "2026-03-01", "invoice_type": "special",
    }, headers=_h(admin))
    assert invoice.status_code == 200, invoice.text
    invoice_id = invoice.json()["id"]
    over_invoice = await client.post(f"/api/v1/sales/contracts/{contract_id}/invoices", json={"invoice_no": "INV-002", "amount": 1, "invoice_date": "2026-02-01", "due_date": "2026-03-01"}, headers=_h(admin))
    assert over_invoice.status_code == 422

    cash_accounts = (await client.get("/api/v1/finance/cash/accounts", headers=_h(cashier))).json()["items"]
    accounts = (await client.get("/api/v1/finance/accounts", headers=_h(cashier))).json()["items"]
    bank_gl = next(row["id"] for row in accounts if row["code"] == "1002")
    bank = next(row for row in cash_accounts if row["account_id"] == bank_gl)
    first_receipt = await client.post(f"/api/v1/sales/contracts/{contract_id}/receipts", json={
        "receipt_no": "REC-001", "cash_account_id": bank["id"], "amount": 5000, "receipt_date": "2026-02-15",
        "allocations": [{"invoice_id": invoice_id, "amount": 5000}], "reference_no": "BANK-001",
    }, headers=_h(cashier))
    assert first_receipt.status_code == 200, first_receipt.text
    over_receipt = await client.post(f"/api/v1/sales/contracts/{contract_id}/receipts", json={
        "receipt_no": "REC-002", "cash_account_id": bank["id"], "amount": 8000, "receipt_date": "2026-02-20",
        "allocations": [{"invoice_id": invoice_id, "amount": 8000}],
    }, headers=_h(cashier))
    assert over_receipt.status_code == 422
    second_receipt = await client.post(f"/api/v1/sales/contracts/{contract_id}/receipts", json={
        "receipt_no": "REC-002", "cash_account_id": bank["id"], "amount": 7000, "receipt_date": "2026-02-20",
        "allocations": [{"invoice_id": invoice_id, "amount": 7000}], "reference_no": "BANK-002",
    }, headers=_h(cashier))
    assert second_receipt.status_code == 200

    vouchers = (await client.get("/api/v1/finance/vouchers", headers=_h(accountant))).json()["items"]
    business_vouchers = [row for row in vouchers if row["source_type"] in ("sales_invoice", "sales_receipt")]
    assert len(business_vouchers) == 3
    for voucher in business_vouchers:
        review = await client.post(f"/api/v1/finance/vouchers/{voucher['id']}/review", json={"approve": True}, headers=_h(accountant))
        assert review.status_code == 200, review.text
        post = await client.post(f"/api/v1/finance/vouchers/{voucher['id']}/post", headers=_h(accountant))
        assert post.status_code == 200, post.text

    milestones = (await client.get(f"/api/v1/sales/contracts/{contract_id}", headers=_h(sales))).json()["milestones"]
    for milestone in milestones:
        completed = await client.post(f"/api/v1/sales/milestones/{milestone['id']}/complete", json={"evidence": f"{milestone['title']}验收单已签署"}, headers=_h(sales))
        assert completed.status_code == 200
    detail = (await client.get(f"/api/v1/sales/contracts/{contract_id}", headers=_h(director))).json()
    assert detail["contract"]["receivable"] == 0
    completed = await client.post(f"/api/v1/sales/contracts/{contract_id}/complete", headers=_h(director))
    assert completed.status_code == 200, completed.text
    assert completed.json()["contract"]["status"] == "completed"

    cash_after = (await client.get("/api/v1/finance/cash/accounts", headers=_h(cashier))).json()["items"]
    assert all(row["difference"] == 0 for row in cash_after)
    trial = (await client.get("/api/v1/finance/reports/trial-balance", headers=_h(accountant))).json()
    balances = {row["code"]: row["balance"] for row in trial["items"]}
    assert balances["1122"] == 0
    assert balances["6001"] == 10800
    assert balances["2221"] == 1200
    summary = (await client.get("/api/v1/sales/summary", headers=_h(director))).json()
    assert summary["received_amount"] == 12000
    assert summary["receivable_amount"] == 0
    report = await client.get("/api/v1/reports/executive", headers=_h(director))
    assert report.status_code == 200
    assert report.json()["sales"]["received_amount"] == 12000
    assert report.json()["cash"]["unreconciled_difference"] == 0
    brief = await client.get("/api/v1/reports/executive/brief", headers=_h(director))
    assert "累计收款 12000.00" in brief.json()["text"]
