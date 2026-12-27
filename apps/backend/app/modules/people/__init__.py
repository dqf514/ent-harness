from app.core.registry import ModuleSpec, PermissionDef
from app.modules.people import models  # noqa: F401
from app.modules.people.router import router
from app.modules.people.tools import TOOLS

MODULE = ModuleSpec(
    name="people",
    title="人事",
    description="员工档案、入转调离、劳动合同、试用期与账号权限联动",
    icon="users",
    order=18,
    router=router,
    permissions=(
        PermissionDef("people.employees", "员工档案与入转调"),
        PermissionDef("people.contracts", "劳动合同"),
        PermissionDef("people.offboard", "离职与账号停用"),
    ),
    tools=TOOLS,
)
