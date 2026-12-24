"""Handoff between Kanban columns (feature 027, protocol 5).

The last agent of a producing column ends its answer with a `<handoff>{json}</handoff>` block; the
runner extracts and validates it here, stdlib only. The cloud validates the same content again with
Pydantic (`backend/app/schemas/handoff.py`); both run the format cases of `contracts/handoff-cases.json` (the runner
tests still read a copy, `tests/fixtures/handoff_cases.json`, until the Runner card migrates it).
"""

import json
import re
from typing import Any

HANDOFF_BLOCK = re.compile(r"<handoff>(.*?)</handoff>", re.S)
LIST_FIELDS = ("decisions", "pending", "risks")

HANDOFF_INSTRUCTION = """## Handoff
The next Kanban column will receive a summary of this column's work. End your answer with exactly one
block in this format (valid JSON, all four keys required, lists may be empty):

<handoff>{"summary": "What was done, in a few sentences.", "decisions": ["…"], "pending": ["…"], "risks": ["…"]}</handoff>"""

# Section titles of a consumed handoff, in the order they are shown.
SECTIONS = (("summary", "Resumo"), ("decisions", "Decisões"), ("pending", "Pendências"), ("risks", "Riscos"))


class HandoffError(Exception):
    """The answer has no valid handoff block; the message says why."""


def _text(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise HandoffError(f"field '{field}' missing or invalid")
    return value.strip()


def extract_handoff(output: str) -> dict[str, Any]:
    """The last handoff block of `output`, with strings stripped and extra keys dropped."""
    blocks = HANDOFF_BLOCK.findall(output)
    if not blocks:
        raise HandoffError("missing <handoff> block")
    try:
        data = json.loads(blocks[-1])
    except json.JSONDecodeError as exc:
        raise HandoffError(f"invalid JSON: {exc.msg}") from exc
    if not isinstance(data, dict):
        raise HandoffError("the block must contain a JSON object")
    content: dict[str, Any] = {"summary": _text(data.get("summary"), "summary")}
    for field in LIST_FIELDS:
        items = data.get(field)
        if not isinstance(items, list):
            raise HandoffError(f"field '{field}' missing or invalid")
        content[field] = [_text(item, field) for item in items]
    return content


def render_handoff(handoff: dict[str, Any]) -> str:
    """Prompt section of a consumed handoff (`DispatchHandoff`: column name and content)."""
    content = handoff["content"]
    parts = [f"## Handoff da coluna {handoff.get('column_name') or handoff['column_key']}"]
    for field, title in SECTIONS:
        if field == "summary":
            body = content["summary"]
        else:
            body = "\n".join(f"- {item}" for item in content[field]) or "(nenhum)"
        parts.append(f"### {title}\n{body}")
    return "\n\n".join(parts)
