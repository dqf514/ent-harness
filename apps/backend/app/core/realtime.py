from __future__ import annotations

import logging
from collections import defaultdict

from fastapi import WebSocket

logger = logging.getLogger("ent.realtime")


class RealtimeHub:
    """进程内 WebSocket 连接表：按用户推送聊天/待办/Agent 事件。"""

    def __init__(self) -> None:
        self._connections: dict[str, set[WebSocket]] = defaultdict(set)

    def connect(self, user_id: str, ws: WebSocket) -> None:
        self._connections[user_id].add(ws)

    def disconnect(self, user_id: str, ws: WebSocket) -> None:
        conns = self._connections.get(user_id)
        if not conns:
            return
        conns.discard(ws)
        if not conns:
            self._connections.pop(user_id, None)

    async def send_to_user(self, user_id: str, payload: dict) -> None:
        for ws in list(self._connections.get(user_id, set())):
            try:
                await ws.send_json(payload)
            except Exception:  # noqa: BLE001 — 连接已断开/失效
                self.disconnect(user_id, ws)

    async def send_to_users(self, user_ids, payload: dict) -> None:
        for user_id in set(user_ids):
            await self.send_to_user(user_id, payload)


hub = RealtimeHub()
