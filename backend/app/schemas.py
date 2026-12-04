"""Request and response models for the HTTP API."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.assistants.code_reviewer import LANGUAGES, ReviewResult


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# --- Auth -------------------------------------------------------------------


class SignupRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=10, max_length=128)
    name: str = Field(default="", max_length=200)

    @field_validator("email")
    @classmethod
    def _lower(cls, value: str) -> str:
        return value.lower()


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def _lower(cls, value: str) -> str:
        return value.lower()


class PlanOut(ORMModel):
    slug: str
    name: str
    monthly_review_quota: int


class UserOut(ORMModel):
    id: str
    email: str
    name: str
    default_model: str | None
    plan: PlanOut
    created_at: datetime


class SessionOut(BaseModel):
    """Returned by signup/login/refresh/me. ``csrf_token`` must be sent back in the
    ``X-CSRF-Token`` header on every cookie-authenticated mutation."""

    user: UserOut
    csrf_token: str


class UpdateProfileRequest(BaseModel):
    name: str | None = Field(default=None, max_length=200)
    default_model: str | None = Field(default=None, max_length=100)


# --- Usage ------------------------------------------------------------------


class UsageOut(BaseModel):
    plan: PlanOut
    period_start: datetime
    period_end: datetime
    used: int
    quota: int
    remaining: int
    input_tokens: int
    output_tokens: int


# --- API keys ---------------------------------------------------------------


class CreateApiKeyRequest(BaseModel):
    name: str = Field(min_length=1, max_length=100)


class ApiKeyOut(ORMModel):
    id: str
    name: str
    prefix: str
    created_at: datetime
    last_used_at: datetime | None
    revoked_at: datetime | None


class ApiKeyCreated(ApiKeyOut):
    key: str = Field(description="The full key. Shown once; store it now.")


# --- Reviews ----------------------------------------------------------------


class ReviewRequest(BaseModel):
    content: str = Field(min_length=1, description="A unified diff or a code snippet")
    language: str = Field(default="auto")
    filename: str | None = Field(default=None, max_length=255)
    model: str | None = Field(default=None, max_length=100, description="Override the model")
    stream: bool = Field(default=False, description="Stream tokens as Server-Sent Events")

    @field_validator("language")
    @classmethod
    def _language(cls, value: str) -> str:
        value = value.lower()
        if value not in LANGUAGES:
            raise ValueError(f"language must be one of: {', '.join(LANGUAGES)}")
        return value


class ReviewSummaryOut(ORMModel):
    id: str
    status: str
    source: str
    language: str
    filename: str | None
    provider: str
    model: str
    summary: str | None
    score: int | None
    findings_count: int
    created_at: datetime
    completed_at: datetime | None


class ReviewOut(ReviewSummaryOut):
    input_text: str
    result: ReviewResult | None
    error: str | None
    input_tokens: int
    output_tokens: int


class ReviewPage(BaseModel):
    items: list[ReviewSummaryOut]
    total: int
    limit: int
    offset: int


class OverviewOut(BaseModel):
    usage: UsageOut
    recent_reviews: list[ReviewSummaryOut]


class ModelsOut(BaseModel):
    provider: str
    default_model: str
    models: list[str]
    languages: list[str]


class ErrorOut(BaseModel):
    detail: str | dict[str, Any] | list[Any]
