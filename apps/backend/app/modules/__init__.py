"""模块清单：新增业务域时在这里登记一行。顺序即加载顺序。"""

from app.modules.agent import MODULE as AGENT
from app.modules.attachments import MODULE as ATTACHMENTS
from app.modules.ai import MODULE as AI
from app.modules.chat import MODULE as CHAT
from app.modules.crm import MODULE as CRM
from app.modules.datatable import MODULE as DATATABLE
from app.modules.finance import MODULE as FINANCE
from app.modules.iam import MODULE as IAM
from app.modules.inventory import MODULE as INVENTORY
from app.modules.kb import MODULE as KB
from app.modules.mail import MODULE as MAIL
from app.modules.meeting import MODULE as MEETING
from app.modules.people import MODULE as PEOPLE
from app.modules.platform import MODULE as PLATFORM
from app.modules.reports import MODULE as REPORTS
from app.modules.sales import MODULE as SALES
from app.modules.workflow import MODULE as WORKFLOW


def get_modules():
    return [PLATFORM, IAM, CHAT, ATTACHMENTS, MAIL, WORKFLOW, REPORTS, PEOPLE, FINANCE, CRM, SALES, KB, INVENTORY, DATATABLE, MEETING, AI, AGENT]


__all__ = [
    "get_modules",
    "agent",
    "attachments",
    "ai",
    "chat",
    "crm",
    "datatable",
    "finance",
    "iam",
    "inventory",
    "kb",
    "mail",
    "meeting",
    "people",
    "platform",
    "reports",
    "sales",
    "workflow",
]
