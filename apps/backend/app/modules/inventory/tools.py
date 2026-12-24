from __future__ import annotations

from app.core.actor import Actor
from app.core.db import session_scope
from app.core.tools import ToolSpec
from app.modules.inventory import service


async def _materials(actor: Actor, args: dict) -> dict:
    async with session_scope() as db:
        return await service.list_materials(db, actor, q=str(args.get("query") or ""))


async def _partners(actor: Actor, _args: dict) -> dict:
    async with session_scope() as db:
        return await service.list_partners(db, actor)


async def _contracts(actor: Actor, _args: dict) -> dict:
    async with session_scope() as db:
        return await service.list_contracts(db, actor)


TOOLS = (
    ToolSpec(
        name="inventory_list_materials",
        title="查询物料",
        description="按关键词查询物料及库存数量。",
        permission="inventory.materials",
        approval="auto",
        risk="low",
        parameters={"type": "object", "properties": {"query": {"type": "string"}}},
        handler=_materials,
    ),
    ToolSpec(
        name="inventory_list_partners",
        title="查询往来单位",
        description="列出供应商与客户往来单位。",
        permission="inventory.partners",
        approval="auto",
        risk="low",
        handler=_partners,
    ),
    ToolSpec(
        name="inventory_list_contracts",
        title="查询合同",
        description="列出合同及金额、状态。",
        permission="inventory.contracts",
        approval="auto",
        risk="low",
        handler=_contracts,
    ),
)
