from __future__ import annotations

from app.core.actor import Actor
from app.core.db import session_scope
from app.core.tools import ToolSpec
from app.modules.people import service
from app.modules.people.schemas import EmployeeOffboard


async def _employees(actor: Actor, args: dict) -> dict:
    async with session_scope() as db:
        return await service.list_employees(db, actor, q=str(args.get("q") or ""), status=str(args.get("status") or ""))


async def _stats(actor: Actor, _args: dict) -> dict:
    async with session_scope() as db:
        return await service.people_stats(db, actor)


async def _offboard(actor: Actor, args: dict) -> dict:
    async with session_scope() as db:
        return await service.offboard_employee(db, actor, str(args.get("employee_id") or ""), EmployeeOffboard(
            effective_date=str(args.get("effective_date") or ""), reason=str(args.get("reason") or ""),
        ))


TOOLS = (
    ToolSpec(name="people_list_employees", title="查询员工档案", description="按姓名、编号、岗位或在离职状态查询员工。", permission="people.employees", approval="auto", risk="low", parameters={"type": "object", "properties": {"q": {"type": "string"}, "status": {"type": "string"}}}, handler=_employees),
    ToolSpec(name="people_stats", title="人事概览", description="查询在职、试用期、本月离职和合同到期人数。", permission="people.employees", approval="auto", risk="low", handler=_stats),
    ToolSpec(name="people_offboard_employee", title="办理员工离职", description="停用员工账号、吊销令牌并终止有效合同（高敏感，需审批）。", permission="people.offboard", approval="approve", risk="high", parameters={"type": "object", "properties": {"employee_id": {"type": "string"}, "effective_date": {"type": "string"}, "reason": {"type": "string"}}, "required": ["employee_id", "effective_date", "reason"]}, handler=_offboard),
)
