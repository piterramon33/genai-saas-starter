"""Running reviews: validation, quota, the provider stream, structured-output validation, saving.

The same code path serves the dashboard (cookie auth) and the public API (API keys), streaming
or not: the non-streaming call simply consumes the stream internally.
"""

from __future__ import annotations

import json
import logging
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any

from pydantic import ValidationError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.assistants import get_assistant
from app.assistants.base import Assistant, AssistantInput
from app.config import Settings
from app.db import SessionLocal, utcnow
from app.llm import LLMError, LLMProvider, get_provider
from app.models import Review, User
from app.schemas import ReviewOut, ReviewRequest
from app.services.usage import QuotaExceededError, ensure_within_quota, record_review_usage

log = logging.getLogger(__name__)

# HTTP status used by the non-streaming endpoint for each failure code.
FAILURE_STATUS: dict[str, int] = {
    "invalid_output": 502,
    "truncated": 502,
    "refusal": 422,
    "llm_auth": 503,
    "llm_unavailable": 503,
    "llm_rate_limited": 503,
    "llm_error": 502,
    "cancelled": 499,
}


class ReviewRejectedError(Exception):
    """Raised before any model call; maps directly to an HTTP error."""

    def __init__(self, status_code: int, detail: str | dict[str, Any]) -> None:
        super().__init__(str(detail))
        self.status_code = status_code
        self.detail = detail


@dataclass
class PreparedReview:
    review_id: str
    assistant: Assistant
    provider: LLMProvider
    data: AssistantInput


@dataclass
class ReviewEvent:
    """One step of a review run: start | token | reset | result | error."""

    type: str
    data: dict[str, Any] = field(default_factory=dict)


def resolve_provider(user: User, requested_model: str | None, settings: Settings) -> LLMProvider:
    try:
        base = get_provider(settings=settings)
    except LLMError as exc:
        raise ReviewRejectedError(503, f"LLM provider unavailable: {exc}") from exc
    allowed = base.available_models()
    if requested_model:
        if requested_model not in allowed:
            raise ReviewRejectedError(
                422,
                f"Unknown model '{requested_model}' for provider '{base.name}'. Allowed: {allowed}",
            )
        model = requested_model
    elif user.default_model and user.default_model in allowed:
        model = user.default_model
    else:
        return base
    return base if model == base.model else get_provider(model=model, settings=settings)


def prepare_review(
    db: Session,
    user: User,
    request: ReviewRequest,
    *,
    source: str,
    settings: Settings,
    api_key_id: str | None = None,
    assistant_slug: str = "code_reviewer",
) -> PreparedReview:
    if len(request.content) > settings.max_review_input_chars:
        raise ReviewRejectedError(
            413,
            f"Input is {len(request.content)} characters; the limit is "
            f"{settings.max_review_input_chars}. Split the diff into smaller reviews.",
        )
    if not request.content.strip():
        raise ReviewRejectedError(422, "Input is empty")
    try:
        ensure_within_quota(db, user)
    except QuotaExceededError as exc:
        snapshot = exc.snapshot
        raise ReviewRejectedError(
            429,
            {
                "message": "Monthly review quota exceeded for your plan.",
                "plan": user.plan.slug,
                "quota": snapshot.quota,
                "used": snapshot.used,
                "resets_at": snapshot.period_end.isoformat(),
            },
        ) from exc

    provider = resolve_provider(user, request.model, settings)
    assistant = get_assistant(assistant_slug)
    review = Review(
        user_id=user.id,
        api_key_id=api_key_id,
        assistant=assistant.slug,
        source=source,
        status="pending",
        language=request.language,
        filename=request.filename,
        input_text=request.content,
        provider=provider.name,
        model=provider.model,
    )
    db.add(review)
    db.commit()
    return PreparedReview(
        review_id=review.id,
        assistant=assistant,
        provider=provider,
        data=AssistantInput(
            content=request.content, language=request.language, filename=request.filename
        ),
    )


def _load_out(review_id: str) -> ReviewOut:
    with SessionLocal() as db:
        review = db.get(Review, review_id)
        assert review is not None
        return ReviewOut.model_validate(review)


