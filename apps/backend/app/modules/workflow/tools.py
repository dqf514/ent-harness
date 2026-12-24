from __future__ import annotations

from app.core.actor import Actor
from app.core.db import session_scope
from app.core.tools import ToolSpec
from app.modules.workflow import service
from app.modules.workflow.schemas import DefinitionCreate, InstanceStart, TaskDecision


async def _list_definitions(actor: Actor, _args: dict) -> dict:
    async with session_scope() as db:
        return await service.list_definitions(db, actor)


async def _start(actor: Actor, args: dict) -> dict:
    async with session_scope() as db:
        return await service.start_instance(
            db,
            actor,
            InstanceStart(
                definition_id=str(args.get("definition_id") or ""),
                title=str(args.get("title") or ""),
                form_data=args.get("form_data") or {},
            ),
        )


async def _todo(actor: Actor, _args: dict) -> dict:
    async with session_scope() as db:
        return await service.list_tasks(db, actor, status="pending")


async def _get_instance(actor: Actor, args: dict) -> dict:
    async with session_scope() as db:
        return await service.get_instance(db, actor, str(args.get("instance_id") or ""))


async def _decide(actor: Actor, args: dict) -> dict:
    async with session_scope() as db:
        return await service.decide_task(
            db,
            actor,
            str(args.get("task_id") or ""),
            TaskDecision(approve=bool(args.get("approve", True)), comment=str(args.get("comment") or "")),
        )


TOOLS = (
    ToolSpec(
        name="workflow_list_definitions",
        title="列出流程模板",
        description="列出可用的流程模板（审批流程）。",
        permission="workflow.self",
        approval="auto",
        risk="low",
        handler=_list_definitions,
    ),
    ToolSpec(
        name="workflow_start_instance",
        title="发起流程申请",
        description="按流程模板发起一条申请（需审批后生效）。",
        permission="workflow.self",
        approval="approve",
        risk="medium",
        parameters={
            "type": "object",
            "properties": {
                "definition_id": {"type": "string"},
                "title": {"type": "string"},
                "form_data": {"type": "object"},
            },
            "required": ["definition_id", "title"],
        },
        handler=_start,
    ),
    ToolSpec(
        name="workflow_my_todo",
        title="我的待办审批",
        description="列出当前用户待处理的审批任务。",
        permission="workflow.self",
        approval="auto",
        risk="low",
        handler=_todo,
    ),
    ToolSpec(
        name="workflow_get_instance",
        title="查看流程详情",
        description="查看流程实例的表单、任务与时间线。",
        permission="workflow.self",
        approval="auto",
        risk="low",
        parameters={
            "type": "object",
            "properties": {"instance_id": {"type": "string"}},
            "required": ["instance_id"],
        },
        handler=_get_instance,
    ),
    ToolSpec(
        name="workflow_decide_task",
        title="审批流程任务",
        description="通过或驳回一条待办审批（高敏感，需审批后生效）。",
        permission="workflow.self",
        approval="approve",
        risk="high",
        parameters={
            "type": "object",
            "properties": {
                "task_id": {"type": "string"},
                "approve": {"type": "boolean"},
                "comment": {"type": "string"},
            },
            "required": ["task_id", "approve"],
        },
        handler=_decide,
    ),
)
