"""Dashboard API used by the web app. Cookie session + CSRF on every mutation."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.assistants.code_reviewer import LANGUAGES
from app.auth.deps import get_current_user, require_csrf
from app.config import Settings, get_settings
from app.db import get_db, utcnow
from app.llm import LLMError, get_provider
from app.models import ApiKey, Review, User
from app.routers.common import create_review, get_owned_review, list_reviews
from app.schemas import (
    ApiKeyCreated,
    ApiKeyOut,
    CreateApiKeyRequest,
    ModelsOut,
    OverviewOut,
    PlanOut,
    ReviewOut,
    ReviewPage,
    ReviewRequest,
    ReviewSummaryOut,
    UpdateProfileRequest,
    UsageOut,
    UserOut,
)
from app.security.api_keys import generate_api_key
from app.services.usage import usage_snapshot

router = APIRouter(prefix="/api", tags=["dashboard"], dependencies=[Depends(require_csrf)])

MAX_ACTIVE_KEYS = 10


def _usage_out(db: Session, user: User) -> UsageOut:
    snap = usage_snapshot(db, user)
    return UsageOut(
        plan=PlanOut.model_validate(user.plan),
        period_start=snap.period_start,
        period_end=snap.period_end,
        used=snap.used,
        quota=snap.quota,
        remaining=snap.remaining,
        input_tokens=snap.input_tokens,
        output_tokens=snap.output_tokens,
    )


@router.get("/overview", response_model=OverviewOut)
def overview(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> OverviewOut:
    recent = db.scalars(
        select(Review).where(Review.user_id == user.id).order_by(Review.created_at.desc()).limit(5)
    ).all()
    return OverviewOut(
        usage=_usage_out(db, user),
        recent_reviews=[ReviewSummaryOut.model_validate(r) for r in recent],
    )


@router.get("/usage", response_model=UsageOut)
def usage(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> UsageOut:
    return _usage_out(db, user)


@router.get("/models", response_model=ModelsOut)
def models(settings: Settings = Depends(get_settings)) -> ModelsOut:
    try:
        provider = get_provider(settings=settings)
    except LLMError as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    return ModelsOut(
        provider=provider.name,
        default_model=provider.model,
        models=provider.available_models(),
        languages=LANGUAGES,
    )


# --- Profile / settings ------------------------------------------------------


@router.patch("/me", response_model=UserOut)
def update_me(
    body: UpdateProfileRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> UserOut:
    if body.name is not None:
        user.name = body.name.strip()
    if body.default_model is not None:
        if body.default_model == "":
            user.default_model = None
        else:
            try:
                allowed = get_provider(settings=settings).available_models()
            except LLMError as exc:
                raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
            if body.default_model not in allowed:
                raise HTTPException(
                    status.HTTP_422_UNPROCESSABLE_CONTENT, detail=f"Model must be one of: {allowed}"
                )
            user.default_model = body.default_model
    db.commit()
    db.refresh(user)
    return UserOut.model_validate(user)


# --- Reviews -------------------------------------------------------------------


@router.post(
    "/reviews",
    response_model=ReviewOut,
    status_code=status.HTTP_201_CREATED,
    responses={
        200: {"content": {"text/event-stream": {}}, "description": "SSE stream when stream=true"}
    },
)
async def create_dashboard_review(
    body: ReviewRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> Response | ReviewOut:
    return await create_review(db, user, body, source="dashboard", settings=settings)


@router.get("/reviews", response_model=ReviewPage)
def reviews(
    q: str | None = Query(default=None, max_length=200),
    status_filter: Literal["pending", "completed", "failed"] | None = Query(
        default=None, alias="status"
    ),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ReviewPage:
    return list_reviews(db, user, q, status_filter, limit, offset)


@router.get("/reviews/{review_id}", response_model=ReviewOut)
def review_detail(
    review_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> ReviewOut:
    return get_owned_review(db, user, review_id)


# --- API keys ------------------------------------------------------------------


@router.get("/keys", response_model=list[ApiKeyOut])
def list_keys(
    user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> list[ApiKeyOut]:
    keys = db.scalars(
        select(ApiKey).where(ApiKey.user_id == user.id).order_by(ApiKey.created_at.desc())
    ).all()
    return [ApiKeyOut.model_validate(k) for k in keys]


@router.post("/keys", response_model=ApiKeyCreated, status_code=status.HTTP_201_CREATED)
def create_key(
    body: CreateApiKeyRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> ApiKeyCreated:
    active = db.scalars(
        select(ApiKey).where(ApiKey.user_id == user.id, ApiKey.revoked_at.is_(None))
    ).all()
    if len(active) >= MAX_ACTIVE_KEYS:
        raise HTTPException(
            status.HTTP_409_CONFLICT, detail=f"At most {MAX_ACTIVE_KEYS} active keys"
        )
    generated = generate_api_key()
    key = ApiKey(
        user_id=user.id,
        name=body.name.strip(),
        prefix=generated.prefix,
        key_hash=generated.key_hash,
    )
    db.add(key)
    db.commit()
    return ApiKeyCreated(**ApiKeyOut.model_validate(key).model_dump(), key=generated.plaintext)


@router.delete("/keys/{key_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoke_key(
    key_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> Response:
    key = db.get(ApiKey, key_id)
    if key is None or key.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="API key not found")
    if key.revoked_at is None:
        key.revoked_at = utcnow()
        db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
