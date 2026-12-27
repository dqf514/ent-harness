from __future__ import annotations

from app.core.actor import Actor
from app.core.db import session_scope
from app.core.tools import ToolSpec
from app.modules.reports import service


async def _report(actor: Actor, _args: dict) -> dict:
    async with session_scope() as db:
        return await service.executive_report(db, actor)


async def _brief(actor: Actor, _args: dict) -> dict:
    async with session_scope() as db:
        report = await service.executive_report(db, actor)
        return {"text": service.management_brief(report), "report": report}


TOOLS = (
    ToolSpec(name="reports_executive", title="企业经营报告", description="获取销售、应收、资金、人事、流程与风险的聚合经营报告。", permission="reports.executive", approval="auto", risk="low", handler=_report),
    ToolSpec(name="reports_management_brief", title="生成管理简报素材", description="基于真实业务数据生成管理简报文字与风险清单，供 AI 继续分析。", permission="reports.executive", approval="auto", risk="low", handler=_brief),
)
