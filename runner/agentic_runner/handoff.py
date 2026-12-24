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


REFS_GUIDANCE = "Comece pelos arquivos listados; leia outros só se precisar."
_CHANGE_LABELS = {"created": "criado", "modified": "modificado", "deleted": "removido"}
_CHECK_LABELS = {"passed": "passou", "failed": "falhou", "not_run": "não executado"}


def _with_note(line: str, ref: dict[str, Any]) -> str:
    note = ref.get("note")
    return f"{line} — {note}" if note else line


def _changed_line(ref: dict[str, Any]) -> str:
    if ref.get("change") == "renamed":
        return _with_note(f"- {ref['previous_path']} → {ref['path']} (renomeado)", ref)
    label = _CHANGE_LABELS.get(ref.get("change") or "")
    return _with_note(f"- {ref['path']}" + (f" ({label})" if label == "removido" else ""), ref)


def render_refs(refs: dict[str, Any] | None) -> str | None:
    """The "### Referências" block of a handoff, or None when there is nothing to point at."""
    if not refs:
        return None
    files = refs.get("files") or []
    changed = [f for f in files if f.get("access") == "changed"]
    read = [f for f in files if f.get("access") != "changed"]
    commits = refs.get("commits") or []
    checks = refs.get("checks") or []
    groups: list[str] = []
    if changed:
        groups.append("#### Alterados\n" + "\n".join(_changed_line(f) for f in changed))
    if read:
        groups.append("#### Lidos e relevantes\n" + "\n".join(_with_note(f"- {f['path']}", f) for f in read))
    if commits:
        groups.append("#### Commits\n" + "\n".join(_with_note(f"- {c['sha'][:7]}", c) for c in commits))
    if refs.get("pr_url"):
        groups.append(f"#### Pull request\n- {refs['pr_url']}")
    if checks:
        lines = [_with_note(f"- {c['name']}: {_CHECK_LABELS.get(c['result'], c['result'])}", c) for c in checks]
        groups.append("#### Testes e lint\n" + "\n".join(lines))
    if not groups:
        return None
    return "\n\n".join(["### Referências", REFS_GUIDANCE, *groups])


def render_handoff(handoff: dict[str, Any]) -> str:
    """Prompt section of a consumed handoff (`DispatchHandoff`: column name, content and optional refs)."""
    content = handoff["content"]
    parts = [f"## Handoff da coluna {handoff.get('column_name') or handoff['column_key']}"]
    for field, title in SECTIONS:
        if field == "summary":
            body = content["summary"]
        else:
            body = "\n".join(f"- {item}" for item in content[field]) or "(nenhum)"
        parts.append(f"### {title}\n{body}")
    if refs := render_refs(handoff.get("refs")):
        parts.append(refs)
    return "\n\n".join(parts)
