from app.core.registry import ModuleSpec, PermissionDef
from app.modules.reports.router import router
from app.modules.reports.tools import TOOLS

MODULE = ModuleSpec(
    name="reports",
    title="经营报告",
    description="企业经营、销售、资金、组织、流程与风险聚合报告",
    icon="chart",
    order=16,
    router=router,
    permissions=(PermissionDef("reports.executive", "企业经营报告"),),
    tools=TOOLS,
)
