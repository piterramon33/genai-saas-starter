"""OpenAI provider (Chat Completions) and Ollama (via its OpenAI-compatible ``/v1`` endpoint)."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Any

import openai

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

_FINISH: dict[str | None, StopReason] = {
    "stop": "end",
    "length": "max_tokens",
    "tool_calls": "tool_use",
    "function_call": "tool_use",
    "content_filter": "refusal",
}


def _to_openai_messages(messages: list[Message], system: str | None) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    if system:
        out.append({"role": "system", "content": system})
    for m in messages:
        if m.role == "tool":
            out.append({"role": "tool", "tool_call_id": m.tool_call_id, "content": m.content})
        elif m.role == "assistant" and m.tool_calls:
            out.append(
                {
                    "role": "assistant",
                    "content": m.content or None,
                    "tool_calls": [
                        {
                            "id": c.id,
                            "type": "function",
                            "function": {"name": c.name, "arguments": json.dumps(c.arguments)},
                        }
                        for c in m.tool_calls
                    ],
                }
            )
        else:
            out.append({"role": m.role, "content": m.content})
    return out


def _parse_arguments(raw: str | None) -> dict[str, Any]:
    try:
        value = json.loads(raw or "{}")
    except json.JSONDecodeError:
        return {"_raw": raw}
    return value if isinstance(value, dict) else {"_value": value}


class OpenAIProvider:
    name = "openai"
    default_model = "gpt-5"
    models: tuple[str, ...] = ("gpt-5", "gpt-5-mini")
    max_tokens_param = "max_completion_tokens"
    native_json_schema = True

    def __init__(self, settings: Settings, model: str | None = None) -> None:
        self.settings = settings
        self.model = model or self.default_model
        self._client: openai.AsyncOpenAI | None = None

    def _make_client(self) -> openai.AsyncOpenAI:
        if not self.settings.openai_api_key:
            raise LLMError("OPENAI_API_KEY is not set.", code="llm_auth")
        return openai.AsyncOpenAI(
            api_key=self.settings.openai_api_key, base_url=self.settings.openai_base_url
        )

    @property
    def client(self) -> openai.AsyncOpenAI:
        if self._client is None:
            self._client = self._make_client()
        return self._client

    def available_models(self) -> list[str]:
        return list(self.models) if self.model in self.models else [self.model, *self.models]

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
            "messages": _to_openai_messages(messages, system),
            self.max_tokens_param: max_tokens,
        }
        if response_format is not None:
            if self.native_json_schema:
                params["response_format"] = {
                    "type": "json_schema",
                    "json_schema": {
                        "name": response_format.name,
                        "schema": response_format.schema,
                        "strict": True,
                    },
                }
            else:
                params["response_format"] = {"type": "json_object"}
        if tools:
            params["tools"] = [
                {
                    "type": "function",
                    "function": {
                        "name": t.name,
                        "description": t.description,
                        "parameters": t.parameters,
                    },
                }
                for t in tools
            ]
        return params

    def _wrap_error(self, exc: Exception) -> LLMError:
        label = self.name.capitalize()
        if isinstance(exc, openai.AuthenticationError | openai.PermissionDeniedError):
            return LLMError(f"{label} rejected the credentials.", code="llm_auth")
        if isinstance(exc, openai.RateLimitError):
            return LLMError(f"{label} rate limit reached; retry shortly.", code="llm_rate_limited")
        if isinstance(exc, openai.APIConnectionError):
            return LLMError(f"Could not reach the {label} API.", code="llm_unavailable")
        if isinstance(exc, openai.APIStatusError):
            return LLMError(f"{label} API error ({exc.status_code}).", code="llm_error")
        return LLMError(f"{label} request failed: {exc}", code="llm_error")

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
            response = await self.client.chat.completions.create(**params)
        except openai.OpenAIError as exc:
            raise self._wrap_error(exc) from exc
        choice = response.choices[0]
        calls = [
            ToolCall(
                id=c.id, name=c.function.name, arguments=_parse_arguments(c.function.arguments)
            )
            for c in (choice.message.tool_calls or [])
            if c.type == "function"
        ]
        usage = response.usage
        return ChatResponse(
            text=choice.message.content or "",
            model=response.model,
            stop_reason=_FINISH.get(choice.finish_reason, "end"),
            tool_calls=calls,
            usage=Usage(usage.prompt_tokens, usage.completion_tokens) if usage else Usage(),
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
        stop: StopReason = "end"
        usage = Usage()
        model = self.model
        try:
            stream = await self.client.chat.completions.create(
                **params, stream=True, stream_options={"include_usage": True}
            )
            async for chunk in stream:
                model = chunk.model or model
                if chunk.usage:
                    usage = Usage(chunk.usage.prompt_tokens, chunk.usage.completion_tokens)
                for choice in chunk.choices:
                    if choice.delta and choice.delta.content:
                        yield StreamChunk(type="text", text=choice.delta.content)
                    if choice.finish_reason:
                        stop = _FINISH.get(choice.finish_reason, "end")
        except openai.OpenAIError as exc:
            raise self._wrap_error(exc) from exc
        yield StreamChunk(type="done", stop_reason=stop, usage=usage, model=model)


class OllamaProvider(OpenAIProvider):
    """Local models through Ollama's OpenAI-compatible API (no key needed)."""

    name = "ollama"
    default_model = "qwen2.5-coder:7b"
    models: tuple[str, ...] = ("qwen2.5-coder:7b", "llama3.1:8b")
    max_tokens_param = "max_tokens"
    native_json_schema = False  # JSON mode; the reviewer validates the shape with Pydantic

    def _make_client(self) -> openai.AsyncOpenAI:
        base = self.settings.ollama_base_url.rstrip("/")
        return openai.AsyncOpenAI(api_key="ollama", base_url=f"{base}/v1")
