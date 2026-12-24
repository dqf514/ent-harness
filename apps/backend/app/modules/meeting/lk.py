from __future__ import annotations

import json
from datetime import timedelta

import jwt
from starlette.concurrency import run_in_threadpool

from app.core.config import settings


class LiveKitNotConfigured(Exception):
    pass


def issue_token(
    *,
    identity: str,
    name: str,
    room: str,
    role: str,
    meeting_code: str,
) -> str:
    """签发 LiveKit 参会令牌；未配置 LiveKit 时抛出 LiveKitNotConfigured。"""
    if not settings.livekit_api_key or not settings.livekit_api_secret:
        raise LiveKitNotConfigured("尚未配置 LiveKit（LIVEKIT_API_KEY / LIVEKIT_API_SECRET）")
    try:
        from livekit import api as lkapi
    except ImportError as exc:  # pragma: no cover
        raise LiveKitNotConfigured("未安装 livekit-api") from exc

    token = lkapi.AccessToken(settings.livekit_api_key, settings.livekit_api_secret)
    token.with_ttl(timedelta(hours=settings.meeting_token_ttl_hours))
    token.with_identity(identity).with_name(name)
    token.with_metadata(
        json.dumps({"meeting_code": meeting_code, "role": role}, ensure_ascii=False)
    )
    token.with_attributes({"meeting_code": meeting_code, "role": role})
    token.with_grants(
        lkapi.VideoGrants(
            room_join=True,
            room=room,
            can_publish=True,
            can_subscribe=True,
            can_publish_data=role == "host",
            can_update_own_metadata=True,
            room_admin=role == "host",
        )
    )
    return token.to_jwt()


async def issue_token_async(**kwargs) -> str:
    return await run_in_threadpool(lambda: issue_token(**kwargs))


def verify_jwt(token: str) -> dict:
    """仅供 LiveKit webhook 验签使用（HS256，api_secret）。"""
    return jwt.decode(token, settings.livekit_api_secret, algorithms=["HS256"])
