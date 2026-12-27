"""常用企业审批模板，作为可编辑草稿而不是不可变流程。"""
from __future__ import annotations

from app.core.actor import Actor
from app.core.errors import AppError
from app.modules.workflow.schemas import DefinitionCreate
from app.modules.workflow.service import create_definition


def _graph(second_title="主管审批"):
    return {
        "nodes": [
            {"id": "start", "type": "start", "config": {"title": "发起申请"}},
            {"id": "manager", "type": "approver", "config": {"title": second_title, "apv_rel": "or", "assignee_ids": []}},
            {"id": "end", "type": "end", "config": {"title": "完成"}},
        ],
        "edges": [{"source": "start", "target": "manager"}, {"source": "manager", "target": "end"}],
    }


def _settings():
    return {
        "visible_user_ids": [], "submit_user_ids": [], "allow_delegate": False,
        "allow_edit_approver": False, "allow_cancel": True,
        "empty_assignee": "fallback", "fallback_user_id": "", "repeat_approval": "first_only",
        "require_comment_approve": False, "require_comment_reject": True, "notify_publish": True,
    }


def _field(key, label, type_, required=False, **extra):
    return {"key": key, "label": label, "type": type_, "required": required, "width": extra.pop("width", 6), **extra}


TEMPLATES = {
    "purchase": {
        "name": "采购申请", "description": "采购明细、预算金额、成本中心与主管审批", "category": "采购",
        "graph": _graph("采购主管审批"),
        "form_schema": [
            _field("reason", "采购事由", "textarea", True, width=12),
            _field("cost_center", "成本中心", "select", True, data_source={"type": "table", "table_id": "", "value_field": "code", "label_field": "name"}),
            _field("items", "采购明细", "detail", True, width=12, fields=[_field("name", "物品名称", "text", True), _field("quantity", "数量", "number", True), _field("price", "单价", "money", True)]),
            _field("total_amount", "预算总额", "money", True),
            _field("expected_date", "期望到货日", "date"),
            _field("attachments", "采购附件", "attachment", width=12),
        ],
        "settings": _settings(),
    },
    "expense": {
        "name": "费用报销", "description": "费用类型、金额、行程、发票与财务审批", "category": "财务",
        "graph": _graph("财务审批"),
        "form_schema": [
            _field("expense_type", "费用类型", "select", True, data_source={"type": "static", "options": ["差旅费", "办公费", "业务招待费", "交通费", "其他"]}),
            _field("reason", "报销说明", "textarea", True, width=12),
            _field("amount", "报销金额", "money", True),
            _field("expense_date", "费用日期", "date", True),
            _field("cost_center", "成本中心", "select", data_source={"type": "table", "table_id": "", "value_field": "code", "label_field": "name"}),
            _field("invoice_files", "发票与凭证", "attachment", width=12),
        ],
        "settings": _settings(),
    },
    "leave": {
        "name": "请假申请", "description": "假期类型、起止时间、时长与主管审批", "category": "人事",
        "graph": _graph("直属主管审批"),
        "form_schema": [
            _field("leave_type", "假期类型", "select", True, data_source={"type": "static", "options": ["年假", "事假", "病假", "调休", "婚假", "产假", "陪产假", "其他"]}),
            _field("start_at", "开始时间", "datetime", True),
            _field("end_at", "结束时间", "datetime", True),
            _field("duration", "请假时长（天）", "duration", True),
            _field("reason", "请假原因", "textarea", True, width=12),
            _field("handover", "工作交接人", "member"),
        ],
        "settings": _settings(),
    },
    "contract": {
        "name": "合同审批", "description": "合同主体、金额、期限、负责人和合同附件", "category": "法务",
        "graph": _graph("法务与主管审批"),
        "form_schema": [
            _field("counterparty", "合同相对方", "text", True),
            _field("contract_no", "合同编号", "text", True),
            _field("amount", "合同金额", "money", True),
            _field("start_date", "开始日期", "date", True),
            _field("end_date", "结束日期", "date", True),
            _field("owner", "合同负责人", "member", True),
            _field("department", "负责部门", "department"),
            _field("summary", "合同摘要", "textarea", width=12),
            _field("contract_files", "合同文本与资质", "attachment", width=12),
        ],
        "settings": _settings(),
    },
    "payment": {
        "name": "付款申请", "description": "收款账户、合同关联、付款金额与财务审批", "category": "财务",
        "graph": _graph("财务付款审批"),
        "form_schema": [
            _field("related_contract", "关联合同申请", "related_instance"),
            _field("payee", "收款单位", "text", True),
            _field("bank_account", "收款账户", "bank_account", True),
            _field("amount", "付款金额", "money", True),
            _field("payment_date", "期望付款日", "date"),
            _field("purpose", "付款用途", "textarea", True, width=12),
            _field("payment_files", "合同与付款依据", "attachment", width=12),
        ],
        "settings": _settings(),
    },
}


def catalog() -> list[dict]:
    return [{"id": key, **value} for key, value in TEMPLATES.items()]


async def instantiate(db, actor: Actor, template_id: str, name: str = "") -> dict:
    template = TEMPLATES.get(template_id)
    if template is None:
        raise AppError("not_found", "流程模板不存在", 404)
    payload = DefinitionCreate(
        name=name or f"{template['name']}（副本）",
        description=template["description"], category=template["category"],
        graph=template["graph"], form_schema=template["form_schema"], settings=template["settings"], status="draft",
    )
    return await create_definition(db, actor, payload)
