from app.core.registry import ModuleSpec, PermissionDef
from app.modules.sales import models  # noqa: F401
from app.modules.sales.router import router
from app.modules.sales.tools import TOOLS

MODULE = ModuleSpec(
    name="sales",
    title="销售经营",
    description="销售合同、执行里程碑、开票、收款核销与应收管理",
    icon="briefcase",
    order=22,
    router=router,
    permissions=(
        PermissionDef("sales.contracts", "销售合同与执行"),
        PermissionDef("sales.invoices", "销售发票"),
        PermissionDef("sales.receipts", "销售收款与核销"),
    ),
    tools=TOOLS,
)
