from app.core.registry import ModuleSpec, PermissionDef
from app.modules.workflow import models  # noqa: F401 — 确保模型注册
from app.modules.workflow.router import router
from app.modules.workflow.tools import TOOLS

MODULE = ModuleSpec(
    name="workflow",
    title="流程",
    description="流程定义、条件分支、或签/会签/依次审批、待办与时间线",
    icon="git-branch",
    order=20,
    router=router,
    permissions=(
        PermissionDef("workflow.self", "申请与待办"),
        PermissionDef("workflow.design", "流程设计"),
        PermissionDef("workflow.monitor", "流程监控"),
    ),
    tools=TOOLS,
)
