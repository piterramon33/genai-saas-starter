from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db import SessionLocal
from app.models import ApiKey
from app.security.api_keys import hash_api_key
from tests.conftest import create_api_key, signup

SNIPPET = {"content": "def add(a, b):\n    return a + b\n", "language": "python"}


def test_key_is_shown_once_and_stored_hashed(client: TestClient) -> None:
    csrf = signup(client)
    created = create_api_key(client, csrf)
    plaintext = created["key"]
    assert plaintext.startswith("gsk_") and plaintext.startswith(created["prefix"])

    listed = client.get("/api/keys").json()
    assert len(listed) == 1
    assert "key" not in listed[0]
    assert listed[0]["prefix"] == created["prefix"]

    with SessionLocal() as db:
        row = db.scalar(select(ApiKey))
        assert row is not None
        assert row.key_hash == hash_api_key(plaintext)
        assert plaintext not in (row.key_hash, row.prefix)


def test_api_key_authenticates_public_api(client: TestClient) -> None:
    csrf = signup(client)
    key = create_api_key(client, csrf)["key"]
    client.cookies.clear()  # the public API must work without a browser session

    res = client.post("/v1/reviews", json=SNIPPET, headers={"Authorization": f"Bearer {key}"})
    assert res.status_code == 201, res.text
    review_id = res.json()["id"]
    assert res.json()["source"] == "api"

    alt = client.get(f"/v1/reviews/{review_id}", headers={"X-API-Key": key})
    assert alt.status_code == 200
    assert alt.json()["id"] == review_id

    with SessionLocal() as db:
        row = db.scalar(select(ApiKey))
        assert row is not None and row.last_used_at is not None


def test_missing_malformed_and_unknown_keys_are_rejected(client: TestClient) -> None:
    assert client.post("/v1/reviews", json=SNIPPET).status_code == 401
    bad = client.post("/v1/reviews", json=SNIPPET, headers={"Authorization": "Bearer nope"})
    assert bad.status_code == 401
    unknown = client.post(
        "/v1/reviews", json=SNIPPET, headers={"Authorization": "Bearer gsk_deadbeef_" + "x" * 40}
    )
    assert unknown.status_code == 401
    assert unknown.headers["www-authenticate"] == "Bearer"


def test_revoked_key_stops_working(client: TestClient) -> None:
    csrf = signup(client)
    created = create_api_key(client, csrf)
    headers = {"Authorization": f"Bearer {created['key']}"}
    assert client.post("/v1/reviews", json=SNIPPET, headers=headers).status_code == 201

    revoke = client.delete(f"/api/keys/{created['id']}", headers={"X-CSRF-Token": csrf})
    assert revoke.status_code == 204
    assert client.get("/api/keys").json()[0]["revoked_at"] is not None
    assert client.post("/v1/reviews", json=SNIPPET, headers=headers).status_code == 401


def test_keys_are_scoped_to_their_owner(client: TestClient) -> None:
    csrf_a = signup(client, email="a@example.com")
    key_a = create_api_key(client, csrf_a)
    review_id = client.post(
        "/v1/reviews", json=SNIPPET, headers={"Authorization": f"Bearer {key_a['key']}"}
    ).json()["id"]

    client.cookies.clear()
    csrf_b = signup(client, email="b@example.com")
    key_b = create_api_key(client, csrf_b)["key"]
    res = client.get(f"/v1/reviews/{review_id}", headers={"Authorization": f"Bearer {key_b}"})
    assert res.status_code == 404
    # B cannot revoke A's key either.
    assert (
        client.delete(f"/api/keys/{key_a['id']}", headers={"X-CSRF-Token": csrf_b}).status_code
        == 404
    )


def test_api_key_does_not_grant_dashboard_access(client: TestClient) -> None:
    csrf = signup(client)
    key = create_api_key(client, csrf)["key"]
    client.cookies.clear()
    assert (
        client.get("/api/overview", headers={"Authorization": f"Bearer {key}"}).status_code == 401
    )
