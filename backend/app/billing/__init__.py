"""Billing seam. The core ships no payment integration.

A billing integration (e.g. Stripe) implements ``BillingProvider`` and is installed with
``set_billing_provider``. Plans already carry ``price_cents`` and ``external_price_id``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from app.models import Plan, User


class BillingNotConfiguredError(Exception):
    pass


@dataclass(frozen=True)
class CheckoutSession:
    url: str
    external_id: str


class BillingProvider(Protocol):
    name: str

    def create_checkout_session(
        self, user: User, plan: Plan, return_url: str
    ) -> CheckoutSession: ...

    def create_portal_session(self, user: User, return_url: str) -> str: ...

    def handle_webhook(self, payload: bytes, signature: str) -> None: ...


class NoBillingProvider:
    name = "none"

    def create_checkout_session(self, user: User, plan: Plan, return_url: str) -> CheckoutSession:
        raise BillingNotConfiguredError("Billing is not configured")

    def create_portal_session(self, user: User, return_url: str) -> str:
        raise BillingNotConfiguredError("Billing is not configured")

    def handle_webhook(self, payload: bytes, signature: str) -> None:
        raise BillingNotConfiguredError("Billing is not configured")


_provider: BillingProvider = NoBillingProvider()


def get_billing_provider() -> BillingProvider:
    return _provider


def set_billing_provider(provider: BillingProvider) -> None:
    global _provider
    _provider = provider
