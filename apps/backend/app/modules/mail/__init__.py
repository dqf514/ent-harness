from app.core.registry import ModuleSpec, PermissionDef
from app.modules.mail import models  # noqa: F401 — 注册个人邮件模型
from app.modules.mail.router import router
from app.modules.mail.tools import TOOLS

MODULE = ModuleSpec(
    name="mail",
    title="个人邮件",
    description="IMAP、POP3、Exchange、个人文件夹、自动整理与 DSH 邮件处理",
    icon="inbox",
    order=16,
    router=router,
    permissions=(PermissionDef("mail.personal", "个人邮件账号、邮件与自动规则"),),
    tools=TOOLS,
)
