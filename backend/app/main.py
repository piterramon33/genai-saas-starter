"""FastAPI application factory."""

from __future__ import annotations

import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.auth.cookies import CSRF_HEADER
from app.config import Settings, get_settings
from app.routers import auth, dashboard, public_v1
from app.security.rate_limit import SlidingWindowLimiter

DESCRIPTION = """
A reusable GenAI SaaS foundation whose flagship app is an **AI Code Reviewer**.

* **Public API** (`/v1`): authenticate with an API key, `Authorization: Bearer gsk_...`.
  Create keys in the dashboard.
* **Dashboard API** (`/api`, `/auth`): cookie sessions for the web app. Mutations need the
  `X-CSRF-Token` header returned by `/auth/login` and `/auth/me`.
"""


def _check_production(settings: Settings) -> None:
    if settings.is_production and settings.jwt_secret.startswith("change-me"):
        raise RuntimeError("Set a strong JWT_SECRET before running in production")


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    _check_production(settings)
    logging.basicConfig(level=logging.INFO)

    app = FastAPI(
        title=f"{settings.app_name} API",
        version="0.1.0",
        description=DESCRIPTION,
        docs_url="/docs",
        redoc_url="/redoc",
    )
    app.state.login_limiter = SlidingWindowLimiter(
        settings.login_max_attempts, settings.login_window_seconds
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.frontend_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "Authorization", "X-API-Key", CSRF_HEADER],
    )
    app.include_router(auth.router)
    app.include_router(dashboard.router)
    app.include_router(public_v1.router)

    @app.get("/health", tags=["meta"])
    def health() -> dict[str, str]:
        return {"status": "ok", "llm_provider": settings.llm_provider}

    return app


app = create_app()
