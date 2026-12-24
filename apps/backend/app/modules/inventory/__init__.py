from app.core.registry import ModuleSpec, PermissionDef
from app.modules.inventory import models  # noqa: F401 — 确保模型注册
from app.modules.inventory.router import router
from app.modules.inventory.tools import TOOLS

MODULE = ModuleSpec(
    name="inventory",
    title="物料",
    description="物料档案与库存、往来单位、合同",
    icon="package",
    order=40,
    router=router,
    permissions=(
        PermissionDef("inventory.materials", "物料"),
        PermissionDef("inventory.partners", "往来单位"),
        PermissionDef("inventory.contracts", "合同"),
    ),
    tools=TOOLS,
)
