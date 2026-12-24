from __future__ import annotations

from app.core.actor import Actor
from app.core.db import session_scope
from app.core.tools import ToolSpec
from app.modules.crm import service
from app.modules.crm.schemas import TaskCreate


async def _search(actor: Actor, args: dict) -> dict:
    async with session_scope() as db:
        return await service.list_customers(
            db, actor, q=str(args.get("query") or ""), limit=int(args.get("limit") or 10)
        )


async def _get(actor: Actor, args: dict) -> dict:
    async with session_scope() as db:
        return await service.get_customer(db, actor, str(args.get("customer_id") or ""))


async def _create_task(actor: Actor, args: dict) -> dict:
    async with session_scope() as db:
        return await service.create_task(
            db,
            actor,
            TaskCreate(
                title=str(args.get("title") or ""),
                description=str(args.get("description") or ""),
                due_date=str(args.get("due_date") or ""),
                customer_id=args.get("customer_id"),
                assignee_id=args.get("assignee_id"),
            ),
        )


async def _customer_360(actor: Actor, args: dict) -> dict:
    async with session_scope() as db:
        return await service.customer_360(db, actor, str(args.get("customer_id") or ""))


TOOLS = (
    ToolSpec(
        name="crm_search_customers",
        title="搜索客户",
        description="按名称、联系人、电话模糊搜索客户，返回客户列表。",
        permission="crm.customer",
        approval="auto",
        risk="low",
        parameters={
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "搜索关键词"},
                "limit": {"type": "integer", "default": 10},
            },
            "required": ["query"],
        },
        handler=_search,
    ),
    ToolSpec(
        name="crm_get_customer",
        title="查看客户详情",
        description="读取客户资料、跟进记录、商机与任务。",
        permission="crm.customer",
        approval="auto",
        risk="low",
        parameters={
            "type": "object",
            "properties": {"customer_id": {"type": "string"}},
            "required": ["customer_id"],
        },
        handler=_get,
    ),
    ToolSpec(
        name="crm_customer_360",
        title="客户 360",
        description="聚合客户资料、跟进、商机、任务与关联流程实例。",
        permission="crm.customer",
        approval="auto",
        risk="low",
        parameters={
            "type": "object",
            "properties": {"customer_id": {"type": "string"}},
            "required": ["customer_id"],
        },
        handler=_customer_360,
    ),
    ToolSpec(
        name="crm_create_task",
        title="创建客户任务",
        description="为客户创建跟进任务（需审批后生效）。",
        permission="crm.task",
        approval="approve",
        risk="medium",
        parameters={
            "type": "object",
            "properties": {
                "title": {"type": "string"},
                "description": {"type": "string"},
                "due_date": {"type": "string"},
                "customer_id": {"type": "string"},
                "assignee_id": {"type": "string"},
            },
            "required": ["title"],
        },
        handler=_create_task,
    ),
)