def _complete(
    review_id: str, result: dict[str, Any], model: str, tokens_in: int, tokens_out: int
) -> ReviewOut:
    with SessionLocal() as db:
        review = db.get(Review, review_id)
        assert review is not None
        review.status = "completed"
        review.result = result
        review.summary = result["summary"]
        review.score = result["score"]
        review.findings_count = len(result["findings"])
        review.model = model or review.model
        review.input_tokens = tokens_in
        review.output_tokens = tokens_out
        review.completed_at = utcnow()
        record_review_usage(db, review)
        db.commit()
        return ReviewOut.model_validate(review)


def _fail(review_id: str, code: str, message: str) -> None:
    with SessionLocal() as db:
        review = db.get(Review, review_id)
        if review is not None and review.status == "pending":
            review.status = "failed"
            review.error = f"{code}: {message}"
            review.completed_at = utcnow()
            db.commit()


async def run_review(prepared: PreparedReview) -> AsyncIterator[ReviewEvent]:
    """Stream a review. Always ends with exactly one ``result`` or ``error`` event."""
    finished = False
    try:
        yield ReviewEvent(
            "start",
            {
                "review_id": prepared.review_id,
                "provider": prepared.provider.name,
                "model": prepared.provider.model,
            },
        )
        parts: list[str] = []
        stop_reason = "end"
        tokens_in = tokens_out = 0
        served_model = prepared.provider.model
        try:
            async for chunk in prepared.provider.stream(
                prepared.assistant.build_messages(prepared.data),
                system=prepared.assistant.system_prompt(),
                response_format=prepared.assistant.response_format(),
            ):
                if chunk.type == "text":
                    parts.append(chunk.text)
                    yield ReviewEvent("token", {"text": chunk.text})
                elif chunk.type == "reset":
                    parts = []
                    yield ReviewEvent("reset", {})
                elif chunk.type == "done":
                    stop_reason = chunk.stop_reason
                    served_model = chunk.model or served_model
                    if chunk.usage:
                        tokens_in, tokens_out = chunk.usage.input_tokens, chunk.usage.output_tokens
        except LLMError as exc:
            log.warning("review %s: provider error %s", prepared.review_id, exc.code)
            await run_in_threadpool(_fail, prepared.review_id, exc.code, str(exc))
            finished = True
            yield ReviewEvent(
                "error", {"code": exc.code, "message": str(exc), "review_id": prepared.review_id}
            )
            return

        failure: tuple[str, str] | None = None
        result: dict[str, Any] | None = None
        if stop_reason == "refusal":
            failure = ("refusal", "The model declined to review this input.")
        elif stop_reason == "max_tokens":
            failure = ("truncated", "The model output was cut off before the review was complete.")
        else:
            try:
                parsed = prepared.assistant.parse_output("".join(parts))
                result = parsed.model_dump(mode="json")
            except (ValidationError, ValueError, json.JSONDecodeError) as exc:
                failure = (
                    "invalid_output",
                    f"The model output did not match the review schema: {exc}",
                )

        if failure is not None:
            await run_in_threadpool(_fail, prepared.review_id, *failure)
            finished = True
            yield ReviewEvent(
                "error",
                {"code": failure[0], "message": failure[1], "review_id": prepared.review_id},
            )
            return

        assert result is not None
        out = await run_in_threadpool(
            _complete, prepared.review_id, result, served_model, tokens_in, tokens_out
        )
        finished = True
        yield ReviewEvent("result", out.model_dump(mode="json"))
    finally:
        if not finished:
            # Client disconnected (or the task was cancelled) mid-stream: nothing is billed.
            _fail(prepared.review_id, "cancelled", "The request ended before the review finished.")


@dataclass
class ReviewOutcome:
    review: ReviewOut | None = None
    error_code: str | None = None
    error_message: str | None = None
    review_id: str | None = None


async def run_review_to_completion(prepared: PreparedReview) -> ReviewOutcome:
    outcome = ReviewOutcome(review_id=prepared.review_id)
    async for event in run_review(prepared):
        if event.type == "result":
            outcome.review = ReviewOut.model_validate(event.data)
        elif event.type == "error":
            outcome.error_code = event.data["code"]
            outcome.error_message = event.data["message"]
    return outcome


def get_review_out(review_id: str) -> ReviewOut:
    return _load_out(review_id)
