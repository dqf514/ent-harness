from app.core.registry import ModuleSpec, PermissionDef
from app.modules.kb import models  # noqa: F401 — 确保模型注册
from app.modules.kb.router import router
from app.modules.kb.tools import TOOLS

MODULE = ModuleSpec(
    name="kb",
    title="知识库",
    description="知识库、文档切片、关键词检索与文档读取",
    icon="library",
    order=35,
    router=router,
    permissions=(PermissionDef("kb.knowledge", "知识库"),),
    tools=TOOLS,
)
