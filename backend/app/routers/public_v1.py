"""Public REST API, authenticated with API keys (``Authorization: Bearer gsk_...``)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, status
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.auth.deps import get_api_key, get_api_key_user
from app.config import Settings, get_settings
from app.db import get_db
from app.models import ApiKey, User
from app.routers.common import create_review, get_owned_review
from app.schemas import ReviewOut, ReviewRequest

router = APIRouter(prefix="/v1", tags=["public API"])

_REVIEW_RESPONSES: dict[int | str, dict[str, object]] = {
    200: {
        "description": "With `stream: true`: Server-Sent Events. Events: `start`, `token` "
        "(`{text}`), `reset` (discard text so far), then exactly one `result` (the saved review) "
        "or `error` (`{code, message}`).",
        "content": {"text/event-stream": {}},
    },
    401: {"description": "Missing, invalid or revoked API key"},
    413: {"description": "Input too large"},
    422: {"description": "Invalid request, unknown model, or the model refused"},
    429: {"description": "Monthly quota exceeded"},
    502: {"description": "The model output failed validation or the provider errored"},
    503: {"description": "LLM provider not configured or unavailable"},
}


@router.post(
    "/reviews",
    response_model=ReviewOut,
    status_code=status.HTTP_201_CREATED,
    responses=_REVIEW_RESPONSES,
    summary="Create a code review",
)
async def create_api_review(
    body: ReviewRequest,
    key: ApiKey = Depends(get_api_key),
    user: User = Depends(get_api_key_user),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> Response | ReviewOut:
    """Review a unified diff or code snippet. Set `stream: true` for token-by-token SSE."""
    return await create_review(db, user, body, source="api", settings=settings, api_key_id=key.id)


@router.get("/reviews/{review_id}", response_model=ReviewOut, summary="Get a review")
def get_api_review(
    review_id: str, user: User = Depends(get_api_key_user), db: Session = Depends(get_db)
) -> ReviewOut:
    return get_owned_review(db, user, review_id)
