from app.core.registry import ModuleSpec, PermissionDef
from app.modules.platform import models  # noqa: F401 — 注册审计模型
from app.modules.platform.audit_router import router as audit_router
from app.modules.platform.router import TOOLS, router
from app.modules.platform.setup_router import router as setup_router
from app.modules.platform.site_router import router as site_router

router.include_router(setup_router)
router.include_router(site_router)
router.include_router(audit_router)

MODULE = ModuleSpec(
    name="platform",
    title="平台",
    description="元信息、实时通道、系统设置与审计",
    icon="settings",
    order=1,
    router=router,
    permissions=(
        PermissionDef("platform.settings", "系统设置"),
        PermissionDef("platform.audit", "审计日志"),
    ),
    tools=TOOLS,
)
