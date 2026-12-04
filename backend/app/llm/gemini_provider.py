"""Google Gemini provider, using the ``google-genai`` SDK (install the ``gemini`` extra)."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any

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

DEFAULT_MODEL = "gemini-3.8-flash"
MODELS = ["gemini-3.8-flash"]


def _stop_reason(finish_reason: Any) -> StopReason:
    name = getattr(finish_reason, "name", str(finish_reason or ""))
    if name == "MAX_TOKENS":
        return "max_tokens"
    if name in {"SAFETY", "PROHIBITED_CONTENT", "BLOCKLIST", "SPII", "RECITATION"}:
        return "refusal"
    return "end"


class GeminiProvider:
    name = "gemini"

    def __init__(self, settings: Settings, model: str | None = None) -> None:
        try:
            from google import genai
            from google.genai import types
        except ImportError as exc:  # pragma: no cover - depends on optional extra
            raise LLMError(
                "google-genai is not installed. Install the backend with the 'gemini' extra.",
                code="llm_unavailable",
            ) from exc
        if not settings.gemini_api_key:
            raise LLMError("GEMINI_API_KEY is not set.", code="llm_auth")
        self.settings = settings
        self.model = model or DEFAULT_MODEL
        self._types = types
        self._client = genai.Client(api_key=settings.gemini_api_key)

    def available_models(self) -> list[str]:
        return MODELS if self.model in MODELS else [self.model, *MODELS]

    def _contents(self, messages: list[Message]) -> list[Any]:
        types = self._types
        names_by_call_id: dict[str, str] = {}
        contents: list[Any] = []
        for m in messages:
            if m.role == "assistant":
                parts = [types.Part.from_text(text=m.content)] if m.content else []
                for c in m.tool_calls:
                    names_by_call_id[c.id] = c.name
                    parts.append(types.Part.from_function_call(name=c.name, args=c.arguments))
                contents.append(types.Content(role="model", parts=parts))
            elif m.role == "tool":
                name = names_by_call_id.get(m.tool_call_id or "", "tool")
                part = types.Part.from_function_response(name=name, response={"result": m.content})
                contents.append(types.Content(role="user", parts=[part]))
            else:
                contents.append(
                    types.Content(role="user", parts=[types.Part.from_text(text=m.content)])
                )
        return contents

    def _config(
        self,
        system: str | None,
        response_format: JsonSchemaFormat | None,
        max_tokens: int,
        tools: list[ToolSpec] | None = None,
    ) -> Any:
        types = self._types
        kwargs: dict[str, Any] = {"max_output_tokens": max_tokens}
        if system:
            kwargs["system_instruction"] = system
        if response_format is not None:
            kwargs["response_mime_type"] = "application/json"
            kwargs["response_json_schema"] = response_format.schema
        if tools:
            kwargs["tools"] = [
                types.Tool(
                    function_declarations=[
                        types.FunctionDeclaration(
                            name=t.name,
                            description=t.description,
                            parameters_json_schema=t.parameters,
                        )
                        for t in tools
                    ]
                )
            ]
        return types.GenerateContentConfig(**kwargs)

    @staticmethod
    def _usage(meta: Any) -> Usage:
        if meta is None:
            return Usage()
        return Usage(meta.prompt_token_count or 0, meta.candidates_token_count or 0)

    async def chat(
        self,
        messages: list[Message],
        *,
        system: str | None = None,
        tools: list[ToolSpec] | None = None,
        response_format: JsonSchemaFormat | None = None,
        max_tokens: int | None = None,
    ) -> ChatResponse:
        try:
            response = await self._client.aio.models.generate_content(
                model=self.model,
                contents=self._contents(messages),
                config=self._config(system, response_format, max_tokens or 16000, tools),
            )
        except Exception as exc:
            raise LLMError(f"Gemini request failed: {exc}", code="llm_error") from exc
        calls = [
            ToolCall(id=fc.id or f"call_{i}", name=fc.name or "", arguments=dict(fc.args or {}))
            for i, fc in enumerate(response.function_calls or [])
        ]
        candidate = response.candidates[0] if response.candidates else None
        stop = "tool_use" if calls else _stop_reason(candidate.finish_reason if candidate else None)
        return ChatResponse(
            text=response.text or "" if not calls else "",
            model=self.model,
            stop_reason=stop,
            tool_calls=calls,
            usage=self._usage(response.usage_metadata),
        )

    async def stream(
        self,
        messages: list[Message],
        *,
        system: str | None = None,
        response_format: JsonSchemaFormat | None = None,
        max_tokens: int | None = None,
    ) -> AsyncIterator[StreamChunk]:
        stop: StopReason = "end"
        usage = Usage()
        try:
            async for chunk in await self._client.aio.models.generate_content_stream(
                model=self.model,
                contents=self._contents(messages),
                config=self._config(
                    system, response_format, max_tokens or self.settings.llm_max_output_tokens
                ),
            ):
                if chunk.text:
                    yield StreamChunk(type="text", text=chunk.text)
                if chunk.usage_metadata:
                    usage = self._usage(chunk.usage_metadata)
                if chunk.candidates and chunk.candidates[0].finish_reason:
                    stop = _stop_reason(chunk.candidates[0].finish_reason)
        except LLMError:
            raise
        except Exception as exc:
            raise LLMError(f"Gemini request failed: {exc}", code="llm_error") from exc
        yield StreamChunk(type="done", stop_reason=stop, usage=usage, model=self.model)
