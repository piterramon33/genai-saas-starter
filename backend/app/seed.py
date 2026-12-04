"""Seed the database with a demo user and a few sample reviews. Safe to run repeatedly.

    python -m app.seed

The demo credentials below are test values for local use only. Do not reuse them anywhere,
and do not run the seed against a production database.
"""

from __future__ import annotations

import logging
from pathlib import Path

from sqlalchemy import select

from app.assistants.code_reviewer.heuristics import review as heuristic_review
from app.config import get_settings
from app.db import SessionLocal, utcnow
from app.models import Plan, Review, User
from app.security.passwords import hash_password
from app.services.usage import record_review_usage

DEMO_EMAIL = "demo@example.com"
DEMO_PASSWORD = "demo-password-123"
DEMO_NAME = "Demo User"

SAMPLES_DIR = Path(__file__).resolve().parent.parent / "samples"
SAMPLES = [
    ("add_user_lookup.diff", "python"),
    ("retry_helper.py", "python"),
    ("clean_change.diff", "typescript"),
]

log = logging.getLogger("seed")


def seed() -> None:
    settings = get_settings()
    with SessionLocal() as db:
        plan = db.scalar(select(Plan).where(Plan.slug == settings.default_plan_slug))
        if plan is None:
            raise SystemExit("Default plan missing. Run `alembic upgrade head` first.")

        user = db.scalar(select(User).where(User.email == DEMO_EMAIL))
        if user is None:
            user = User(
                email=DEMO_EMAIL,
                name=DEMO_NAME,
                password_hash=hash_password(DEMO_PASSWORD),
                plan_id=plan.id,
            )
            db.add(user)
            db.commit()
            log.info("Created demo user %s", DEMO_EMAIL)
        else:
            log.info("Demo user already exists")

        has_reviews = db.scalar(select(Review.id).where(Review.user_id == user.id).limit(1))
        if has_reviews:
            log.info("Sample reviews already present")
            return

        for filename, language in SAMPLES:
            path = SAMPLES_DIR / filename
            if not path.exists():
                continue
            content = path.read_text(encoding="utf-8")
            result = heuristic_review(content, filename)
            review = Review(
                user_id=user.id,
                assistant="code_reviewer",
                source="dashboard",
                status="completed",
                language=language,
                filename=filename,
                input_text=content,
                provider="fake",
                model="fake-reviewer-1",
                summary=result.summary,
                score=result.score,
                findings_count=len(result.findings),
                result=result.model_dump(mode="json"),
                input_tokens=len(content) // 4,
                output_tokens=len(result.model_dump_json()) // 4,
                completed_at=utcnow(),
            )
            db.add(review)
            db.flush()
            record_review_usage(db, review)
        db.commit()
        log.info("Added %d sample reviews", len(SAMPLES))


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    seed()
