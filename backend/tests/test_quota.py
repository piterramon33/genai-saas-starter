from __future__ import annotations

from datetime import timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db import SessionLocal, utcnow
from app.models import UsageEvent, User
from app.services.usage import billing_period
from tests.conftest import set_quota, signup

SNIPPET = {"content": "x = 1\n", "language": "python"}


def _review(client: TestClient, csrf: str) -> int:
    return client.post("/api/reviews", json=SNIPPET, headers={"X-CSRF-Token": csrf}).status_code


def test_quota_enforced_with_429(client: TestClient) -> None:
    set_quota(2)
    csrf = signup(client)
    assert _review(client, csrf) == 201
    assert _review(client, csrf) == 201

    res = client.post("/api/reviews", json=SNIPPET, headers={"X-CSRF-Token": csrf})
    assert res.status_code == 429
    detail = res.json()["detail"]
    assert detail["quota"] == 2 and detail["used"] == 2 and detail["plan"] == "free"
    assert "retry-after" in res.headers

    usage = client.get("/api/usage").json()
    assert usage["used"] == 2 and usage["remaining"] == 0 and usage["quota"] == 2


def test_quota_applies_to_public_api_too(client: TestClient) -> None:
    set_quota(1)
    csrf = signup(client)
    key = client.post("/api/keys", json={"name": "k"}, headers={"X-CSRF-Token": csrf}).json()["key"]
    headers = {"Authorization": f"Bearer {key}"}
    assert client.post("/v1/reviews", json=SNIPPET, headers=headers).status_code == 201
    assert client.post("/v1/reviews", json=SNIPPET, headers=headers).status_code == 429
    streamed = client.post("/v1/reviews", json={**SNIPPET, "stream": True}, headers=headers)
    assert streamed.status_code == 429


def test_usage_from_previous_month_does_not_count(client: TestClient) -> None:
    set_quota(1)
    csrf = signup(client)
    start, _ = billing_period()
    with SessionLocal() as db:
        user = db.scalar(select(User))
        assert user is not None
        db.add(UsageEvent(user_id=user.id, kind="review", created_at=start - timedelta(days=3)))
        db.commit()
    assert client.get("/api/usage").json()["used"] == 0
    assert _review(client, csrf) == 201


def test_usage_records_tokens(client: TestClient) -> None:
    csrf = signup(client)
    assert _review(client, csrf) == 201
    usage = client.get("/api/usage").json()
    assert usage["used"] == 1
    assert usage["input_tokens"] > 0 and usage["output_tokens"] > 0
    assert usage["period_start"] < utcnow().isoformat() < usage["period_end"]
