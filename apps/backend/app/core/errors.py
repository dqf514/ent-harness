from typing import Any


class AppError(Exception):
    """业务错误：统一由 main 的异常处理器序列化为 {code, message, detail}。"""

    def __init__(self, code: str, message: str, status_code: int = 400, detail: Any = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.detail = detail


class Forbidden(AppError):
    def __init__(self, permission: str = ""):
        message = f"无权执行该操作（{permission}）" if permission else "无权执行该操作"
        super().__init__("forbidden", message, 403, {"permission": permission})
