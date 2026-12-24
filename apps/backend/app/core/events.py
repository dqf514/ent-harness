from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable


@dataclass(frozen=True)
class DomainEvent:
    name: str
    payload: dict[str, Any] = field(default_factory=dict)


Handler = Callable[[DomainEvent], Awaitable[None]]


class EventBus:
    """进程内领域事件总线。

    模块之间用事件解耦（例如 `workflow.instance.completed` 触发 CRM 写跟进）。
    单体内同步分发即可；后续若拆服务，在发布点加 outbox 即可，订阅方接口不变。
    """

    def __init__(self) -> None:
        self._handlers: dict[str, list[Handler]] = {}

    def subscribe(self, name: str, handler: Handler) -> None:
        self._handlers.setdefault(name, []).append(handler)

    async def publish(self, name: str, payload: dict[str, Any] | None = None) -> None:
        event = DomainEvent(name=name, payload=payload or {})
        for handler in list(self._handlers.get(name, [])):
            try:
                await handler(event)
            except Exception:  # noqa: BLE001 — 事件订阅方失败不得阻塞发布方
                import logging

                logging.getLogger("ent.events").exception("事件处理器失败: %s", name)


bus = EventBus()
