"""API key generation. Keys look like ``gsk_<8 char prefix>_<secret>``; only a hash is stored."""

from __future__ import annotations

import secrets
from dataclasses import dataclass

from app.security.tokens import sha256_hex

KEY_PREFIX = "gsk_"


@dataclass(frozen=True)
class GeneratedKey:
    plaintext: str
    prefix: str
    key_hash: str


def generate_api_key() -> GeneratedKey:
    public = secrets.token_hex(4)
    secret = secrets.token_urlsafe(32)
    plaintext = f"{KEY_PREFIX}{public}_{secret}"
    return GeneratedKey(
        plaintext=plaintext, prefix=f"{KEY_PREFIX}{public}", key_hash=hash_api_key(plaintext)
    )


def hash_api_key(plaintext: str) -> str:
    # API keys are high-entropy random strings, so a fast hash is appropriate (no salt needed);
    # it also allows an indexed lookup by hash.
    return sha256_hex(plaintext)


def looks_like_api_key(value: str) -> bool:
    return value.startswith(KEY_PREFIX) and len(value) > 20
