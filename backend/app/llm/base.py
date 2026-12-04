"""Provider-neutral types and the LLM provider interface.

Every provider implements :class:`LLMProvider`:

* ``chat``   - one request, one normalised :class:`ChatResponse` (text and/or tool calls)
* ``stream`` - the same request, yielding :class:`StreamChunk` items token by token

Tool calls are normalised to :class:`ToolCall` (``id``, ``name``, ``arguments`` as a dict),
whatever the provider's wire format is.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol, runtime_checkable

Role = Literal["user", "assistant", "tool"]
StopReason = Literal["end", "max_tokens", "tool_use", "refusal", "error"]


class LLMError(Exception):
    """A provider failed in a way the caller should surface (auth, network, refusal...)."""

    def __init__(self, message: str, *, code: str = "llm_error") -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    parameters: dict[str, Any]  # JSON Schema for the arguments object


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]


@dataclass(frozen=True)
class Message:
    role: Role
    content: str = ""
    tool_calls: tuple[ToolCall, ...] = ()
    tool_call_id: str | None = None  # set when role == "tool"


@dataclass(frozen=True)
class JsonSchemaFormat:
    """Ask the model for JSON that matches ``schema`` (native structured output where supported)."""

    name: str
    schema: dict[str, Any]


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0


@dataclass
class ChatResponse:
    text: str
    model: str
    stop_reason: StopReason = "end"
    tool_calls: list[ToolCall] = field(default_factory=list)
    usage: Usage = field(default_factory=Usage)


@dataclass
class StreamChunk:
    """``text``: a delta. ``reset``: discard text so far (e.g. a server-side model fallback).
    ``done``: the final event, carrying stop reason, usage and the served model."""

    type: Literal["text", "reset", "done"]
    text: str = ""
    stop_reason: StopReason = "end"
    usage: Usage | None = None
    model: str | None = None


@runtime_checkable
class LLMProvider(Protocol):
    name: str
    model: str

    def available_models(self) -> list[str]: ...

    async def chat(
        self,
        messages: list[Message],
        *,
        system: str | None = None,
        tools: list[ToolSpec] | None = None,
        response_format: JsonSchemaFormat | None = None,
        max_tokens: int | None = None,
    ) -> ChatResponse: ...

    def stream(
        self,
        messages: list[Message],
        *,
        system: str | None = None,
        response_format: JsonSchemaFormat | None = None,
        max_tokens: int | None = None,
    ) -> AsyncIterator[StreamChunk]: ...
