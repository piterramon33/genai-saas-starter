"""Application settings, loaded from environment variables (and an optional .env file)."""

from __future__ import annotations

from functools import lru_cache
from typing import Annotated, Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # --- App ---------------------------------------------------------------
    app_name: str = "GenAI SaaS Starter"
    environment: Literal["development", "test", "production"] = "development"
    database_url: str = "postgresql+psycopg://saas:saas@localhost:5432/saas"
    frontend_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:3000"]
    )

    # --- Auth --------------------------------------------------------------
    # Must be overridden in production (startup refuses the default there). Min 32 characters.
    jwt_secret: str = "change-me-in-development-only-0123456789abcdef"  # noqa: S105
    jwt_algorithm: str = "HS256"
    access_token_ttl_seconds: int = 15 * 60
    refresh_token_ttl_seconds: int = 7 * 24 * 60 * 60
    cookie_secure: bool = True
    cookie_domain: str | None = None
    login_max_attempts: int = 5
    login_window_seconds: int = 300

    # --- LLM provider ------------------------------------------------------
    llm_provider: str = "anthropic"
    llm_model: str = ""  # empty -> the provider's pinned default
    llm_max_output_tokens: int = 32000
    anthropic_api_key: str | None = None
    anthropic_effort: Literal["low", "medium", "high", "xhigh", "max"] | None = "medium"
    anthropic_refusal_fallback: bool = True
    openai_api_key: str | None = None
    openai_base_url: str | None = None
    gemini_api_key: str | None = None
    ollama_base_url: str = "http://localhost:11434"
    fake_stream_delay_ms: int = 0

    # --- Product limits ----------------------------------------------------
    max_review_input_chars: int = 60_000
    default_plan_slug: str = "free"

    @field_validator("frontend_origins", mode="before")
    @classmethod
    def _split_origins(cls, value: object) -> object:
        if isinstance(value, str) and not value.strip().startswith("["):
            return [v.strip() for v in value.split(",") if v.strip()]
        return value

    @field_validator("anthropic_effort", "llm_model", mode="before")
    @classmethod
    def _blank_to_default(cls, value: object, info: object) -> object:
        if value == "" and getattr(info, "field_name", "") == "anthropic_effort":
            return None
        return value

    @field_validator("jwt_secret")
    @classmethod
    def _check_secret(cls, value: str) -> str:
        if len(value) < 32:
            raise ValueError("JWT_SECRET must be at least 32 characters")
        return value

    @property
    def is_production(self) -> bool:
        return self.environment == "production"


@lru_cache
def get_settings() -> Settings:
    return Settings()
