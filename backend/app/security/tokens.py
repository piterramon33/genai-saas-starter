"""JWT access tokens and opaque, hashed refresh tokens."""

from __future__ import annotations

import hashlib
import secrets
import uuid
from dataclasses import dataclass
from datetime import timedelta

import jwt

from app.config import Settings
from app.db import utcnow


class TokenError(Exception):
    """Raised for any invalid, expired or malformed token."""


@dataclass(frozen=True)
class AccessClaims:
    user_id: str
    csrf: str


def create_access_token(user_id: str, csrf: str, settings: Settings, ttl: int | None = None) -> str:
    now = utcnow()
    payload = {
        "sub": user_id,
        "type": "access",
        "csrf": csrf,
        "iat": now,
        "exp": now
        + timedelta(seconds=ttl if ttl is not None else settings.access_token_ttl_seconds),
        "jti": uuid.uuid4().hex,
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str, settings: Settings) -> AccessClaims:
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret,
            algorithms=[settings.jwt_algorithm],
            options={"require": ["exp", "sub", "type"]},
        )
    except jwt.ExpiredSignatureError as exc:
        raise TokenError("token expired") from exc
    except jwt.PyJWTError as exc:
        raise TokenError("invalid token") from exc
    if payload.get("type") != "access":
        raise TokenError("wrong token type")
    return AccessClaims(user_id=str(payload["sub"]), csrf=str(payload.get("csrf", "")))


def new_opaque_token(nbytes: int = 32) -> str:
    return secrets.token_urlsafe(nbytes)


def sha256_hex(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()
