"""登录人机验证码（中等难度 SVG 图形验证码，答案只在服务端存哈希）。"""
from __future__ import annotations

import base64
import hashlib
import random
from datetime import timedelta

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.core.utils import utcnow
from app.modules.iam.models import LoginCaptcha

ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
PALETTE = ["#1e3a8a", "#0f766e", "#7c2d12", "#6d28d9", "#be123c", "#334155"]


def _hash_code(code: str) -> str:
    return hashlib.sha256(code.upper().encode("utf-8")).hexdigest()


def _svg_captcha(code: str) -> str:
    randomizer = random.SystemRandom()
    parts = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="180" height="52" viewBox="0 0 180 52" role="img" aria-label="验证码">',
        '<rect width="180" height="52" rx="8" fill="#f1f5f9"/>',
    ]
    for _ in range(7):
        parts.append(
            f'<line x1="{randomizer.randint(0, 180)}" y1="{randomizer.randint(0, 52)}" '
            f'x2="{randomizer.randint(0, 180)}" y2="{randomizer.randint(0, 52)}" '
            f'stroke="{randomizer.choice(PALETTE)}" stroke-opacity="0.28" stroke-width="{randomizer.choice([1, 1.5])}"/>'
        )
    for _ in range(28):
        parts.append(
            f'<circle cx="{randomizer.randint(3, 177)}" cy="{randomizer.randint(3, 49)}" r="{randomizer.choice([0.6, 0.8, 1])}" '
            f'fill="{randomizer.choice(PALETTE)}" fill-opacity="0.35"/>'
        )
    for index, char in enumerate(code):
        x = 19 + index * 31 + randomizer.randint(-3, 3)
        y = randomizer.randint(30, 39)
        rotation = randomizer.randint(-20, 20)
        size = randomizer.randint(25, 30)
        parts.append(
            f'<text x="{x}" y="{y}" transform="rotate({rotation} {x} {y})" '
            f'font-family="ui-monospace, Consolas, monospace" font-size="{size}" font-weight="700" '
            f'fill="{randomizer.choice(PALETTE)}">{char}</text>'
        )
    parts.append('<path d="M4 44 Q 60 34 176 45" fill="none" stroke="#64748b" stroke-opacity="0.45" stroke-width="1"/>')
    parts.append('</svg>')
    return "".join(parts)


async def issue_captcha(db: AsyncSession) -> dict:
    # 顺便清理过期记录，避免长期累积
    await db.execute(delete(LoginCaptcha).where(LoginCaptcha.expires_at < utcnow() - timedelta(hours=1)))
    code = "".join(random.SystemRandom().choice(ALPHABET) for _ in range(5))
    captcha = LoginCaptcha(code_hash=_hash_code(code), expires_at=utcnow() + timedelta(minutes=5))
    db.add(captcha)
    await db.commit()
    await db.refresh(captcha)
    svg = _svg_captcha(code)
    image = base64.b64encode(svg.encode("utf-8")).decode("ascii")
    return {
        "captcha_id": captcha.id,
        "image": f"data:image/svg+xml;base64,{image}",
        "expires_in": 300,
    }


async def verify_captcha(db: AsyncSession, captcha_id: str, answer: str) -> None:
    if not captcha_id or not answer.strip():
        raise AppError("captcha_required", "请输入图形验证码", 422)
    captcha = await db.get(LoginCaptcha, captcha_id)
    if captcha is None or captcha.consumed_at is not None or captcha.expires_at.replace(tzinfo=None) < utcnow().replace(tzinfo=None):
        raise AppError("captcha_expired", "验证码已过期，请点击图片刷新", 422)
    if captcha.attempts >= 5:
        raise AppError("captcha_expired", "验证码尝试次数过多，请刷新后重试", 422)
    captcha.attempts += 1
    if captcha.code_hash != _hash_code(answer.strip()):
        await db.commit()
        raise AppError("invalid_captcha", "验证码不正确，请重新输入", 422)
    captcha.consumed_at = utcnow()
    await db.commit()
