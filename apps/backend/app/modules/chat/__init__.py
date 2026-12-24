from app.core.registry import ModuleSpec, PermissionDef
from app.modules.chat import models  # noqa: F401 — 确保模型注册
from app.modules.chat.router import router

MODULE = ModuleSpec(
    name="chat",
    title="消息",
    description="单聊、群聊、消息收发与实时推送",
    icon="inbox",
    order=15,
    router=router,
    permissions=(PermissionDef("chat.use", "使用即时消息"),),
)
