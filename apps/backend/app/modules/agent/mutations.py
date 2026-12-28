"""受控企业数据变更注册表。

AI 只能调用此处明确登记的服务方法；权限、会话授权与单次审批在执行前重新校验，
不提供任意 ORM、任意 HTTP 或任意 SQL 能力。
"""
from __future__ import annotations

import importlib
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel

from app.core.actor import Actor
from app.core.db import session_scope
from app.core.errors import AppError
from app.core.tools import ToolSpec


@dataclass(frozen=True)
class MutationSpec:
    action: str
    title: str
    permission: str
    module: str
    operation: str
    risk: str
    service: str
    method: str
    schema: type[BaseModel] | None = None
    id_fields: tuple[str, ...] = ()
    kwargs: bool = False

    def tool(self) -> ToolSpec:
        async def handler(actor: Actor, args: dict) -> Any:
            service = importlib.import_module(self.service)
            method = getattr(service, self.method)
            async with session_scope() as db:
                ids = [args[field] for field in self.id_fields]
                if self.kwargs:
                    values = {key: value for key, value in args.items() if key not in self.id_fields}
                    return await method(db, actor, *ids, **values)
                if self.schema is not None:
                    payload = self.schema.model_validate(args)
                    return await method(db, actor, *ids, payload)
                return await method(db, actor, *ids)
        return ToolSpec(
            name=f"workspace_mutate:{self.action}", title=self.title,
            description=f"{self.title}（{self.operation}，{self.risk} 风险）",
            permission=self.permission, approval="approve", risk=self.risk,
            module=self.module, operation=self.operation, handler=handler,
        )


def _m(action: str, title: str, permission: str, module: str, operation: str, risk: str, service: str, method: str, schema=None, ids=(), kwargs=False) -> MutationSpec:
    return MutationSpec(action, title, permission, module, operation, risk, service, method, schema, tuple(ids), kwargs)


