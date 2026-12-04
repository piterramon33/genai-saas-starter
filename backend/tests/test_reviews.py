from __future__ import annotations

import json
from collections.abc import AsyncIterator, Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.config import Settings
from app.db import SessionLocal
from app.llm import Message, StreamChunk, Usage, register_provider
from app.llm.fake import FakeProvider
from app.models import Review, UsageEvent
from tests.conftest import create_api_key, parse_sse, signup

SAMPLE_DIFF = (
    Path(__file__).resolve().parent.parent / "samples" / "add_user_lookup.diff"
).read_text()
VALID = json.dumps({"summary": "Looks fine.", "score": 92, "findings": []})


class ScriptedProvider(FakeProvider):
    """Streams a fixed script of chunks, to simulate misbehaving models."""

    name = "scripted"
    script: list[StreamChunk] = []  # noqa: RUF012

    async def stream(self, messages: list[Message], **_: Any) -> AsyncIterator[StreamChunk]:
        for chunk in self.script:
            yield chunk


register_provider("scripted", lambda s, m: ScriptedProvider(model=m))


@pytest.fixture
def scripted(
    monkeypatch: pytest.MonkeyPatch, settings: Settings
) -> Iterator[type[ScriptedProvider]]:
    monkeypatch.setattr(settings, "llm_provider", "scripted")
    yield ScriptedProvider
    ScriptedProvider.script = []


def _script(*texts: str, stop: str = "end") -> list[StreamChunk]:
    chunks = [StreamChunk(type="text", text=t) for t in texts]
    return [*chunks, StreamChunk(type="done", stop_reason=stop, usage=Usage(10, 5))]  # type: ignore[arg-type]


def _post(client: TestClient, csrf: str, **body: Any) -> Any:
    payload = {"content": SAMPLE_DIFF, "language": "python", "filename": "users.diff", **body}
    return client.post("/api/reviews", json=payload, headers={"X-CSRF-Token": csrf})


def test_non_streaming_review_is_structured_and_saved(client: TestClient) -> None:
    csrf = signup(client)
    res = _post(client, csrf)
    assert res.status_code == 201, res.text
    review = res.json()
    assert review["status"] == "completed"
    assert review["provider"] == "fake" and review["model"] == "fake-reviewer-1"
    result = review["result"]
    titles = {f["title"] for f in result["findings"]}
    assert {"Hard-coded secret", "Possible SQL injection", "Shell injection risk"} <= titles
    assert 0 <= result["score"] < 50
    sql = next(f for f in result["findings"] if f["title"] == "Possible SQL injection")
    assert sql["file"] == "app/users.py" and sql["line"] == 16 and sql["severity"] == "high"
    assert result["findings"][0]["severity"] == "critical"  # sorted by severity

    detail = client.get(f"/api/reviews/{review['id']}").json()
    assert detail["result"] == result and detail["input_text"] == SAMPLE_DIFF


def test_streaming_review_emits_tokens_then_result(client: TestClient) -> None:
    csrf = signup(client)
    res = _post(client, csrf, stream=True)
    assert res.status_code == 200
    assert res.headers["content-type"].startswith("text/event-stream")
    events = parse_sse(res.text)
    names = [name for name, _ in events]
    assert names[0] == "start" and names[-1] == "result"
    assert names.count("token") > 5
    streamed = "".join(str(data["text"]) for name, data in events if name == "token")
    result = events[-1][1]
    assert json.loads(streamed) == result["result"]
    with SessionLocal() as db:
        saved = db.get(Review, str(events[0][1]["review_id"]))
        assert saved is not None and saved.status == "completed"


def test_public_api_streaming_and_non_streaming(client: TestClient) -> None:
    csrf = signup(client)
    key = create_api_key(client, csrf)["key"]
    client.cookies.clear()
    headers = {"Authorization": f"Bearer {key}"}
    body = {"content": SAMPLE_DIFF, "language": "python"}

    plain = client.post("/v1/reviews", json=body, headers=headers)
    assert plain.status_code == 201 and plain.json()["result"]["findings"]

    with client.stream(
        "POST", "/v1/reviews", json={**body, "stream": True}, headers=headers
    ) as res:
        assert res.status_code == 200
        text = "".join(res.iter_text())
    events = parse_sse(text)
    assert events[-1][0] == "result"
    fetched = client.get(f"/v1/reviews/{events[-1][1]['id']}", headers=headers)
    assert fetched.status_code == 200 and fetched.json()["status"] == "completed"


