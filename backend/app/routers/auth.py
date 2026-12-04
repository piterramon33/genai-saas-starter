"""Email + password auth with cookie sessions."""

from __future__ import annotations

import hmac

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.cookies import (
    ACCESS_COOKIE,
    CSRF_HEADER,
    REFRESH_COOKIE,
    clear_auth_cookies,
    set_auth_cookies,
)
from app.auth.deps import get_current_user, get_session_claims
from app.config import Settings, get_settings
from app.db import get_db
from app.models import Plan, User
from app.schemas import LoginRequest, SessionOut, SignupRequest, UserOut
from app.security.passwords import hash_password, needs_rehash, verify_password
from app.security.rate_limit import SlidingWindowLimiter
from app.security.tokens import AccessClaims, TokenError, decode_access_token
from app.services.sessions import (
    RefreshError,
    issue_session,
    revoke_refresh_token,
    rotate_refresh_token,
)

router = APIRouter(prefix="/auth", tags=["auth"])


def get_login_limiter(request: Request) -> SlidingWindowLimiter:
    return request.app.state.login_limiter


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _check_origin(request: Request, settings: Settings) -> None:
    origin = request.headers.get("origin")
    if origin and origin not in settings.frontend_origins:
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="Origin not allowed")


def _session_response(
    response: Response, db: Session, user: User, settings: Settings
) -> SessionOut:
    issued = issue_session(db, user, settings)
    set_auth_cookies(response, issued.access_token, issued.refresh_token, settings)
    return SessionOut(user=UserOut.model_validate(user), csrf_token=issued.csrf_token)


@router.post("/signup", response_model=SessionOut, status_code=status.HTTP_201_CREATED)
def signup(
    body: SignupRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> SessionOut:
    _check_origin(request, settings)
    if db.scalar(select(User).where(User.email == body.email)) is not None:
        raise HTTPException(
            status.HTTP_409_CONFLICT, detail="An account with this email already exists"
        )
    plan = db.scalar(select(Plan).where(Plan.slug == settings.default_plan_slug))
    if plan is None:
        raise HTTPException(
            status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Default plan missing; run migrations"
        )
    user = User(
        email=body.email,
        name=body.name.strip(),
        password_hash=hash_password(body.password),
        plan_id=plan.id,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return _session_response(response, db, user, settings)


@router.post(
    "/login",
    response_model=SessionOut,
    responses={401: {"description": "Bad credentials"}, 429: {"description": "Too many attempts"}},
)
def login(
    body: LoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    limiter: SlidingWindowLimiter = Depends(get_login_limiter),
) -> SessionOut:
    _check_origin(request, settings)
    keys = [f"email:{body.email}", f"ip:{_client_ip(request)}"]
    for key in keys:
        if limiter.is_limited(key):
            raise HTTPException(
                status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many login attempts. Try again later.",
                headers={"Retry-After": str(limiter.retry_after(key))},
            )
    user = db.scalar(select(User).where(User.email == body.email))
    if user is None or not user.is_active or not verify_password(body.password, user.password_hash):
        for key in keys:
            limiter.hit(key)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password")
    limiter.reset(keys[0])
    if user.password_hash and needs_rehash(user.password_hash):
        user.password_hash = hash_password(body.password)
        db.commit()
    return _session_response(response, db, user, settings)


@router.post(
    "/refresh", response_model=SessionOut, responses={401: {"description": "Refresh failed"}}
)
def refresh(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> SessionOut | JSONResponse:
    # CSRF note: the refresh cookie is SameSite=Strict and scoped to /auth, the Origin header is
    # checked, and the endpoint only rotates tokens (the response body is unreadable cross-origin).
    _check_origin(request, settings)
    raw = request.cookies.get(REFRESH_COOKIE)
    if not raw:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail="No refresh token")
    try:
        user, issued = rotate_refresh_token(db, raw, settings)
    except RefreshError as exc:
        failed = JSONResponse({"detail": str(exc)}, status_code=status.HTTP_401_UNAUTHORIZED)
        clear_auth_cookies(failed, settings)
        return failed
    set_auth_cookies(response, issued.access_token, issued.refresh_token, settings)
    return SessionOut(user=UserOut.model_validate(user), csrf_token=issued.csrf_token)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> Response:
    _check_origin(request, settings)
    access = request.cookies.get(ACCESS_COOKIE)
    if access:
        try:
            claims: AccessClaims | None = decode_access_token(access, settings)
        except TokenError:
            claims = None
        if claims is not None:
            sent = request.headers.get(CSRF_HEADER, "")
            if not sent or not hmac.compare_digest(sent, claims.csrf):
                raise HTTPException(
                    status.HTTP_403_FORBIDDEN, detail="CSRF token missing or invalid"
                )
    raw = request.cookies.get(REFRESH_COOKIE)
    if raw:
        revoke_refresh_token(db, raw)
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    clear_auth_cookies(response, settings)
    return response


@router.get("/me", response_model=SessionOut)
def me(
    user: User = Depends(get_current_user), claims: AccessClaims = Depends(get_session_claims)
) -> SessionOut:
    return SessionOut(user=UserOut.model_validate(user), csrf_token=claims.csrf)
