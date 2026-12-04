from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.config import Settings
from app.llm import (
    JsonSchemaFormat,
    LLMError,
    Message,
    ToolCall,
    ToolSpec,
    get_provider,
    register_provider,
)
from app.llm.anthropic_provider import AnthropicProvider, _final_text, _to_anthropic_messages
from app.llm.fake import FakeProvider
from app.llm.openai_provider import OllamaProvider, OpenAIProvider, _to_openai_messages

TOOL = ToolSpec(
    name="lookup",
    description="Look something up",
    parameters={
        "type": "object",
        "properties": {"input": {"type": "string"}},
        "required": ["input"],
    },
)
HISTORY = [
    Message(role="user", content="find x"),
    Message(
        role="assistant",
        content="Looking.",
        tool_calls=(
            ToolCall("c1", "lookup", {"input": "x"}),
            ToolCall("c2", "lookup", {"input": "y"}),
        ),
    ),
    Message(role="tool", content="x=1", tool_call_id="c1"),
    Message(role="tool", content="y=2", tool_call_id="c2"),
]


def test_registry_builds_fake_and_rejects_unknown(settings: Settings) -> None:
    provider = get_provider("fake", settings=settings)
    assert provider.name == "fake" and provider.model == "fake-reviewer-1"
    with pytest.raises(LLMError):
        get_provider("does-not-exist", settings=settings)


def test_registry_accepts_extensions(settings: Settings) -> None:
    register_provider("custom", lambda s, m: FakeProvider(model=m or "custom-1"))
    assert get_provider("custom", settings=settings).model == "custom-1"


async def test_fake_tool_calling_round_trip() -> None:
    fake = FakeProvider()
    first = await fake.chat([Message(role="user", content="find x")], tools=[TOOL])
    assert first.stop_reason == "tool_use"
    assert first.tool_calls == [ToolCall("call_fake_1", "lookup", {"input": "find x"})]
    second = await fake.chat(
        [
            Message(role="user", content="find x"),
            Message(role="assistant", tool_calls=tuple(first.tool_calls)),
            Message(role="tool", content="x=1", tool_call_id="call_fake_1"),
        ],
        tools=[TOOL],
    )
    assert second.stop_reason == "end" and "x=1" in second.text


async def test_fake_stream_is_deterministic() -> None:
    fake = FakeProvider(chunk_size=4)
    chunks = [c async for c in fake.stream([Message(role="user", content="hello")])]
    assert chunks[-1].type == "done" and chunks[-1].usage is not None
    text = "".join(c.text for c in chunks if c.type == "text")
    assert text == "[fake:fake-reviewer-1] hello"


def test_anthropic_message_conversion_groups_tool_results() -> None:
    converted = _to_anthropic_messages(HISTORY)
    assert [m["role"] for m in converted] == ["user", "assistant", "user"]
    assert [b["type"] for b in converted[1]["content"]] == ["text", "tool_use", "tool_use"]
    assert [b["tool_use_id"] for b in converted[2]["content"]] == ["c1", "c2"]


def test_anthropic_final_text_ignores_text_before_fallback() -> None:
    blocks = [
        SimpleNamespace(type="text", text="partial from primary"),
        SimpleNamespace(type="fallback"),
        SimpleNamespace(type="text", text='{"a": '),
        SimpleNamespace(type="text", text="1}"),
    ]
    assert _final_text(blocks) == '{"a": 1}'


def test_anthropic_request_shape(settings: Settings) -> None:
    fmt = JsonSchemaFormat(name="t", schema={"type": "object"})
    sonnet = AnthropicProvider(settings)
    params = sonnet._request([Message(role="user", content="hi")], "sys", fmt, 1000, [TOOL])
    assert params["model"] == "claude-sonnet-5-5"
    assert params["output_config"]["format"] == {
        "type": "json_schema",
        "schema": {"type": "object"},
    }
    assert params["output_config"]["effort"] == settings.anthropic_effort
    assert params["fallbacks"] == "default" and params["betas"] == [
        "server-side-fallback-2026-07-01"
    ]
    assert params["tools"][0]["input_schema"] == TOOL.parameters
    for forbidden in ("temperature", "thinking", "tool_choice"):
        assert forbidden not in params
    haiku = AnthropicProvider(settings, "claude-haiku-5-5")
    assert "fallbacks" not in haiku._request([Message(role="user", content="hi")], None, None, 10)


def test_openai_and_ollama_request_shape(settings: Settings) -> None:
    converted = _to_openai_messages(HISTORY, "sys")
    assert converted[0] == {"role": "system", "content": "sys"}
    assert converted[2]["tool_calls"][0]["function"]["arguments"] == '{"input": "x"}'
    assert converted[3] == {"role": "tool", "tool_call_id": "c1", "content": "x=1"}

    fmt = JsonSchemaFormat(name="t", schema={"type": "object"})
    openai_params = OpenAIProvider(settings)._request(HISTORY, None, fmt, 50)
    assert openai_params["response_format"]["json_schema"]["strict"] is True
    assert "max_completion_tokens" in openai_params
    ollama_params = OllamaProvider(settings)._request(HISTORY, None, fmt, 50)
    assert (
        ollama_params["response_format"] == {"type": "json_object"}
        and "max_tokens" in ollama_params
    )


async def test_missing_openai_key_raises_clear_error(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "openai_api_key", None)
    with pytest.raises(LLMError) as err:
        await OpenAIProvider(settings).chat([Message(role="user", content="hi")])
    assert err.value.code == "llm_auth"
