from app.core.registry import ModuleSpec, PermissionDef
from app.modules.crm import models  # noqa: F401 — 确保模型注册
from app.modules.crm.router import router
from app.modules.crm.tools import TOOLS

MODULE = ModuleSpec(
    name="crm",
    title="CRM",
    description="客户、跟进、商机、任务与客户统计",
    icon="users",
    order=30,
    router=router,
    permissions=(
        PermissionDef("crm.customer", "客户"),
        PermissionDef("crm.opportunity", "商机"),
        PermissionDef("crm.task", "任务"),
    ),
    tools=TOOLS,
)
