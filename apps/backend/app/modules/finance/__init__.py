from app.core.registry import ModuleSpec, PermissionDef
from app.modules.finance import models  # noqa: F401 — 确保模型注册
from app.modules.finance.router import router
from app.modules.finance.tools import TOOLS

MODULE = ModuleSpec(
    name="finance",
    title="财务",
    description="会计科目、记账凭证、过账与试算平衡报表",
    icon="wallet",
    order=25,
    router=router,
    permissions=(
        PermissionDef("finance.vouchers", "记账凭证"),
        PermissionDef("finance.review", "凭证审核"),
        PermissionDef("finance.post", "凭证过账"),
        PermissionDef("finance.reports", "财务报表"),
        PermissionDef("finance.settings", "财务设置"),
        PermissionDef("finance.period", "会计期间与结账"),
        PermissionDef("finance.cash", "出纳与资金账户"),
    ),
    tools=TOOLS,
)
