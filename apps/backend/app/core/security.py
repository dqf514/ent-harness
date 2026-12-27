from __future__ import annotations

from datetime import datetime, timedelta, timezone

import jwt
from pwdlib import PasswordHash

from app.core.config import settings

_password_hash = PasswordHash.recommended()


def hash_password(password: str) -> str:
    return _password_hash.hash(password)


def verify_password(password: str, hashed: str) -> bool:
    try:
        return _password_hash.verify(password, hashed)
    except Exception:
        return False


MCP_TOKEN_AUDIENCE = "dsh-mcp"
FILE_TOKEN_AUDIENCE = "ent-file"


def create_file_token(user_id: str, minutes: int = 120, session_version: int = 0) -> str:
    """短时效文件令牌：用于 <img>/<a> 直链（无法携带 Authorization 头）。"""
    now = datetime.now(timezone.utc)
    payload = {
        "sub": user_id,
        "aud": FILE_TOKEN_AUDIENCE,
        "typ": "file",
        "iat": now,
        "exp": now + timedelta(minutes=minutes),
        "sv": session_version,
    }
    return jwt.encode(payload, settings.secret_key, algorithm="HS256")


def create_mcp_token(user_id: str, ttl_minutes: int | None = None, session_version: int = 0) -> str:
    """dsh MCP 专用短时效令牌：仅允许访问 /api/v1/mcp。"""
    now = datetime.now(timezone.utc)
    minutes = ttl_minutes or settings.dsh_mcp_token_expire_minutes
    payload = {
        "sub": user_id,
        "aud": MCP_TOKEN_AUDIENCE,
        "typ": "mcp",
        "iat": now,
        "exp": now + timedelta(minutes=minutes),
        "sv": session_version,
    }
    return jwt.encode(payload, settings.secret_key, algorithm="HS256")


def create_service_token(user_id: str, *, days: int = 30, purpose: str = "dsh-gateway", session_version: int = 0) -> str:
    """进程级服务令牌（供 dsh 访问平台 AI 网关等内部用途；不落库、仅进程环境变量传递）。"""
    now = datetime.now(timezone.utc)
    payload = {
        "sub": user_id,
        "aud": "ent-api",
        "typ": purpose,
        "iat": now,
        "exp": now + timedelta(days=days),
        "sv": session_version,
    }
    return jwt.encode(payload, settings.secret_key, algorithm="HS256")


def create_access_token(user_id: str, *, audience: str = "ent-api", ttl_minutes: int | None = None, session_version: int = 0) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": user_id,
        "aud": audience,
        "iat": now,
        "exp": now + timedelta(minutes=ttl_minutes or settings.access_token_ttl_minutes),
        "sv": session_version,
    }
    return jwt.encode(payload, settings.secret_key, algorithm="HS256")


def decode_access_token(token: str, *, audience: str = "ent-api") -> dict:
    return jwt.decode(token, settings.secret_key, algorithms=["HS256"], audience=audience)
