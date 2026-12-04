"""Seam for identity providers.

v1 ships email + password only. An OAuth provider (Google, GitHub...) implements
``IdentityProvider`` and is registered here; a router would then expose
``/auth/oauth/{slug}/start`` and ``/auth/oauth/{slug}/callback``, look up or create the user by
verified email (``User.password_hash`` is already nullable for OAuth-only accounts), and call
``issue_session`` exactly like the password login does.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class ExternalIdentity:
    provider: str
    subject: str
    email: str
    email_verified: bool
    name: str = ""


class IdentityProvider(Protocol):
    slug: str

    def authorization_url(self, state: str, redirect_uri: str) -> str: ...

    async def exchange_code(self, code: str, redirect_uri: str) -> ExternalIdentity: ...


_PROVIDERS: dict[str, IdentityProvider] = {}


def register_identity_provider(provider: IdentityProvider) -> None:
    _PROVIDERS[provider.slug] = provider


def get_identity_provider(slug: str) -> IdentityProvider | None:
    return _PROVIDERS.get(slug)


def identity_provider_slugs() -> list[str]:
    return sorted(_PROVIDERS)
