from app.core.registry import ModuleSpec, PermissionDef
from app.modules.ai import models  # noqa: F401 — 确保模型注册
from app.modules.ai.router import router

MODULE = ModuleSpec(
    name="ai",
    title="AI 管理",
    description="模型注册、统一网关、配额与用量计量",
    icon="brain-circuit",
    order=90,
    router=router,
    permissions=(
        PermissionDef("ai.gateway", "调用 AI 网关"),
        PermissionDef("ai.models", "模型管理"),
        PermissionDef("ai.providers", "供应商与密钥"),
        PermissionDef("ai.quota", "配额与限额"),
        PermissionDef("ai.usage", "用量与监控"),
    ),
)
