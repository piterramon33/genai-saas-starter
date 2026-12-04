"""Anthropic (Claude) provider, using the official ``anthropic`` SDK.

* Default model: ``claude-sonnet-5-5``.
* Structured output via ``output_config.format`` (JSON schema); effort via ``output_config.effort``.
* Refusals: on models that support it, the server-side ``fallbacks: "default"`` beta re-runs a
  declined request on Anthropic's recommended fallback model inside the same call. Text streamed
  before a mid-stream fallback is superseded, so the stream emits a ``reset`` chunk when a
  ``fallback`` content block starts. Disable with ``ANTHROPIC_REFUSAL_FALLBACK=false``.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any

import anthropic

from app.config import Settings
from app.llm.base import (
    ChatResponse,
    JsonSchemaFormat,
    LLMError,
    Message,
    StopReason,
    StreamChunk,
    ToolCall,
    ToolSpec,
    Usage,
)

DEFAULT_MODEL = "claude-sonnet-5-5"
MODELS = ["claude-sonnet-5-5", "claude-opus-5-5", "claude-haiku-5-5"]
FALLBACK_BETA = "server-side-fallback-2026-07-01"
# Models that accept server-side `fallbacks` (Claude Haiku 5.5 has no server-side fallback).
FALLBACK_MODELS = {"claude-sonnet-5-5", "claude-opus-5-5", "claude-opus-5", "claude-fable-5-2"}

_STOP_REASONS: dict[str | None, StopReason] = {
    "end_turn": "end",
    "stop_sequence": "end",
    "pause_turn": "end",
    "max_tokens": "max_tokens",
    "model_context_window_exceeded": "max_tokens",
    "tool_use": "tool_use",
    "refusal": "refusal",
}


def _to_anthropic_messages(messages: list[Message]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for m in messages:
        if m.role == "tool":
            block = {"type": "tool_result", "tool_use_id": m.tool_call_id, "content": m.content}
            # All tool results for one assistant turn belong in a single user message.
            if out and out[-1]["role"] == "user" and isinstance(out[-1]["content"], list):
                out[-1]["content"].append(block)
            else:
                out.append({"role": "user", "content": [block]})
        elif m.role == "assistant" and m.tool_calls:
            content: list[dict[str, Any]] = []
            if m.content:
                content.append({"type": "text", "text": m.content})
            content.extend(
                {"type": "tool_use", "id": c.id, "name": c.name, "input": c.arguments}
                for c in m.tool_calls
            )
            out.append({"role": "assistant", "content": content})
        else:
            out.append({"role": m.role, "content": m.content})
    return out


def _final_text(content: list[Any]) -> str:
    """Text of the served answer: only blocks after the last ``fallback`` boundary count."""
    parts: list[str] = []
    for block in content:
        if block.type == "fallback":
            parts = []
        elif block.type == "text":
            parts.append(block.text)
    return "".join(parts)


class AnthropicProvider:
    name = "anthropic"

    def __init__(self, settings: Settings, model: str | None = None) -> None:
        self.settings = settings
        self.model = model or DEFAULT_MODEL
        # With no explicit key the SDK resolves ANTHROPIC_API_KEY / ANTHROPIC_AUTH_TOKEN / an
        # `ant auth login` profile from the environment.
        kwargs: dict[str, Any] = {}
        if settings.anthropic_api_key:
            kwargs["api_key"] = settings.anthropic_api_key
        self._client_kwargs = kwargs
        self._client: anthropic.AsyncAnthropic | None = None

    @property
    def client(self) -> anthropic.AsyncAnthropic:
        if self._client is None:
            try:
                self._client = anthropic.AsyncAnthropic(**self._client_kwargs)
            except Exception as exc:  # missing credentials surface here on some SDK versions
                raise LLMError(
                    "Anthropic credentials are not configured (set ANTHROPIC_API_KEY).",
                    code="llm_auth",
                ) from exc
        return self._client

    def available_models(self) -> list[str]:
        return MODELS if self.model in MODELS else [self.model, *MODELS]

    def _use_fallback(self) -> bool:
        return self.settings.anthropic_refusal_fallback and self.model in FALLBACK_MODELS

    def _request(
        self,
        messages: list[Message],
        system: str | None,
        response_format: JsonSchemaFormat | None,
        max_tokens: int,
        tools: list[ToolSpec] | None = None,
    ) -> dict[str, Any]:
        params: dict[str, Any] = {
            "model": self.model,
            "max_tokens": max_tokens,
            "messages": _to_anthropic_messages(messages),
        }
        if system:
            params["system"] = system
        output_config: dict[str, Any] = {}
        if self.settings.anthropic_effort:
            output_config["effort"] = self.settings.anthropic_effort
        if response_format is not None:
            output_config["format"] = {"type": "json_schema", "schema": response_format.schema}
        if output_config:
            params["output_config"] = output_config
        if tools:
            params["tools"] = [
                {"name": t.name, "description": t.description, "input_schema": t.parameters}
                for t in tools
            ]
        if self._use_fallback():
            params["betas"] = [FALLBACK_BETA]
            params["fallbacks"] = "default"
        return params

    @staticmethod
    def _wrap_error(exc: Exception) -> LLMError:
        if isinstance(exc, anthropic.AuthenticationError | anthropic.PermissionDeniedError):
            return LLMError("Anthropic rejected the credentials.", code="llm_auth")
        if isinstance(exc, anthropic.RateLimitError):
            return LLMError("Anthropic rate limit reached; retry shortly.", code="llm_rate_limited")
        if isinstance(exc, anthropic.APIConnectionError):
            return LLMError("Could not reach the Anthropic API.", code="llm_unavailable")
        if isinstance(exc, anthropic.APIStatusError):
            return LLMError(f"Anthropic API error ({exc.status_code}).", code="llm_error")
        return LLMError(f"Anthropic request failed: {exc}", code="llm_error")

    async def chat(
        self,
        messages: list[Message],
        *,
        system: str | None = None,
        tools: list[ToolSpec] | None = None,
        response_format: JsonSchemaFormat | None = None,
        max_tokens: int | None = None,
    ) -> ChatResponse:
        params = self._request(messages, system, response_format, max_tokens or 16000, tools)
        try:
            if "fallbacks" in params:
                response = await self.client.beta.messages.create(**params)
            else:
                response = await self.client.messages.create(**params)
        except anthropic.AnthropicError as exc:
            raise self._wrap_error(exc) from exc
        calls = [
            ToolCall(id=b.id, name=b.name, arguments=dict(b.input))
            for b in response.content
            if b.type == "tool_use"
        ]
        return ChatResponse(
            text=_final_text(response.content),
            model=response.model,
            stop_reason=_STOP_REASONS.get(response.stop_reason, "end"),
            tool_calls=calls,
            usage=Usage(response.usage.input_tokens, response.usage.output_tokens),
        )

    async def stream(
        self,
        messages: list[Message],
        *,
        system: str | None = None,
        response_format: JsonSchemaFormat | None = None,
        max_tokens: int | None = None,
    ) -> AsyncIterator[StreamChunk]:
        params = self._request(
            messages, system, response_format, max_tokens or self.settings.llm_max_output_tokens
        )
        try:
            manager = (
                self.client.beta.messages.stream(**params)
                if "fallbacks" in params
                else self.client.messages.stream(**params)
            )
            async with manager as stream:
                async for event in stream:
                    if (
                        event.type == "content_block_start"
                        and event.content_block.type == "fallback"
                    ):
                        yield StreamChunk(type="reset")
                    elif event.type == "content_block_delta" and event.delta.type == "text_delta":
                        yield StreamChunk(type="text", text=event.delta.text)
                final = await stream.get_final_message()
        except anthropic.AnthropicError as exc:
            raise self._wrap_error(exc) from exc
        yield StreamChunk(
            type="done",
            stop_reason=_STOP_REASONS.get(final.stop_reason, "end"),
            usage=Usage(final.usage.input_tokens, final.usage.output_tokens),
            model=final.model,
        )
