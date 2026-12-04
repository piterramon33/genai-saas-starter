"""Assistant registry: maps a slug to an assistant implementation."""

from __future__ import annotations

from app.assistants.base import Assistant

_ASSISTANTS: dict[str, Assistant] = {}


def register_assistant(assistant: Assistant) -> None:
    _ASSISTANTS[assistant.slug] = assistant


def get_assistant(slug: str) -> Assistant:
    try:
        return _ASSISTANTS[slug]
    except KeyError as exc:
        raise KeyError(f"Unknown assistant '{slug}'") from exc


def list_assistants() -> list[Assistant]:
    return list(_ASSISTANTS.values())


def _register_builtins() -> None:
    from app.assistants.code_reviewer import CodeReviewer

    register_assistant(CodeReviewer())


_register_builtins()
