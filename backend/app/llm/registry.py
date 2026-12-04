"""Provider registry. Extensions (e.g. a Pro package) can call ``register_provider``."""

from __future__ import annotations

from collections.abc import Callable

from app.config import Settings, get_settings
from app.llm.base import LLMError, LLMProvider

ProviderFactory = Callable[[Settings, str | None], LLMProvider]

_FACTORIES: dict[str, ProviderFactory] = {}


def register_provider(name: str, factory: ProviderFactory) -> None:
    _FACTORIES[name] = factory


def provider_names() -> list[str]:
    return sorted(_FACTORIES)


def get_provider(
    name: str | None = None, model: str | None = None, settings: Settings | None = None
) -> LLMProvider:
    """Build a provider. ``model=None`` uses ``LLM_MODEL`` or the provider's pinned default."""
    settings = settings or get_settings()
    name = (name or settings.llm_provider).lower()
    factory = _FACTORIES.get(name)
    if factory is None:
        raise LLMError(f"Unknown LLM provider '{name}'. Known: {', '.join(provider_names())}")
    return factory(settings, model or settings.llm_model or None)


def _register_builtins() -> None:
    # Imports are lazy so optional SDKs (google-genai) are only needed when selected.
    def anthropic_factory(s: Settings, m: str | None) -> LLMProvider:
        from app.llm.anthropic_provider import AnthropicProvider

        return AnthropicProvider(s, m)

    def openai_factory(s: Settings, m: str | None) -> LLMProvider:
        from app.llm.openai_provider import OpenAIProvider

        return OpenAIProvider(s, m)

    def ollama_factory(s: Settings, m: str | None) -> LLMProvider:
        from app.llm.openai_provider import OllamaProvider

        return OllamaProvider(s, m)

    def gemini_factory(s: Settings, m: str | None) -> LLMProvider:
        from app.llm.gemini_provider import GeminiProvider

        return GeminiProvider(s, m)

    def fake_factory(s: Settings, m: str | None) -> LLMProvider:
        from app.llm.fake import FakeProvider

        return FakeProvider(model=m, delay_ms=s.fake_stream_delay_ms)

    register_provider("anthropic", anthropic_factory)
    register_provider("openai", openai_factory)
    register_provider("ollama", ollama_factory)
    register_provider("gemini", gemini_factory)
    register_provider("fake", fake_factory)


_register_builtins()
