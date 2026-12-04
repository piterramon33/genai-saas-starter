"""Issuing and rotating login sessions (access JWT + refresh token)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.config import Settings
from app.db import utcnow
from app.models import RefreshToken, User
from app.security.tokens import create_access_token, new_opaque_token, sha256_hex


class RefreshError(Exception):
    pass


@dataclass(frozen=True)
class IssuedSession:
    access_token: str
    refresh_token: str
    csrf_token: str


def issue_session(
    db: Session, user: User, settings: Settings, family_id: str | None = None
) -> IssuedSession:
    csrf = new_opaque_token(24)
    refresh = new_opaque_token(48)
    db.add(
        RefreshToken(
            user_id=user.id,
            token_hash=sha256_hex(refresh),
            family_id=family_id or str(uuid.uuid4()),
            expires_at=utcnow() + timedelta(seconds=settings.refresh_token_ttl_seconds),
        )
    )
    db.commit()
    return IssuedSession(
        access_token=create_access_token(user.id, csrf, settings),
        refresh_token=refresh,
        csrf_token=csrf,
    )


def rotate_refresh_token(
    db: Session, raw_token: str, settings: Settings
) -> tuple[User, IssuedSession]:
    """Exchange a refresh token for a new session. Re-use of a rotated token revokes the family."""
    record = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == sha256_hex(raw_token)))
    if record is None:
        raise RefreshError("unknown refresh token")
    now = utcnow()
    if record.revoked_at is not None:
        revoke_family(db, record.family_id)
        raise RefreshError("refresh token reuse detected; session revoked")
    if record.expires_at <= now:
        raise RefreshError("refresh token expired")
    user = db.get(User, record.user_id)
    if user is None or not user.is_active:
        raise RefreshError("user inactive")
    record.revoked_at = now
    db.commit()
    return user, issue_session(db, user, settings, family_id=record.family_id)


def revoke_family(db: Session, family_id: str) -> None:
    db.execute(
        update(RefreshToken)
        .where(RefreshToken.family_id == family_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=utcnow())
    )
    db.commit()


def revoke_refresh_token(db: Session, raw_token: str) -> None:
    record = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == sha256_hex(raw_token)))
    if record is not None:
        revoke_family(db, record.family_id)
