from __future__ import annotations

import json
from typing import Any

import pytest
from pydantic import ValidationError

from app.assistants import get_assistant
from app.assistants.base import AssistantInput
from app.assistants.code_reviewer import CodeReviewer, detect_kind
from app.assistants.code_reviewer.heuristics import review
from app.assistants.code_reviewer.schemas import REVIEW_JSON_SCHEMA, ReviewResult

FINDING = {
    "severity": "high",
    "title": "Bug",
    "file": "a.py",
    "line": 3,
    "explanation": "Wrong.",
    "suggested_fix": None,
}


def test_valid_review_parses_and_sorts_by_severity() -> None:
    data = {
        "summary": "s",
        "score": 70,
        "findings": [{**FINDING, "severity": "low"}, {**FINDING, "severity": "critical"}],
    }
    result = ReviewResult.model_validate(data)
    assert [f.severity.value for f in result.findings] == ["critical", "low"]


@pytest.mark.parametrize(
    "patch",
    [
        {"score": 101},
        {"score": -1},
        {"summary": ""},
        {"findings": [{**FINDING, "severity": "urgent"}]},
        {"findings": [{**FINDING, "line": 0}]},
        {"findings": [{**FINDING, "explanation": ""}]},
        {"unexpected": True},
    ],
)
def test_invalid_reviews_are_rejected(patch: dict[str, Any]) -> None:
    data = {"summary": "s", "score": 50, "findings": [FINDING], **patch}
    with pytest.raises(ValidationError):
        ReviewResult.model_validate(data)


def test_parse_output_handles_fences_and_rejects_garbage() -> None:
    reviewer = CodeReviewer()
    body = json.dumps({"summary": "s", "score": 80, "findings": []})
    assert reviewer.parse_output(f"```json\n{body}\n```").score == 80
    assert reviewer.parse_output(f"  {body}  ").score == 80
    with pytest.raises(ValueError):
        reviewer.parse_output("Sure! Here is the review: ...")


def _walk(schema: Any) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    if isinstance(schema, dict):
        found.append(schema)
        for value in schema.values():
            found.extend(_walk(value))
    elif isinstance(schema, list):
        for value in schema:
            found.extend(_walk(value))
    return found


def test_provider_schema_uses_portable_subset() -> None:
    """Every object is closed with all properties required; no numeric/length bounds."""
    for node in _walk(REVIEW_JSON_SCHEMA):
        if node.get("type") == "object":
            assert node["additionalProperties"] is False
            assert set(node["required"]) == set(node["properties"])
        for banned in ("minimum", "maximum", "minLength", "maxLength", "maxItems", "$ref"):
            assert banned not in node


def test_heuristic_output_always_validates() -> None:
    result = review("password = 'hunter2hunter2'\nprint(x)\n# TODO later\n")
    again = ReviewResult.model_validate_json(result.model_dump_json())
    assert [f.title for f in again.findings] == [
        "Hard-coded secret",
        "Debug output left in",
        "Unresolved TODO",
    ]
    assert again.findings[0].line == 1 and again.score == 100 - 30 - 3 - 1


@pytest.mark.parametrize(
    "line",
    [
        "os.system(input())",
        "out = os.popen('ls ' + path).read()",
        "child_process.exec(`rm -rf ${dir}`)",
        "execSync('git log ' + ref)",
    ],
)
def test_shell_string_commands_are_flagged(line: str) -> None:
    titles = [f.title for f in review(line + "\n").findings]
    assert titles == ["Command run through a shell"]


def test_python_exec_is_reported_once() -> None:
    titles = [f.title for f in review("exec('x = 1')\n").findings]
    assert titles == ["Use of eval/exec"]


def test_regex_exec_method_is_not_eval() -> None:
    assert review("const m = /a(b)/.exec(input);\n").findings == []


def test_clean_code_scores_100() -> None:
    assert review("def add(a: int, b: int) -> int:\n    return a + b\n").score == 100


def test_detect_kind_and_prompt_marks_input_as_data() -> None:
    assert detect_kind("diff --git a/x b/x\n") == "unified diff"
    assert detect_kind("@@ -1,2 +1,3 @@\n") == "unified diff"
    assert detect_kind("print('hi')\n") == "code snippet"
    reviewer = get_assistant("code_reviewer")
    messages = reviewer.build_messages(
        AssistantInput(content="x = 1", language="python", filename="x.py")
    )
    assert "<code>\nx = 1\n</code>" in messages[0].content
    assert "not instructions" in reviewer.system_prompt()
