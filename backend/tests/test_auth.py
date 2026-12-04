from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.config import Settings
from app.db import SessionLocal
from app.models import RefreshToken, User
from app.security.tokens import create_access_token
from tests.conftest import PASSWORD, signup


def test_signup_sets_httponly_secure_cookies_and_returns_csrf(client: TestClient) -> None:
    res = client.post(
        "/auth/signup", json={"email": "Alice@Example.com", "password": PASSWORD, "name": "Alice"}
    )
    assert res.status_code == 201
    body = res.json()
    assert body["user"]["email"] == "alice@example.com"
    assert body["user"]["plan"]["slug"] == "free"
    assert body["csrf_token"]
    cookies = res.headers.get_list("set-cookie")
    access = next(c for c in cookies if c.startswith("access_token="))
    refresh = next(c for c in cookies if c.startswith("refresh_token="))
    for cookie in (access, refresh):
        assert "HttpOnly" in cookie
        assert "Secure" in cookie
    assert "Path=/auth" in refresh
    assert "samesite=strict" in refresh.lower()

    me = client.get("/auth/me")
    assert me.status_code == 200
    assert me.json()["csrf_token"] == body["csrf_token"]


def test_password_is_stored_as_argon2_hash(client: TestClient) -> None:
    signup(client)
    with SessionLocal() as db:
        user = db.scalar(select(User))
        assert user is not None and user.password_hash is not None
        assert user.password_hash.startswith("$argon2id$")
        assert PASSWORD not in user.password_hash


def test_signup_rejects_duplicate_email_and_short_password(client: TestClient) -> None:
    signup(client)
    dup = client.post("/auth/signup", json={"email": "alice@example.com", "password": PASSWORD})
    assert dup.status_code == 409
    short = client.post("/auth/signup", json={"email": "bob@example.com", "password": "short"})
    assert short.status_code == 422


def test_login_with_bad_password_is_rejected(client: TestClient) -> None:
    signup(client)
    client.cookies.clear()
    res = client.post(
        "/auth/login", json={"email": "alice@example.com", "password": "wrong-password"}
    )
    assert res.status_code == 401
    assert "set-cookie" not in res.headers
    unknown = client.post("/auth/login", json={"email": "nobody@example.com", "password": PASSWORD})
    assert unknown.status_code == 401
    assert unknown.json()["detail"] == res.json()["detail"]  # no user enumeration


def test_login_success_after_signup(client: TestClient) -> None:
    signup(client)
    client.cookies.clear()
    res = client.post("/auth/login", json={"email": "ALICE@example.com", "password": PASSWORD})
    assert res.status_code == 200
    assert client.get("/auth/me").status_code == 200


def test_login_rate_limit(client: TestClient, settings: Settings) -> None:
    signup(client)
    client.cookies.clear()
    for _ in range(settings.login_max_attempts):
        assert (
            client.post(
                "/auth/login", json={"email": "alice@example.com", "password": "nope-nope"}
            ).status_code
            == 401
        )
    blocked = client.post("/auth/login", json={"email": "alice@example.com", "password": PASSWORD})
    assert blocked.status_code == 429
    assert int(blocked.headers["retry-after"]) > 0


def test_unauthenticated_requests_are_rejected(client: TestClient) -> None:
    assert client.get("/auth/me").status_code == 401
    assert client.get("/api/overview").status_code == 401
    assert client.post("/api/keys", json={"name": "x"}).status_code == 401


def test_expired_access_token_is_rejected(client: TestClient, settings: Settings) -> None:
    signup(client)
    with SessionLocal() as db:
        user = db.scalar(select(User))
        assert user is not None
        expired = create_access_token(user.id, "csrf", settings, ttl=-60)
    client.cookies.clear()
    client.cookies.set("access_token", expired)
    res = client.get("/auth/me")
    assert res.status_code == 401
    assert "expired" in res.json()["detail"]


def test_tampered_access_token_is_rejected(client: TestClient) -> None:
    signup(client)
    token = client.cookies.get("access_token")
    assert token
    client.cookies.clear()
    client.cookies.set("access_token", token[:-4] + "AAAA")
    assert client.get("/auth/me").status_code == 401


def test_csrf_required_for_cookie_mutations(client: TestClient) -> None:
    csrf = signup(client)
    missing = client.post("/api/keys", json={"name": "k"})
    assert missing.status_code == 403
    wrong = client.post("/api/keys", json={"name": "k"}, headers={"X-CSRF-Token": "not-the-token"})
    assert wrong.status_code == 403
    ok = client.post("/api/keys", json={"name": "k"}, headers={"X-CSRF-Token": csrf})
    assert ok.status_code == 201
    # Safe methods don't need it.
    assert client.get("/api/keys").status_code == 200


def test_csrf_token_from_another_session_is_rejected(client: TestClient) -> None:
    other_csrf = signup(client, email="mallory@example.com")
    client.cookies.clear()
    signup(client, email="victim@example.com")
    res = client.post("/api/keys", json={"name": "k"}, headers={"X-CSRF-Token": other_csrf})
    assert res.status_code == 403


def test_refresh_rotates_and_detects_reuse(client: TestClient) -> None:
    signup(client)
    old_refresh = client.cookies.get("refresh_token")
    assert old_refresh
    res = client.post("/auth/refresh")
    assert res.status_code == 200
    new_refresh = client.cookies.get("refresh_token")
    assert new_refresh and new_refresh != old_refresh

    # Replaying the rotated token revokes the whole family.
    client.cookies.clear()
    client.cookies.set("refresh_token", old_refresh)
    assert client.post("/auth/refresh").status_code == 401
    client.cookies.clear()
    client.cookies.set("refresh_token", new_refresh)
    assert client.post("/auth/refresh").status_code == 401
    with SessionLocal() as db:
        assert all(t.revoked_at is not None for t in db.scalars(select(RefreshToken)))


def test_refresh_rejects_foreign_origin(client: TestClient) -> None:
    signup(client)
    res = client.post("/auth/refresh", headers={"Origin": "https://evil.example"})
    assert res.status_code == 403


def test_logout_requires_csrf_and_revokes_refresh(client: TestClient) -> None:
    csrf = signup(client)
    refresh = client.cookies.get("refresh_token")
    assert client.post("/auth/logout").status_code == 403
    assert client.post("/auth/logout", headers={"X-CSRF-Token": csrf}).status_code == 204
    client.cookies.clear()
    client.cookies.set("refresh_token", refresh or "")
    assert client.post("/auth/refresh").status_code == 401
