"""Usage metering and plan quotas."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import utcnow
from app.models import Review, UsageEvent, User


@dataclass(frozen=True)
class UsageSnapshot:
    period_start: datetime
    period_end: datetime
    used: int
    quota: int
    input_tokens: int
    output_tokens: int

    @property
    def remaining(self) -> int:
        return max(0, self.quota - self.used)

    @property
    def exceeded(self) -> bool:
        return self.used >= self.quota


class QuotaExceededError(Exception):
    def __init__(self, snapshot: UsageSnapshot) -> None:
        super().__init__("Monthly review quota exceeded")
        self.snapshot = snapshot


def billing_period(now: datetime | None = None) -> tuple[datetime, datetime]:
    """Calendar-month periods in UTC."""
    now = now or utcnow()
    start = datetime(now.year, now.month, 1, tzinfo=UTC)
    end = datetime(now.year + (now.month == 12), now.month % 12 + 1, 1, tzinfo=UTC)
    return start, end


def usage_snapshot(db: Session, user: User, now: datetime | None = None) -> UsageSnapshot:
    start, end = billing_period(now)
    used, tokens_in, tokens_out = db.execute(
        select(
            func.count(UsageEvent.id),
            func.coalesce(func.sum(UsageEvent.input_tokens), 0),
            func.coalesce(func.sum(UsageEvent.output_tokens), 0),
        ).where(
            UsageEvent.user_id == user.id,
            UsageEvent.kind == "review",
            UsageEvent.created_at >= start,
            UsageEvent.created_at < end,
        )
    ).one()
    return UsageSnapshot(
        start, end, int(used), user.plan.monthly_review_quota, int(tokens_in), int(tokens_out)
    )


def ensure_within_quota(db: Session, user: User) -> UsageSnapshot:
    """Raise if the user has no reviews left. Reviews still running count as reserved, so a
    burst of parallel requests cannot overrun the quota by much (single-row races remain)."""
    snapshot = usage_snapshot(db, user)
    in_flight = (
        db.scalar(
            select(func.count(Review.id)).where(
                Review.user_id == user.id,
                Review.status == "pending",
                Review.created_at >= utcnow() - timedelta(minutes=10),
            )
        )
        or 0
    )
    if snapshot.used + in_flight >= snapshot.quota:
        raise QuotaExceededError(snapshot)
    return snapshot


def record_review_usage(db: Session, review: Review) -> None:
    db.add(
        UsageEvent(
            user_id=review.user_id,
            kind="review",
            review_id=review.id,
            input_tokens=review.input_tokens,
            output_tokens=review.output_tokens,
        )
    )