def _registry() -> list[MutationSpec]:
    from app.core.contact_schemas import ContactCreate, ContactUpdate
    from app.modules.crm.schemas import CustomerCreate, CustomerUpdate, FollowUpCreate, OpportunityCreate, OpportunityUpdate, TaskCreate, TaskUpdate
    from app.modules.datatable.schemas import RecordCreate, RecordUpdate, TableCreate, TableUpdate
    from app.modules.finance.schemas import AccountUpdate, CashAccountUpdate, VoucherCreate
    from app.modules.inventory.schemas import ContractCreate, ContractUpdate, MaterialCreate, MaterialUpdate, PartnerCreate, PartnerUpdate
    from app.modules.kb.schemas import DocumentCreate, DocumentUpdate, KBCreate, KBUpdate
    from app.modules.people.schemas import EmployeeCreate, EmployeeUpdate
    from app.modules.sales.schemas import ContractCreate as SalesContractCreate, ContractUpdate as SalesContractUpdate, MilestoneCreate, MilestoneUpdate
    from app.modules.chat.schemas import GroupCreate, GroupUpdate, MessageUpdate
    from app.modules.workflow.schemas import DefinitionCreate, DefinitionUpdate, InstanceStart, TaskDecision
    from app.modules.meeting.schemas import MeetingCreate, MeetingUpdate
    from app.modules.mail.schemas import DraftCreate, DraftUpdate, FolderCreate, FolderUpdate, MessageAction, RuleCreate, RuleUpdate

    return [
        _m("profile.contact.create", "添加本人紧急联系人", "agent.chat", "profile", "create", "medium", "app.modules.iam.profile_service", "add_emergency_contact", ids=(), kwargs=True),
        _m("profile.contact.update", "编辑本人紧急联系人", "agent.chat", "profile", "update", "medium", "app.modules.iam.profile_service", "update_emergency_contact", ids=("contact_id",), kwargs=True),
        _m("profile.contact.delete", "删除本人紧急联系人", "agent.chat", "profile", "delete", "high", "app.modules.iam.profile_service", "delete_emergency_contact", ids=("contact_id",)),
        _m("crm.customer.create", "创建客户", "crm.customer", "crm", "create", "medium", "app.modules.crm.service", "create_customer", CustomerCreate),
        _m("crm.customer.update", "编辑客户", "crm.customer", "crm", "update", "medium", "app.modules.crm.service", "update_customer", CustomerUpdate, ("customer_id",)),
        _m("crm.customer.delete", "删除无下游引用客户", "crm.customer", "crm", "delete", "high", "app.modules.crm.service", "delete_customer", ids=("customer_id",)),
        _m("crm.contact.create", "新增客户联系人", "crm.customer", "crm", "create", "medium", "app.modules.crm.contact_service", "create_contact", ContactCreate, ("customer_id",)),
        _m("crm.contact.update", "编辑客户联系人或主要联系人", "crm.customer", "crm", "update", "medium", "app.modules.crm.contact_service", "update_contact", ContactUpdate, ("contact_id",)),
        _m("crm.contact.delete", "删除未被引用客户联系人", "crm.customer", "crm", "delete", "high", "app.modules.crm.contact_service", "delete_contact", ids=("contact_id",)),
        _m("crm.followup.create", "记录客户跟进", "crm.customer", "crm", "create", "medium", "app.modules.crm.service", "add_followup", FollowUpCreate, ("customer_id",)),
        _m("crm.followup.update", "编辑客户跟进", "crm.customer", "crm", "update", "medium", "app.modules.crm.service", "update_followup", FollowUpCreate, ("followup_id",)),
        _m("crm.followup.delete", "删除客户跟进", "crm.customer", "crm", "delete", "high", "app.modules.crm.service", "delete_followup", ids=("followup_id",)),
        _m("crm.opportunity.create", "创建商机", "crm.customer", "crm", "create", "medium", "app.modules.crm.service", "add_opportunity", OpportunityCreate, ("customer_id",)),
        _m("crm.opportunity.update", "编辑商机", "crm.customer", "crm", "update", "medium", "app.modules.crm.service", "update_opportunity", OpportunityUpdate, ("opportunity_id",)),
        _m("crm.opportunity.delete", "删除未被引用商机", "crm.customer", "crm", "delete", "high", "app.modules.crm.service", "delete_opportunity", ids=("opportunity_id",)),
        _m("crm.task.create", "创建客户任务", "crm.task", "crm", "create", "medium", "app.modules.crm.service", "create_task", TaskCreate),
        _m("crm.task.update", "编辑客户任务", "crm.task", "crm", "update", "medium", "app.modules.crm.service", "update_task", TaskUpdate, ("task_id",)),
        _m("crm.task.delete", "删除客户任务", "crm.task", "crm", "delete", "high", "app.modules.crm.service", "delete_task", ids=("task_id",)),
        _m("inventory.material.create", "创建物料", "inventory.materials", "inventory", "create", "medium", "app.modules.inventory.service", "create_material", MaterialCreate),
        _m("inventory.material.update", "编辑或停用物料", "inventory.materials", "inventory", "update", "medium", "app.modules.inventory.service", "update_material", MaterialUpdate, ("material_id",)),
        _m("inventory.material.delete", "删除无库存物料", "inventory.materials", "inventory", "delete", "high", "app.modules.inventory.service", "delete_material", ids=("material_id",)),
        _m("inventory.partner.create", "创建往来单位", "inventory.partners", "inventory", "create", "medium", "app.modules.inventory.service", "create_partner", PartnerCreate),
        _m("inventory.partner.update", "编辑或停用往来单位", "inventory.partners", "inventory", "update", "medium", "app.modules.inventory.service", "update_partner", PartnerUpdate, ("partner_id",)),
        _m("inventory.partner.delete", "删除无引用往来单位", "inventory.partners", "inventory", "delete", "high", "app.modules.inventory.service", "delete_partner", ids=("partner_id",)),
        _m("inventory.contact.create", "新增往来单位联系人", "inventory.partners", "inventory", "create", "medium", "app.modules.inventory.contact_service", "create_contact", ContactCreate, ("partner_id",)),
        _m("inventory.contact.update", "编辑往来单位联系人或主要联系人", "inventory.partners", "inventory", "update", "medium", "app.modules.inventory.contact_service", "update_contact", ContactUpdate, ("contact_id",)),
        _m("inventory.contact.delete", "删除未被引用往来单位联系人", "inventory.partners", "inventory", "delete", "high", "app.modules.inventory.contact_service", "delete_contact", ids=("contact_id",)),
        _m("inventory.contract.create", "创建库存合同", "inventory.contracts", "inventory", "create", "medium", "app.modules.inventory.service", "create_contract", ContractCreate),
        _m("inventory.contract.update", "编辑库存合同或变更状态", "inventory.contracts", "inventory", "update", "high", "app.modules.inventory.service", "update_contract", ContractUpdate, ("contract_id",)),
        _m("inventory.contract.delete", "删除库存草稿合同", "inventory.contracts", "inventory", "delete", "high", "app.modules.inventory.service", "delete_contract", ids=("contract_id",)),
        _m("sales.contract.create", "创建销售合同", "sales.contracts", "sales", "create", "high", "app.modules.sales.service", "create_contract", SalesContractCreate),
        _m("sales.contract.update", "编辑销售草稿合同", "sales.contracts", "sales", "update", "high", "app.modules.sales.service", "update_contract", SalesContractUpdate, ("contract_id",)),
        _m("sales.contract.delete", "删除销售草稿合同", "sales.contracts", "sales", "delete", "high", "app.modules.sales.service", "delete_contract", ids=("contract_id",)),
        _m("sales.milestone.create", "添加合同执行节点", "sales.contracts", "sales", "create", "high", "app.modules.sales.service", "add_milestone", MilestoneCreate, ("contract_id",)),
        _m("sales.milestone.update", "编辑未完成执行节点", "sales.contracts", "sales", "update", "high", "app.modules.sales.service", "update_milestone", MilestoneUpdate, ("milestone_id",)),
        _m("sales.milestone.delete", "删除未完成执行节点", "sales.contracts", "sales", "delete", "high", "app.modules.sales.service", "delete_milestone", ids=("milestone_id",)),
        _m("kb.library.create", "创建知识库", "kb.knowledge", "kb", "create", "medium", "app.modules.kb.service", "create_kb", KBCreate),
        _m("kb.library.update", "编辑知识库及 AI 策略", "kb.knowledge", "kb", "update", "medium", "app.modules.kb.service", "update_kb", KBUpdate, ("kb_id",)),
        _m("kb.library.delete", "删除知识库及文档", "kb.knowledge", "kb", "delete", "high", "app.modules.kb.service", "delete_kb", ids=("kb_id",)),
        _m("kb.document.create", "创建文本文档", "kb.knowledge", "kb", "create", "medium", "app.modules.kb.service", "add_document", DocumentCreate, ("kb_id",)),
        _m("kb.document.update", "编辑文档及重建索引", "kb.knowledge", "kb", "update", "medium", "app.modules.kb.service", "update_document", DocumentUpdate, ("doc_id",)),
        _m("kb.document.delete", "删除知识文档", "kb.knowledge", "kb", "delete", "high", "app.modules.kb.service", "delete_document", ids=("doc_id",)),
        _m("finance.voucher.create", "创建财务草稿凭证", "finance.vouchers", "finance", "create", "high", "app.modules.finance.service", "create_voucher", VoucherCreate),
        _m("finance.voucher.update", "编辑财务草稿凭证", "finance.vouchers", "finance", "update", "high", "app.modules.finance.service", "update_voucher", VoucherCreate, ("voucher_id",)),
        _m("finance.voucher.delete", "删除财务草稿凭证", "finance.vouchers", "finance", "delete", "high", "app.modules.finance.service", "delete_voucher", ids=("voucher_id",)),
        _m("finance.account.update", "编辑或停用会计科目", "finance.settings", "finance", "update", "high", "app.modules.finance.service", "update_account", AccountUpdate, ("account_id",)),
        _m("finance.cash_account.update", "编辑或停用资金账户", "finance.cash", "finance", "update", "high", "app.modules.finance.service", "update_cash_account", CashAccountUpdate, ("cash_account_id",)),
        _m("people.employee.create", "创建员工档案", "people.employees", "people", "create", "high", "app.modules.people.service", "create_employee", EmployeeCreate),
        _m("people.employee.update", "编辑员工档案", "people.employees", "people", "update", "high", "app.modules.people.service", "update_employee", EmployeeUpdate, ("employee_id",)),
        _m("data.table.create", "创建数据表", "data.schema", "datatable", "create", "high", "app.modules.datatable.service", "create_table", TableCreate),
        _m("data.table.update", "编辑数据表结构", "data.schema", "datatable", "update", "high", "app.modules.datatable.service", "update_table", TableUpdate, ("table_id",)),
        _m("data.table.delete", "删除数据表及记录", "data.schema", "datatable", "delete", "high", "app.modules.datatable.service", "delete_table", ids=("table_id",)),
        _m("data.record.create", "创建数据记录", "data.records", "datatable", "create", "medium", "app.modules.datatable.service", "add_record", RecordCreate, ("table_id",)),
        _m("data.record.update", "编辑数据记录", "data.records", "datatable", "update", "medium", "app.modules.datatable.service", "update_record", RecordUpdate, ("table_id", "record_id")),
        _m("data.record.delete", "删除数据记录", "data.records", "datatable", "delete", "high", "app.modules.datatable.service", "delete_record", ids=("table_id", "record_id")),
        _m("iam.user.update", "编辑用户资料或启停账号", "iam.users", "iam", "update", "high", "app.modules.agent.governance_mutations", "user_update", ids=("user_id",), kwargs=True),
        _m("iam.role.create", "创建自定义角色", "iam.roles", "iam", "create", "high", "app.modules.agent.governance_mutations", "role_create", kwargs=True),
        _m("iam.role.update", "编辑角色权限矩阵", "iam.roles", "iam", "update", "high", "app.modules.agent.governance_mutations", "role_update", ids=("role_id",), kwargs=True),
        _m("iam.role.delete", "删除未绑定自定义角色", "iam.roles", "iam", "delete", "high", "app.modules.agent.governance_mutations", "role_delete", ids=("role_id",)),
        _m("iam.role.assign", "为用户分配角色", "iam.roles", "iam", "create", "high", "app.modules.agent.governance_mutations", "role_assign", ids=("user_id",), kwargs=True),
        _m("iam.role.unassign", "移除用户角色绑定", "iam.roles", "iam", "delete", "high", "app.modules.agent.governance_mutations", "role_unassign", ids=("user_id", "assignment_id")),
        _m("iam.company.create", "创建公司", "iam.org", "iam", "create", "high", "app.modules.iam.org_service", "create_company", kwargs=True),
        _m("iam.company.update", "编辑或停用公司", "iam.org", "iam", "update", "high", "app.modules.iam.org_service", "update_company", ids=("company_id",), kwargs=True),
        _m("iam.company.delete", "删除空公司", "iam.org", "iam", "delete", "high", "app.modules.iam.org_service", "delete_company", ids=("company_id",)),
        _m("iam.department.create", "创建部门", "iam.org", "iam", "create", "high", "app.modules.iam.org_service", "create_department", kwargs=True),
        _m("iam.department.update", "编辑或停用部门", "iam.org", "iam", "update", "high", "app.modules.iam.org_service", "update_department", ids=("dept_id",), kwargs=True),
        _m("iam.department.delete", "删除空部门", "iam.org", "iam", "delete", "high", "app.modules.iam.org_service", "delete_department", ids=("dept_id",)),
        _m("iam.member.create", "添加部门成员", "iam.org", "iam", "create", "high", "app.modules.iam.org_service", "assign_member", kwargs=True),
        _m("iam.member.delete", "移除部门任职", "iam.org", "iam", "delete", "high", "app.modules.iam.org_service", "remove_membership", ids=("membership_id",)),
        _m("ai.model.create", "注册 AI 模型", "ai.models", "ai", "create", "high", "app.modules.agent.governance_mutations", "ai_model_create", kwargs=True),
        _m("ai.model.update", "编辑 AI 模型能力和状态", "ai.models", "ai", "update", "high", "app.modules.agent.governance_mutations", "ai_model_update", ids=("model_pk",), kwargs=True),
        _m("ai.model.delete", "删除 AI 模型", "ai.models", "ai", "delete", "high", "app.modules.agent.governance_mutations", "ai_model_delete", ids=("model_pk",)),
        _m("ai.quota.create", "创建 AI 配额", "ai.quota", "ai", "create", "high", "app.modules.agent.governance_mutations", "ai_quota_create", kwargs=True),
        _m("ai.quota.update", "编辑 AI 配额", "ai.quota", "ai", "update", "high", "app.modules.agent.governance_mutations", "ai_quota_update", ids=("quota_id",), kwargs=True),
        _m("ai.quota.delete", "删除 AI 配额", "ai.quota", "ai", "delete", "high", "app.modules.agent.governance_mutations", "ai_quota_delete", ids=("quota_id",)),
        _m("chat.group.create", "创建群聊", "chat.use", "chat", "create", "medium", "app.modules.chat.service", "create_group", GroupCreate),
        _m("chat.group.update", "编辑群聊资料", "chat.use", "chat", "update", "medium", "app.modules.chat.service", "update_group", GroupUpdate, ("conv_id",)),
        _m("chat.member.create", "添加群成员", "chat.use", "chat", "create", "medium", "app.modules.chat.service", "add_members", ids=("conv_id",), kwargs=True),
        _m("chat.member.delete", "移除群成员或退出群聊", "chat.use", "chat", "delete", "high", "app.modules.chat.service", "remove_member", ids=("conv_id", "user_id")),
        _m("chat.conversation.hide", "从本人清单隐藏会话", "chat.use", "chat", "delete", "high", "app.modules.chat.service", "hide_conversation", ids=("conv_id",)),
        _m("chat.conversation.pin", "在本人会话列表置顶或取消置顶", "chat.use", "chat", "update", "medium", "app.modules.chat.service", "set_pinned", ids=("conv_id",), kwargs=True),
        _m("chat.message.update", "编辑本人消息", "chat.use", "chat", "update", "medium", "app.modules.chat.service", "edit_message", MessageUpdate, ("message_id",)),
        _m("chat.message.delete", "撤回消息", "chat.use", "chat", "delete", "high", "app.modules.chat.service", "recall_message", ids=("message_id",)),
        _m("workflow.definition.create", "创建流程模板", "workflow.design", "workflow", "create", "high", "app.modules.workflow.service", "create_definition", DefinitionCreate),
        _m("workflow.definition.update", "编辑、发布或归档流程模板", "workflow.design", "workflow", "update", "high", "app.modules.workflow.service", "update_definition", DefinitionUpdate, ("definition_id",)),
        _m("workflow.instance.create", "发起流程申请", "workflow.self", "workflow", "create", "high", "app.modules.workflow.service", "start_instance", InstanceStart),
        _m("workflow.task.update", "办理流程待办", "workflow.self", "workflow", "update", "high", "app.modules.workflow.service", "decide_task", TaskDecision, ("task_id",)),
        _m("workflow.instance.delete", "撤销流程申请", "workflow.self", "workflow", "delete", "high", "app.modules.workflow.service", "cancel_instance", ids=("instance_id",), kwargs=True),
        _m("meeting.create", "创建会议", "meeting.manage", "meeting", "create", "high", "app.modules.meeting.service", "create_meeting", MeetingCreate),
        _m("meeting.update", "编辑或取消会议", "meeting.manage", "meeting", "update", "high", "app.modules.meeting.service", "update_meeting", MeetingUpdate, ("meeting_id",)),
        _m("mail.account.sync", "同步个人邮件账号", "mail.personal", "mail", "update", "medium", "app.modules.mail.service", "sync_account", ids=("account_id",)),
        _m("mail.folder.create", "创建邮件文件夹", "mail.personal", "mail", "create", "medium", "app.modules.mail.service", "create_folder", FolderCreate, ("account_id",)),
        _m("mail.folder.update", "重命名或移动邮件文件夹", "mail.personal", "mail", "update", "medium", "app.modules.mail.service", "update_folder", FolderUpdate, ("folder_id",)),
        _m("mail.folder.delete", "删除空邮件文件夹", "mail.personal", "mail", "delete", "high", "app.modules.mail.service", "delete_folder", ids=("folder_id",)),
        _m("mail.message.mark", "标记邮件已读或星标", "mail.personal", "mail", "update", "medium", "app.modules.mail.service", "mark_message", MessageAction, ("message_id",)),
        _m("mail.message.move", "移动邮件到指定文件夹", "mail.personal", "mail", "update", "medium", "app.modules.mail.service", "move_message", ids=("message_id", "folder_id")),
        _m("mail.message.egress", "允许或禁止邮件提供给外部模型", "mail.personal", "mail", "update", "high", "app.modules.mail.service", "set_message_egress", ids=("message_id",), kwargs=True),
        _m("mail.message.delete", "删除邮件或移入已删除", "mail.personal", "mail", "delete", "high", "app.modules.mail.service", "delete_message", ids=("message_id",)),
        _m("mail.draft.create", "创建邮件草稿", "mail.personal", "mail", "create", "medium", "app.modules.mail.service", "create_draft", DraftCreate),
        _m("mail.draft.update", "编辑邮件草稿", "mail.personal", "mail", "update", "medium", "app.modules.mail.service", "update_draft", DraftUpdate, ("message_id",)),
        _m("mail.draft.send", "发送邮件草稿", "mail.personal", "mail", "create", "high", "app.modules.mail.service", "send_draft", ids=("message_id",)),
        _m("mail.rule.create", "创建自动邮件整理规则", "mail.personal", "mail", "create", "high", "app.modules.mail.service", "create_rule", RuleCreate),
        _m("mail.rule.update", "编辑自动邮件整理规则", "mail.personal", "mail", "update", "high", "app.modules.mail.service", "update_rule", RuleUpdate, ("rule_id",)),
        _m("mail.rule.delete", "删除自动邮件整理规则", "mail.personal", "mail", "delete", "high", "app.modules.mail.service", "delete_rule", ids=("rule_id",)),
        _m("mail.rule.apply", "对最近邮件执行自动整理规则", "mail.personal", "mail", "update", "high", "app.modules.mail.service", "apply_rules_now", ids=("account_id",)),
    ]


