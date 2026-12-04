"""The AI Code Reviewer assistant."""

from __future__ import annotations

import json
import re

from app.assistants.base import AssistantInput
from app.assistants.code_reviewer.heuristics import fake_responder
from app.assistants.code_reviewer.prompts import SYSTEM_PROMPT, build_user_prompt
from app.assistants.code_reviewer.schemas import REVIEW_JSON_SCHEMA, Finding, ReviewResult, Severity
from app.llm.base import JsonSchemaFormat, Message
from app.llm.fake import register_fake_responder

FORMAT_NAME = "code_review"

LANGUAGES = [
    "auto", "python", "typescript", "javascript", "go", "java", "kotlin", "rust", "c", "cpp",
    "csharp", "ruby", "php", "swift", "sql", "shell", "other",
]  # fmt: skip

_FENCE = re.compile(r"^```(?:json)?\s*\n(.*)\n```\s*$", re.DOTALL)


def detect_kind(content: str) -> str:
    head = content.lstrip()[:2000]
    if head.startswith(("diff --git", "--- ", "From ")) or re.search(
        r"^@@ -\d", head, re.MULTILINE
    ):
        return "unified diff"
    return "code snippet"


class CodeReviewer:
    slug = "code_reviewer"
    name = "AI Code Reviewer"
    description = "Reviews a diff or code snippet and returns structured, severity-ranked findings."
    output_model = ReviewResult

    def system_prompt(self) -> str:
        return SYSTEM_PROMPT

    def build_messages(self, data: AssistantInput) -> list[Message]:
        prompt = build_user_prompt(
            data.content, data.language, data.filename, detect_kind(data.content)
        )
        return [Message(role="user", content=prompt)]

    def response_format(self) -> JsonSchemaFormat:
        return JsonSchemaFormat(name=FORMAT_NAME, schema=REVIEW_JSON_SCHEMA)

    def parse_output(self, raw: str) -> ReviewResult:
        text = raw.strip()
        fenced = _FENCE.match(text)
        if fenced:
            text = fenced.group(1)
        return ReviewResult.model_validate(json.loads(text))


register_fake_responder(FORMAT_NAME, fake_responder)

__all__ = ["LANGUAGES", "CodeReviewer", "Finding", "ReviewResult", "Severity", "detect_kind"]
