from app.core.registry import ModuleSpec, PermissionDef
from app.modules.iam import models  # noqa: F401 — 确保模型注册
from app.modules.iam.client_router import router as client_router
from app.modules.iam.org_router import router as org_router
from app.modules.iam.profile_router import router as profile_router
from app.modules.iam.router import router

router.include_router(org_router)
router.include_router(profile_router)
router.include_router(client_router)

MODULE = ModuleSpec(
    name="iam",
    title="账号与权限",
    description="用户、组织、角色、权限矩阵与对象 ACL",
    icon="shield-check",
    order=10,
    router=router,
    permissions=(
        PermissionDef("iam.users", "用户管理"),
        PermissionDef("iam.roles", "角色与权限矩阵"),
        PermissionDef("iam.org", "组织架构"),
        PermissionDef("iam.acl", "对象级授权"),
    ),
)