def test_history_search_and_pagination(client: TestClient) -> None:
    csrf = signup(client)
    _post(client, csrf)
    client.post(
        "/api/reviews",
        json={"content": "const x = 1;\n", "language": "typescript", "filename": "tiny.ts"},
        headers={"X-CSRF-Token": csrf},
    )
    page = client.get("/api/reviews").json()
    assert page["total"] == 2 and len(page["items"]) == 2
    assert client.get("/api/reviews", params={"q": "tiny"}).json()["total"] == 1
    assert client.get("/api/reviews", params={"q": "SELECT"}).json()["total"] == 1
    assert client.get("/api/reviews", params={"q": "100%_"}).json()["total"] == 0
    assert len(client.get("/api/reviews", params={"limit": 1}).json()["items"]) == 1
    overview = client.get("/api/overview").json()
    assert overview["usage"]["used"] == 2 and len(overview["recent_reviews"]) == 2


def test_other_users_reviews_are_hidden(client: TestClient) -> None:
    csrf = signup(client, email="a@example.com")
    review_id = _post(client, csrf).json()["id"]
    client.cookies.clear()
    signup(client, email="b@example.com")
    assert client.get(f"/api/reviews/{review_id}").status_code == 404
    assert client.get("/api/reviews").json()["total"] == 0


def test_input_validation(
    client: TestClient, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    csrf = signup(client)
    assert _post(client, csrf, language="klingon").status_code == 422
    assert _post(client, csrf, model="gpt-imaginary").status_code == 422
    assert _post(client, csrf, content="").status_code == 422
    monkeypatch.setattr(settings, "max_review_input_chars", 100)
    too_big = _post(client, csrf)
    assert too_big.status_code == 413
    with SessionLocal() as db:
        assert db.scalar(select(Review)) is None


def test_model_override_and_default_model_setting(client: TestClient) -> None:
    csrf = signup(client)
    models = client.get("/api/models").json()
    assert models["provider"] == "fake" and "fake-reviewer-strict" in models["models"]
    assert (
        _post(client, csrf, model="fake-reviewer-strict").json()["model"] == "fake-reviewer-strict"
    )

    upd = client.patch(
        "/api/me",
        json={"default_model": "fake-reviewer-strict", "name": "Al"},
        headers={"X-CSRF-Token": csrf},
    )
    assert upd.status_code == 200 and upd.json()["default_model"] == "fake-reviewer-strict"
    assert _post(client, csrf).json()["model"] == "fake-reviewer-strict"
    bad = client.patch("/api/me", json={"default_model": "nope"}, headers={"X-CSRF-Token": csrf})
    assert bad.status_code == 422


def test_invalid_json_output_fails_without_using_quota(
    client: TestClient, scripted: type[ScriptedProvider]
) -> None:
    csrf = signup(client)
    scripted.script = _script("this is ", "not json")
    res = _post(client, csrf)
    assert res.status_code == 502
    assert res.json()["detail"]["code"] == "invalid_output"
    with SessionLocal() as db:
        review = db.scalar(select(Review))
        assert review is not None and review.status == "failed" and review.result is None
        assert db.scalar(select(UsageEvent)) is None


def test_schema_violation_is_rejected_when_streaming(
    client: TestClient, scripted: type[ScriptedProvider]
) -> None:
    csrf = signup(client)
    bad = json.dumps({"summary": "ok", "score": 150, "findings": [{"severity": "urgent"}]})
    scripted.script = _script(bad[:20], bad[20:])
    events = parse_sse(_post(client, csrf, stream=True).text)
    assert events[-1][0] == "error"
    assert events[-1][1]["code"] == "invalid_output"
    assert client.get("/api/usage").json()["used"] == 0


def test_refusal_and_truncation_are_reported(
    client: TestClient, scripted: type[ScriptedProvider]
) -> None:
    csrf = signup(client)
    scripted.script = _script("", stop="refusal")
    assert _post(client, csrf).status_code == 422
    scripted.script = _script('{"summary": "cut', stop="max_tokens")
    res = _post(client, csrf)
    assert res.status_code == 502 and res.json()["detail"]["code"] == "truncated"


def test_reset_chunk_discards_superseded_text(
    client: TestClient, scripted: type[ScriptedProvider]
) -> None:
    """A server-side model fallback restarts the answer; only text after the reset counts."""
    csrf = signup(client)
    scripted.script = [
        StreamChunk(type="text", text='{"summary": "partial'),
        StreamChunk(type="reset"),
        *_script(VALID[:10], VALID[10:]),
    ]
    events = parse_sse(_post(client, csrf, stream=True).text)
    assert [n for n, _ in events if n in {"reset", "result"}] == ["reset", "result"]
    assert events[-1][1]["score"] == 92


def test_fenced_json_output_is_accepted(
    client: TestClient, scripted: type[ScriptedProvider]
) -> None:
    csrf = signup(client)
    scripted.script = _script("```json\n", VALID, "\n```")
    res = _post(client, csrf)
    assert res.status_code == 201 and res.json()["score"] == 92
