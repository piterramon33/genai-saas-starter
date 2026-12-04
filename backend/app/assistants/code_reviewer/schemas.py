"""Structured output of the Code Reviewer, validated with Pydantic."""

from __future__ import annotations

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator


class Severity(StrEnum):
    critical = "critical"
    high = "high"
    medium = "medium"
    low = "low"
    info = "info"


class Finding(BaseModel):
    model_config = ConfigDict(extra="forbid")

    severity: Severity
    title: str = Field(min_length=1, max_length=200)
    file: str | None = Field(default=None, max_length=500)
    line: int | None = Field(default=None, ge=1)
    explanation: str = Field(min_length=1)
    suggested_fix: str | None = None


class ReviewResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    summary: str = Field(min_length=1, max_length=4000)
    score: int = Field(ge=0, le=100, description="Overall quality score, 100 = ship it")
    findings: list[Finding] = Field(default_factory=list, max_length=100)

    @field_validator("findings")
    @classmethod
    def _sort_by_severity(cls, findings: list[Finding]) -> list[Finding]:
        order = list(Severity)
        return sorted(findings, key=lambda f: order.index(f.severity))


def _nullable(schema: dict[str, Any]) -> dict[str, Any]:
    return {"anyOf": [schema, {"type": "null"}]}


# Hand-written JSON Schema sent to providers for native structured output. It sticks to the
# subset every provider accepts (no numeric/length bounds, every property required, no extra
# properties); the bounds above are enforced by Pydantic after the response arrives.
REVIEW_JSON_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "summary": {"type": "string", "description": "2-4 sentence overview of the change"},
        "score": {"type": "integer", "description": "Overall quality score from 0 to 100"},
        "findings": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "severity": {"type": "string", "enum": [s.value for s in Severity]},
                    "title": {"type": "string"},
                    "file": _nullable({"type": "string"}),
                    "line": _nullable({"type": "integer"}),
                    "explanation": {"type": "string"},
                    "suggested_fix": _nullable({"type": "string"}),
                },
                "required": ["severity", "title", "file", "line", "explanation", "suggested_fix"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["summary", "score", "findings"],
    "additionalProperties": False,
}
