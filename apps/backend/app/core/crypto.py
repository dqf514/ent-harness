from __future__ import annotations

import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import settings


def _fernet() -> Fernet:
    digest = hashlib.sha256(settings.secret_key.encode("utf-8")).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def encrypt_secret(plain: str) -> str:
    return _fernet().encrypt(plain.encode("utf-8")).decode("ascii")


def decrypt_secret(cipher: str) -> str:
    try:
        return _fernet().decrypt(cipher.encode("ascii")).decode("utf-8")
    except InvalidToken as exc:
        raise ValueError("无法解密凭证：SECRET_KEY 可能已变更") from exc


def mask_secret(cipher: str | None) -> str:
    if not cipher:
        return ""
    try:
        plain = decrypt_secret(cipher)
    except ValueError:
        return "******"
    if len(plain) <= 8:
        return "******"
    return f"{plain[:4]}…{plain[-4:]}"
