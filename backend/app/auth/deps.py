"""FastAPI dependencies for cookie sessions, CSRF and API keys."""

from __future__ import annotations

import hmac

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.cookies import ACCESS_COOKIE, CSRF_HEADER
from app.config import Settings, get_settings
from app.db import get_db, utcnow
from app.models import ApiKey, User
from app.security.api_keys import hash_api_key, looks_like_api_key
from app.security.tokens import AccessClaims, TokenError, decode_access_token

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def _unauthorized(detail: str) -> HTTPException:
    return HTTPException(status.HTTP_401_UNAUTHORIZED, detail=detail)


def get_session_claims(
    request: Request, settings: Settings = Depends(get_settings)
) -> AccessClaims:
    token = request.cookies.get(ACCESS_COOKIE)
    if not token:
        raise _unauthorized("Not authenticated")
    try:
        return decode_access_token(token, settings)
    except TokenError as exc:
        raise _unauthorized(f"Invalid session: {exc}") from exc


def get_current_user(
    claims: AccessClaims = Depends(get_session_claims), db: Session = Depends(get_db)
) -> User:
    user = db.get(User, claims.user_id)
    if user is None or not user.is_active:
        raise _unauthorized("User not found or inactive")
    return user


def require_csrf(request: Request, claims: AccessClaims = Depends(get_session_claims)) -> None:
    """Signed double-submit CSRF check for cookie-authenticated mutations.

    The CSRF token is embedded in the signed access JWT and handed to the SPA in the JSON
    body of /auth/login, /auth/refresh and /auth/me. A cross-site attacker can make the browser
    send the cookie, but cannot read the token to put it in the header.
    """
    if request.method in SAFE_METHODS:
        return
    sent = request.headers.get(CSRF_HEADER, "")
    if not sent or not claims.csrf or not hmac.compare_digest(sent, claims.csrf):
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="CSRF token missing or invalid")


def _extract_api_key(request: Request) -> str | None:
    header = request.headers.get("Authorization", "")
    if header.lower().startswith("bearer "):
        return header[7:].strip()
    return request.headers.get("X-API-Key")


def get_api_key(request: Request, db: Session = Depends(get_db)) -> ApiKey:
    raw = _extract_api_key(request)
    if not raw or not looks_like_api_key(raw):
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            detail="Missing or malformed API key",
            headers={"WWW-Authenticate": "Bearer"},
        )
    key = db.scalar(select(ApiKey).where(ApiKey.key_hash == hash_api_key(raw)))
    if key is None or key.revoked_at is not None:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or revoked API key",
            headers={"WWW-Authenticate": "Bearer"},
        )
    key.last_used_at = utcnow()
    db.commit()
    return key


def get_api_key_user(key: ApiKey = Depends(get_api_key), db: Session = Depends(get_db)) -> User:
    user = db.get(User, key.user_id)
    if user is None or not user.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail="User not found or inactive")
    return user
