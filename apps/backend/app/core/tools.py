from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable

from app.core.actor import Actor


@dataclass(frozen=True)
class ToolSpec:
    """Agent 工具定义。模块在 `tools.py` 中声明，由注册表汇总。

    - `permission`: 调用该工具所需的权限 key（执行前检查 `actor.can(...)`）
    - `approval`: "auto" 直接执行；"approve" 只创建审批单，审批通过后执行
    - `risk`: low / medium / high，用于管理端展示与默认策略
    - `handler(actor, args)` 接收已校验的参数，返回可 JSON 序列化的结果
    """

    name: str
    title: str
    description: str
    permission: str
    approval: str = "auto"
    risk: str = "low"
    module: str = ""
    operation: str = "read"
    parameters: dict[str, Any] = field(default_factory=dict)
    handler: Callable[[Actor, dict], Awaitable[Any]] | None = None

    def manifest(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "title": self.title,
            "description": self.description,
            "permission": self.permission,
            "approval": self.approval,
            "risk": self.risk,
            "module": self.module,
            "operation": self.operation,
            "parameters": self.parameters,
        }
