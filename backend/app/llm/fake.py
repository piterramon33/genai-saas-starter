"""Deterministic offline provider for tests and keyless demos.

* With a ``response_format``, it calls the responder registered for that format name
  (assistants register one; the code reviewer uses a small heuristic linter), so the
  output is realistic, schema-valid JSON.
* With ``tools`` and a user turn last, it returns one normalised tool call to the first tool.
* Otherwise it returns a short deterministic echo.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator, Callable

from app.llm.base import (
    ChatResponse,
    JsonSchemaFormat,
    Message,
    StreamChunk,
    ToolCall,
    ToolSpec,
    Usage,
)

FakeResponder = Callable[[list[Message], str | None], str]

_RESPONDERS: dict[str, FakeResponder] = {}

DEFAULT_FAKE_MODEL = "fake-reviewer-1"


def register_fake_responder(format_name: str, responder: FakeResponder) -> None:
    _RESPONDERS[format_name] = responder


def _approx_tokens(text: str) -> int:
    return max(1, len(text) // 4)


class FakeProvider:
    name = "fake"

    def __init__(self, model: str | None = None, delay_ms: int = 0, chunk_size: int = 12) -> None:
        self.model = model or DEFAULT_FAKE_MODEL
        self.delay_ms = delay_ms
        self.chunk_size = chunk_size

    def available_models(self) -> list[str]:
        return [DEFAULT_FAKE_MODEL, "fake-reviewer-strict"]

    def _respond(
        self,
        messages: list[Message],
        system: str | None,
        response_format: JsonSchemaFormat | None,
    ) -> str:
        if response_format is not None:
            responder = _RESPONDERS.get(response_format.name)
            if responder is not None:
                return responder(messages, system)
            return json.dumps({})
        last = messages[-1] if messages else Message(role="user")
        if last.role == "tool":
            return f"Done. Tool result: {last.content}"
        return f"[fake:{self.model}] {last.content[:200]}"

    def _usage(self, messages: list[Message], system: str | None, text: str) -> Usage:
        prompt = (system or "") + "".join(m.content for m in messages)
        return Usage(input_tokens=_approx_tokens(prompt), output_tokens=_approx_tokens(text))

    async def chat(
        self,
        messages: list[Message],
        *,
        system: str | None = None,
        tools: list[ToolSpec] | None = None,
        response_format: JsonSchemaFormat | None = None,
        max_tokens: int | None = None,
    ) -> ChatResponse:
        if tools and messages and messages[-1].role == "user":
            call = ToolCall(
                id="call_fake_1", name=tools[0].name, arguments={"input": messages[-1].content}
            )
            return ChatResponse(
                text="",
                model=self.model,
                stop_reason="tool_use",
                tool_calls=[call],
                usage=self._usage(messages, system, ""),
            )
        text = self._respond(messages, system, response_format)
        return ChatResponse(text=text, model=self.model, usage=self._usage(messages, system, text))

    async def stream(
        self,
        messages: list[Message],
        *,
        system: str | None = None,
        response_format: JsonSchemaFormat | None = None,
        max_tokens: int | None = None,
    ) -> AsyncIterator[StreamChunk]:
        text = self._respond(messages, system, response_format)
        for i in range(0, len(text), self.chunk_size):
            if self.delay_ms:
                await asyncio.sleep(self.delay_ms / 1000)
            yield StreamChunk(type="text", text=text[i : i + self.chunk_size])
        yield StreamChunk(
            type="done",
            stop_reason="end",
            usage=self._usage(messages, system, text),
            model=self.model,
        )
