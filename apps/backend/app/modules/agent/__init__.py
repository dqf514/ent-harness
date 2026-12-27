from app.core.registry import ModuleSpec, PermissionDef
from app.modules.agent import models  # noqa: F401 — 确保模型注册
from app.modules.agent.conversation_router import router as conversation_router
from app.modules.agent.router import router

router.include_router(conversation_router)
from app.modules.agent.tools import TOOLS

MODULE = ModuleSpec(
    name="agent",
    title="AI 助手",
    description="智能体 运行时桥接、统一 MCP、审批、会话与个人记忆",
    icon="sparkles",
    order=95,
    router=router,
    permissions=(
        PermissionDef("agent.chat", "与 AI 助手对话"),
        PermissionDef("agent.tools", "管理 Agent 工具"),
        PermissionDef("agent.approve", "审批 Agent 写操作"),
    ),
    tools=TOOLS,
)
