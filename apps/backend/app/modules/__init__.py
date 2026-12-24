"""模块清单：新增业务域时在这里登记一行。顺序即加载顺序。"""

from app.modules.agent import MODULE as AGENT
from app.modules.ai import MODULE as AI
from app.modules.chat import MODULE as CHAT
from app.modules.crm import MODULE as CRM
from app.modules.datatable import MODULE as DATATABLE
from app.modules.finance import MODULE as FINANCE
from app.modules.iam import MODULE as IAM
from app.modules.inventory import MODULE as INVENTORY
from app.modules.kb import MODULE as KB
from app.modules.meeting import MODULE as MEETING
from app.modules.platform import MODULE as PLATFORM
from app.modules.workflow import MODULE as WORKFLOW


def get_modules():
    return [PLATFORM, IAM, CHAT, WORKFLOW, FINANCE, CRM, KB, INVENTORY, DATATABLE, MEETING, AI, AGENT]


__all__ = [
    "get_modules",
    "agent",
    "ai",
    "chat",
    "crm",
    "datatable",
    "finance",
    "iam",
    "inventory",
    "kb",
    "meeting",
    "platform",
    "workflow",
]
