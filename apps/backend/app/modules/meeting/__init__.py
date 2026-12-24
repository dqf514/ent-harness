from app.core.registry import ModuleSpec, PermissionDef
from app.modules.meeting import models  # noqa: F401 — 确保模型注册
from app.modules.meeting.router import router
from app.modules.meeting.tools import TOOLS

MODULE = ModuleSpec(
    name="meeting",
    title="会议",
    description="视频会议控制面、LiveKit 接入、录制与 AI 纪要",
    icon="video",
    order=45,
    router=router,
    permissions=(
        PermissionDef("meeting.join", "参加会议"),
        PermissionDef("meeting.manage", "管理会议与录制"),
    ),
    tools=TOOLS,
)
