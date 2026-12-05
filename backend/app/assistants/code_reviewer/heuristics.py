"""A tiny rule-based reviewer used by the ``fake`` LLM provider.

It makes the offline demo and the test suite produce realistic, deterministic reviews without
calling any model. It is not meant to compete with a real LLM review.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass

from app.assistants.code_reviewer.schemas import Finding, ReviewResult, Severity
from app.llm.base import Message


@dataclass(frozen=True)
class Rule:
    pattern: re.Pattern[str]
    severity: Severity
    title: str
    explanation: str
    fix: str


RULES: list[Rule] = [
    Rule(
        re.compile(r"""(?i)(password|passwd|secret|api_?key|token)\s*[:=]\s*["'][^"']{4,}["']"""),
        Severity.critical,
        "Hard-coded secret",
        "A credential appears to be committed in source code. Anyone with repository access "
        "can read it, and it will live on in git history.",
        "Load it from an environment variable or a secret manager, and rotate the exposed value.",
    ),
    Rule(
        re.compile(
            r"""(?i)(execute|query)\s*\(\s*(f["']|["'].*["']\s*(\+|%)).*(select|insert|update|delete)"""
        ),
        Severity.high,
        "Possible SQL injection",
        "The SQL statement is built with string formatting. Untrusted input can change the query.",
        "Use parameterised queries, e.g. cursor.execute('... WHERE id = %s', (user_id,)).",
    ),
    Rule(
        # Bare calls only: method calls such as regex.exec() or child_process.exec() are not eval.
        re.compile(r"(?<![.\w])(eval|exec)\s*\("),
        Severity.high,
        "Use of eval/exec",
        "Evaluating dynamic code can execute attacker-controlled input.",
        "Parse the data explicitly (e.g. json.loads or ast.literal_eval) instead of evaluating it.",
    ),
    Rule(
        re.compile(r"shell\s*=\s*True"),
        Severity.high,
        "Shell injection risk",
        "Running a subprocess with shell=True lets shell metacharacters in arguments run commands.",
        "Pass the command as a list of arguments and drop shell=True.",
    ),
    Rule(
        re.compile(r"\bos\.(system|popen)\s*\(|\bchild_process\.exec(Sync)?\s*\(|\bexecSync\s*\("),
        Severity.high,
        "Command run through a shell",
        "os.system / os.popen (and Node's exec) hand the whole string to a shell, so any "
        "untrusted part of it can run extra commands.",
        "Use subprocess.run([...]) (or execFile in Node) with an argument list, never a string.",
    ),
    Rule(
        re.compile(r"verify\s*=\s*False"),
        Severity.high,
        "TLS certificate verification disabled",
        "Disabling certificate checks allows man-in-the-middle attacks.",
        "Remove verify=False, or point verify at the correct CA bundle.",
    ),
    Rule(
        re.compile(r"(?i)\b(md5|sha1)\s*\("),
        Severity.medium,
        "Weak hash function",
        "MD5 and SHA-1 are broken for security purposes such as passwords or signatures.",
        "Use SHA-256 for integrity checks and argon2/bcrypt for passwords.",
    ),
    Rule(
        re.compile(r"^\s*except\s*:|except\s+Exception\s*:\s*pass"),
        Severity.medium,
        "Exception swallowed",
        "A broad except hides real errors and makes failures silent and hard to debug.",
        "Catch the specific exception you expect and log or re-raise anything else.",
    ),
    Rule(
        re.compile(r"[=!]=\s*None\b"),
        Severity.low,
        "Comparison to None with ==",
        "Equality can be overridden; identity is the reliable check for None.",
        "Use `is None` / `is not None`.",
    ),
    Rule(
        re.compile(r"^\s*(print\(|console\.log\()"),
        Severity.low,
        "Debug output left in",
        "Print statements in committed code add noise and may leak data into logs.",
        "Remove it, or use the project's logger at an appropriate level.",
    ),
    Rule(
        re.compile(r"(?i)\b(TODO|FIXME|XXX)\b"),
        Severity.info,
        "Unresolved TODO",
        "A TODO marks unfinished work that may be forgotten after merge.",
        "Resolve it, or link it to a tracked issue.",
    ),
]

PENALTY = {
    Severity.critical: 30,
    Severity.high: 15,
    Severity.medium: 8,
    Severity.low: 3,
    Severity.info: 1,
}

_HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@")
_CODE = re.compile(r"<code>\n(.*)\n</code>", re.DOTALL)
_FILENAME = re.compile(r"^Filename: (.+)$", re.MULTILINE)


def _iter_lines(content: str, default_file: str | None) -> list[tuple[str | None, int, str]]:
    """Yield (file, line_number, text) for the lines worth reviewing.

    For a unified diff, only added lines are returned, numbered in the new file.
    """
    lines = content.splitlines()
    is_diff = any(line.startswith(("+++ ", "@@ ")) for line in lines)
    if not is_diff:
        return [(default_file, i, text) for i, text in enumerate(lines, start=1)]

    out: list[tuple[str | None, int, str]] = []
    current_file = default_file
    new_line = 0
    for text in lines:
        if text.startswith("+++ "):
            path = text[4:].strip()
            current_file = path[2:] if path.startswith("b/") else path
            continue
        if text.startswith("--- "):
            continue
        hunk = _HUNK.match(text)
        if hunk:
            new_line = int(hunk.group(1))
            continue
        if text.startswith("+"):
            out.append((current_file, new_line, text[1:]))
            new_line += 1
        elif text.startswith("-"):
            continue
        else:
            new_line += 1
    return out


def review(content: str, filename: str | None = None) -> ReviewResult:
    findings: list[Finding] = []
    for file, line_no, text in _iter_lines(content, filename):
        for rule in RULES:
            if rule.pattern.search(text):
                findings.append(
                    Finding(
                        severity=rule.severity,
                        title=rule.title,
                        file=file,
                        line=line_no,
                        explanation=rule.explanation,
                        suggested_fix=rule.fix,
                    )
                )
                break  # one finding per line keeps the output readable
        if len(findings) >= 25:
            break

    score = max(0, min(100, 100 - sum(PENALTY[f.severity] for f in findings)))
    if not findings:
        summary = (
            "No issues found by the offline rule-based reviewer. The change looks clean; a model "
            "review would also check logic, naming and test coverage."
        )
    else:
        counts: dict[str, int] = {}
        for f in findings:
            counts[f.severity.value] = counts.get(f.severity.value, 0) + 1
        breakdown = ", ".join(f"{n} {sev}" for sev, n in counts.items())
        summary = (
            f"Found {len(findings)} issue(s): {breakdown}. "
            "Address the highest-severity items before merging. "
            "(Generated by the offline fake provider's rule-based reviewer.)"
        )
    return ReviewResult(summary=summary, score=score, findings=findings)


def fake_responder(messages: list[Message], system: str | None) -> str:
    """Responder registered with the fake LLM provider for the ``code_review`` format."""
    prompt = next((m.content for m in reversed(messages) if m.role == "user"), "")
    match = _CODE.search(prompt)
    content = match.group(1) if match else prompt
    name = _FILENAME.search(prompt)
    result = review(content, name.group(1).strip() if name else None)
    return json.dumps(result.model_dump(mode="json"), indent=2)
