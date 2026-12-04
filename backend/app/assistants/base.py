"""The assistant interface. The Code Reviewer is the first app module; a research, sales or
support assistant would be another implementation registered in ``registry.py``."""

from __future__ import annotations

from typing import Protocol

from pydantic import BaseModel

from app.llm.base import JsonSchemaFormat, Message


class AssistantInput(BaseModel):
    """Common input: the text to work on plus assistant-specific options."""

    content: str
    language: str = "auto"
    filename: str | None = None


class Assistant(Protocol):
    slug: str
    name: str
    description: str
    output_model: type[BaseModel]

    def system_prompt(self) -> str: ...

    def build_messages(self, data: AssistantInput) -> list[Message]: ...

    def response_format(self) -> JsonSchemaFormat: ...

    def parse_output(self, raw: str) -> BaseModel:
        """Validate the model's raw text. Raises ``pydantic.ValidationError`` or ``ValueError``."""
        ...