_CACHE: dict[str, MutationSpec] | None = None


def mutation_catalog() -> dict[str, MutationSpec]:
    global _CACHE
    if _CACHE is None:
        _CACHE = {item.action: item for item in _registry()}
    return _CACHE


def get_mutation(action: str) -> MutationSpec:
    spec = mutation_catalog().get(action)
    if spec is None:
        raise AppError("mutation_not_allowed", "该数据变更未在 WorkSpace 受控工具目录中开放", 422)
    return spec


def mutation_manifest() -> list[dict]:
    kwargs_docs: dict[str, dict[str, str]] = {
        "profile.contact.create": {"name": "string", "phone": "string", "relationship": "string", "is_primary": "boolean"},
        "profile.contact.update": {"contact_id": "string", "name": "string", "phone": "string", "relationship": "string", "is_primary": "boolean"},
        "iam.user.update": {"user_id": "string", "display_name": "string", "email": "string", "job_title": "string", "is_active": "boolean"},
        "iam.role.create": {"code": "string", "name": "string", "description": "string", "levels": "object"},
        "iam.role.update": {"role_id": "string", "code": "string", "name": "string", "description": "string", "levels": "object"},
        "iam.role.assign": {"user_id": "string", "role_code": "string", "scope_type": "string", "scope_id": "string"},
        "iam.company.create": {"name": "string", "code": "string"},
        "iam.company.update": {"company_id": "string", "name": "string", "code": "string", "is_active": "boolean"},
        "iam.department.create": {"company_id": "string", "name": "string", "parent_id": "string", "sort_order": "integer"},
        "iam.department.update": {"dept_id": "string", "name": "string", "parent_id": "string", "sort_order": "integer", "is_active": "boolean"},
        "iam.member.create": {"company_id": "string", "department_id": "string", "user_id": "string", "is_primary": "boolean"},
        "ai.model.create": {"provider_id": "string", "model_id": "string", "display_name": "string", "capability": "string", "context_window": "integer", "input_price": "number", "output_price": "number", "enabled": "boolean", "is_default": "boolean", "supports_vision": "boolean"},
        "ai.model.update": {"model_pk": "string", "provider_id": "string", "model_id": "string", "display_name": "string", "capability": "string", "context_window": "integer", "input_price": "number", "output_price": "number", "enabled": "boolean", "is_default": "boolean", "supports_vision": "boolean"},
        "ai.quota.create": {"subject_type": "string", "subject_id": "string", "period": "string", "token_limit": "integer", "cost_limit": "number", "warn_ratio": "number", "on_exceed": "string", "enabled": "boolean"},
        "ai.quota.update": {"quota_id": "string", "subject_type": "string", "subject_id": "string", "period": "string", "token_limit": "integer", "cost_limit": "number", "warn_ratio": "number", "on_exceed": "string", "enabled": "boolean"},
        "chat.member.create": {"conv_id": "string", "user_ids": "array"},
        "chat.conversation.pin": {"conv_id": "string", "pinned": "boolean"},
        "workflow.instance.delete": {"instance_id": "string", "reason": "string"},
        "mail.message.move": {"message_id": "string", "folder_id": "string"},
        "mail.message.egress": {"message_id": "string", "allow": "boolean"},
    }
    items = []
    for item in mutation_catalog().values():
        schema = item.schema.model_json_schema() if item.schema else {"type": "object", "properties": {name: {"type": kind} for name, kind in kwargs_docs.get(item.action, {}).items()}}
        items.append({
            "action": item.action, "title": item.title, "permission": item.permission,
            "module": item.module, "operation": item.operation, "risk": item.risk,
            "id_fields": list(item.id_fields), "payload_schema": schema,
        })
    return items


WORKSPACE_MUTATE_TOOL = ToolSpec(
    name="workspace_mutate", title="变更企业业务数据",
    description=(
        "在当前用户权限和会话授权范围内新增、编辑或删除企业业务数据。action 必须来自 workspace_mutation_catalog，"
        "payload 是该动作的真实业务字段。高风险和删除操作必须等待用户在当前会话中逐条确认。"
    ),
    permission="agent.chat", approval="approve", risk="high", module="workspace", operation="mutate",
    parameters={
        "type": "object",
        "properties": {
            "action": {"type": "string", "description": "受控动作，例如 profile.contact.create、crm.customer.update"},
            "payload": {"type": "object", "description": "动作对应的业务字段和记录 ID"},
        },
        "required": ["action", "payload"],
    },
)
