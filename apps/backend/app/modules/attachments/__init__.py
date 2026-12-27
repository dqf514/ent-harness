from app.core.registry import ModuleSpec
from app.modules.attachments.router import router

MODULE = ModuleSpec(
    name="attachments",
    title="业务附件",
    description="多附件上传、原件访问、正文解析、权限分级与 AI 检索",
    icon="paperclip",
    order=6,
    router=router,
)
