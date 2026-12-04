"""Test setup.

Tests run against a throwaway **SQLite** file database (no Docker needed) with the ``fake`` LLM
provider, so nothing touches the network. The schema uses only portable column types. To run the
same suite on Postgres, point ``TEST_DATABASE_URL`` at an empty database (its tables are created
here and its rows are deleted after every test, so never use a database you care about).
"""

from __future__ import annotations

import os
import tempfile
from collections.abc import Iterator
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="saas-tests-"))
os.environ.update(
    {
        "DATABASE_URL": os.environ.get("TEST_DATABASE_URL")
        or f"sqlite:///{(_TMP / 'test.db').as_posix()}",
        "ENVIRONMENT": "test",
        "LLM_PROVIDER": "fake",
        "LLM_MODEL": "",
        "JWT_SECRET": "test-secret-0123456789abcdef0123456789abcdef",
        "FRONTEND_ORIGINS": "http://localhost:3000",
        "COOKIE_SECURE": "true",
        "FAKE_STREAM_DELAY_MS": "0",
        "ANTHROPIC_API_KEY": "",
    }
)

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import delete, select, update  # noqa: E402

from app.config import Settings, get_settings  # noqa: E402
from app.db import Base, SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models import ApiKey, Plan, RefreshToken, Review, UsageEvent, User  # noqa: E402

ORIGIN = "http://localhost:3000"
PASSWORD = "correct horse battery staple"

Base.metadata.create_all(engine)
with SessionLocal() as _db:
    if _db.scalar(select(Plan).where(Plan.slug == "free")) is None:
        _db.add(Plan(slug="free", name="Free", monthly_review_quota=50))
        _db.commit()


@pytest.fixture(autouse=True)
def _clean_state() -> Iterator[None]:
    yield
    with SessionLocal() as db:
        for model in (UsageEvent, Review, ApiKey, RefreshToken, User):
            db.execute(delete(model))
        db.execute(update(Plan).values(monthly_review_quota=50))
        db.commit()
    app.state.login_limiter.reset()


@pytest.fixture
def settings() -> Settings:
    return get_settings()


@pytest.fixture
def client() -> Iterator[TestClient]:
    # https base URL so the client stores and sends the Secure auth cookies.
    with TestClient(app, base_url="https://testserver", headers={"Origin": ORIGIN}) as c:
        yield c


def signup(client: TestClient, email: str = "alice@example.com", password: str = PASSWORD) -> str:
    """Create a user, leave the client logged in, and return the CSRF token."""
    res = client.post("/auth/signup", json={"email": email, "password": password, "name": "Alice"})
    assert res.status_code == 201, res.text
    return res.json()["csrf_token"]


def create_api_key(client: TestClient, csrf: str, name: str = "ci") -> dict[str, str]:
    res = client.post("/api/keys", json={"name": name}, headers={"X-CSRF-Token": csrf})
    assert res.status_code == 201, res.text
    return res.json()


def parse_sse(body: str) -> list[tuple[str, dict[str, object]]]:
    import json

    events: list[tuple[str, dict[str, object]]] = []
    for block in body.strip().split("\n\n"):
        name, data = "message", "{}"
        for line in block.splitlines():
            if line.startswith("event: "):
                name = line[7:]
            elif line.startswith("data: "):
                data = line[6:]
        events.append((name, json.loads(data)))
    return events


def set_quota(quota: int) -> None:
    with SessionLocal() as db:
        db.execute(update(Plan).where(Plan.slug == "free").values(monthly_review_quota=quota))
        db.commit()
