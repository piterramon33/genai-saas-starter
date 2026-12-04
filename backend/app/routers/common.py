"""Shared review endpoint logic for the dashboard and the public API."""

from __future__ import annotations

from fastapi import HTTPException, status
from fastapi.responses import JSONResponse, Response
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.config import Settings
from app.models import Review, User
from app.schemas import ReviewOut, ReviewPage, ReviewRequest, ReviewSummaryOut
from app.services.reviews import (
    FAILURE_STATUS,
    ReviewRejectedError,
    prepare_review,
    run_review,
    run_review_to_completion,
)
from app.sse import sse_response


async def create_review(
    db: Session,
    user: User,
    body: ReviewRequest,
    *,
    source: str,
    settings: Settings,
    api_key_id: str | None = None,
) -> Response | ReviewOut:
    try:
        prepared = await run_in_threadpool(
            prepare_review, db, user, body, source=source, settings=settings, api_key_id=api_key_id
        )
    except ReviewRejectedError as exc:
        headers = {"Retry-After": "3600"} if exc.status_code == 429 else None
        raise HTTPException(exc.status_code, detail=exc.detail, headers=headers) from exc

    if body.stream:
        return sse_response(run_review(prepared))

    outcome = await run_review_to_completion(prepared)
    if outcome.review is not None:
        return JSONResponse(
            outcome.review.model_dump(mode="json"), status_code=status.HTTP_201_CREATED
        )
    code = outcome.error_code or "llm_error"
    return JSONResponse(
        {
            "detail": {
                "code": code,
                "message": outcome.error_message,
                "review_id": outcome.review_id,
            }
        },
        status_code=FAILURE_STATUS.get(code, 502),
    )


def get_owned_review(db: Session, user: User, review_id: str) -> ReviewOut:
    review = db.get(Review, review_id)
    if review is None or review.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Review not found")
    return ReviewOut.model_validate(review)


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def list_reviews(
    db: Session, user: User, q: str | None, status_filter: str | None, limit: int, offset: int
) -> ReviewPage:
    query = select(Review).where(Review.user_id == user.id)
    if q:
        pattern = f"%{_escape_like(q.strip())}%"
        query = query.where(
            or_(
                Review.summary.ilike(pattern, escape="\\"),
                Review.filename.ilike(pattern, escape="\\"),
                Review.language.ilike(pattern, escape="\\"),
                Review.input_text.ilike(pattern, escape="\\"),
            )
        )
    if status_filter:
        query = query.where(Review.status == status_filter)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(query.order_by(Review.created_at.desc()).limit(limit).offset(offset)).all()
    return ReviewPage(
        items=[ReviewSummaryOut.model_validate(r) for r in rows],
        total=total,
        limit=limit,
        offset=offset,
    )
