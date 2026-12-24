from app.core.registry import ModuleSpec, PermissionDef
from app.modules.datatable import models  # noqa: F401 — 确保模型注册
from app.modules.datatable.router import router

MODULE = ModuleSpec(
    name="datatable",
    title="数据表",
    description="零代码数据表：自定义字段与记录",
    icon="table",
    order=42,
    router=router,
    permissions=(
        PermissionDef("data.records", "业务数据"),
        PermissionDef("data.schema", "数据表结构"),
    ),
)
