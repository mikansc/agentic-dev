"""Handoff between Kanban columns (feature 027, protocol 5; references: epic 3d19367b, D4).

The last agent of a producing column ends its answer with a `<handoff>{json}</handoff>` block; the
runner extracts and validates it here, stdlib only. The cloud validates the same content again with
Pydantic (`backend/app/schemas/handoff.py`); both run the format cases of `contracts/handoff-cases.json`.

The optional `refs` key holds pointers only (`files[{path, note}]`, `checks[{name, result, note}]`). Their
format is checked here exactly as `AgentHandoffRefs` does; their existence (a tracked file of the repository,
or one the column removed or renamed) is checked by `check_existence`, which only the Runner can do.
"""

import json
import posixpath
import re
from dataclasses import dataclass, field
from typing import Any

HANDOFF_BLOCK = re.compile(r"<handoff>(.*?)</handoff>", re.S)
LIST_FIELDS = ("decisions", "pending", "risks")

REF_NOTE_MAX = 200
REF_PATH_MAX = 1024
REF_CHECK_NAME_MAX = 200
CHECK_RESULTS = ("passed", "failed", "not_run")
HANDOFF_NOTE_TRUNCATED = "handoff_note_truncated"

_DRIVE_LETTER = re.compile(r"^[A-Za-z]:")
_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")

HANDOFF_INSTRUCTION = """## Handoff
The next Kanban column will receive a summary of this column's work. End your answer with exactly one
block in this format (valid JSON; the four text keys are required and the lists may be empty; `refs` is optional):

<handoff>{"summary": "What was done, in a few sentences.", "decisions": ["…"], "pending": ["…"], "risks": ["…"], "refs": {"files": [{"path": "src/app.py", "note": "why it matters"}], "checks": [{"name": "pytest", "result": "passed", "note": "optional"}]}}</handoff>

`refs` are only pointers for the next column, never content, snippets, diffs or logs:
- `files`: the files you changed and the files you read that matter, as paths relative to the repository root,
  each with a short note (at most 200 characters) saying why it matters. Only files tracked by git in this
  repository; no directories, absolute paths or files of other repositories. Files this column removed or
  renamed are fine.
- `checks`: the tests and lint you ran, with `name` and `result` (`passed`, `failed` or `not_run`).
Omit `refs`, or leave its lists empty, when there is nothing to point at."""

# Section titles of a consumed handoff, in the order they are shown.
SECTIONS = (("summary", "Resumo"), ("decisions", "Decisões"), ("pending", "Pendências"), ("risks", "Riscos"))


class HandoffError(Exception):
    """The answer has no valid handoff block; the message says why."""


@dataclass(frozen=True)
class RefProblem:
    """One invalid reference. `kind` is the discard reason: `format`, `existence` or `unverifiable`.

    `field` is the contract's reason for a format problem (`path`, `name`, `result`, `files`...); `item` says
    which reference (`files[0]`); `message` is for the agent (English) and `message_pt` for the operator.
    """

    kind: str
    field: str
    item: str
    message: str
    message_pt: str


@dataclass
class ExtractedHandoff:
    """What `extract_handoff` found: the text content, the agent's references when their format is valid
    (normalized; `None` when absent, empty or invalid), the format problems and whether a note was cut."""

    content: dict[str, Any]
    refs: dict[str, Any] | None = None
    problems: list[RefProblem] = field(default_factory=list)
    truncated: bool = False

    def payload(self) -> dict[str, Any]:
        """The `handoff` of AGENT_RUN_FINISHED: the content, plus `refs` when there are any."""
        return {**self.content, "refs": self.refs} if self.refs else dict(self.content)


def _text(value: Any, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise HandoffError(f"field '{field_name}' missing or invalid")
    return value.strip()


_PATH_PT = {
    "path is empty": "caminho vazio",
    "path is too long": "caminho longo demais",
    "path has control characters": "caminho com caracteres de controle",
    "path has a backslash": "caminho com barra invertida",
    "path is absolute": "caminho absoluto",
    "path leaves the repository root": "caminho fora do repositório",
}


def normalize_ref_path(value: str) -> str:
    """Same rules as the backend's `normalize_ref_path`: a relative POSIX path inside the repository root.

    Returns the normalized path (`a/./b` -> `a/b`, `a/../b` -> `b`); raises ValueError otherwise."""
    path = value.strip()
    if not path:
        raise ValueError("path is empty")
    if len(path) > REF_PATH_MAX:
        raise ValueError("path is too long")
    if _CONTROL_CHARS.search(path):
        raise ValueError("path has control characters")
    if "\\" in path:
        raise ValueError("path has a backslash")
    if path.startswith("/") or _DRIVE_LETTER.match(path):
        raise ValueError("path is absolute")
    normalized = posixpath.normpath(path)
    if normalized in (".", "..") or normalized.startswith("../"):
        raise ValueError("path leaves the repository root")
    return normalized


def _problem(field_name: str, item: str, message: str, message_pt: str) -> RefProblem:
    return RefProblem("format", field_name, item, message, message_pt)


def _note(raw: dict[str, Any], item: str, problems: list[RefProblem], cut: list[bool]) -> str | None:
    value = raw.get("note")
    if value is None:
        return None
    if not isinstance(value, str):
        problems.append(_problem("note", item, "note must be a string", "nota não é um texto"))
        return None
    note = value.strip()
    if not note:
        return None
    if len(note) > REF_NOTE_MAX:
        cut.append(True)
        return note[:REF_NOTE_MAX]
    return note


def _file(raw: Any, item: str, problems: list[RefProblem], cut: list[bool]) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        problems.append(_problem("files", item, "must be an object {path, note}", "não é um objeto {path, note}"))
        return None
    before = len(problems)
    path = raw.get("path")
    normalized: str | None = None
    if not isinstance(path, str):
        problems.append(_problem("path", item, "path must be a string", "caminho ausente ou não é um texto"))
    else:
        try:
            normalized = normalize_ref_path(path)
        except ValueError as exc:
            problems.append(_problem("path", item, str(exc), _PATH_PT.get(str(exc), str(exc))))
    note = _note(raw, item, problems, cut)
    return None if len(problems) > before or normalized is None else {"path": normalized, "note": note}


def _check(raw: Any, item: str, problems: list[RefProblem], cut: list[bool]) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        problems.append(_problem("checks", item, "must be an object {name, result, note}", "não é um objeto {name, result, note}"))
        return None
    before = len(problems)
    name = raw.get("name")
    clean: str | None = None
    if not isinstance(name, str):
        problems.append(_problem("name", item, "name must be a string", "nome ausente ou não é um texto"))
    else:
        clean = name.strip()
        if not clean or len(clean) > REF_CHECK_NAME_MAX:
            problems.append(_problem("name", item, "name must have 1 to 200 characters", "nome vazio ou acima de 200 caracteres"))
    result = raw.get("result")
    if result not in CHECK_RESULTS or not isinstance(result, str):
        problems.append(_problem("result", item, "result must be passed, failed or not_run", "resultado deve ser passou, falhou ou não executado"))
    note = _note(raw, item, problems, cut)
    if len(problems) > before:
        return None
    return {"name": clean, "result": result, "note": note}


def parse_refs(raw: Any) -> tuple[dict[str, Any] | None, list[RefProblem], bool]:
    """Format check of the `refs` key, equal to the backend's `AgentHandoffRefs`: (normalized refs or None,
    problems, whether a note was cut). Unknown keys are dropped; empty lists mean no references."""
    if raw is None:
        return None, [], False
    if not isinstance(raw, dict):
        return None, [_problem("refs", "refs", "refs must be an object", "refs não é um objeto")], False
    problems: list[RefProblem] = []
    cut: list[bool] = []
    files: list[dict[str, Any]] = []
    checks: list[dict[str, Any]] = []
    for key, parse, out in (("files", _file, files), ("checks", _check, checks)):
        items = raw.get(key, [])
        if not isinstance(items, list):
            problems.append(_problem(key, key, f"{key} must be a list", f"{key} não é uma lista"))
            continue
        for index, entry in enumerate(items):
            if (parsed := parse(entry, f"{key}[{index}]", problems, cut)) is not None:
                out.append(parsed)
    if problems:
        return None, problems, False
    if not files and not checks:
        return None, [], False
    return {"files": files, "checks": checks}, [], bool(cut)


def extract_handoff(output: str) -> ExtractedHandoff:
    """The last handoff block of `output`: text content (strings stripped, extra keys dropped) and the agent's
    references. Raises HandoffError when the text is invalid; invalid references do not raise, they come back
    in `problems` so the caller can ask for one correction together with the text's."""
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
    for list_field in LIST_FIELDS:
        items = data.get(list_field)
        if not isinstance(items, list):
            raise HandoffError(f"field '{list_field}' missing or invalid")
        content[list_field] = [_text(item, list_field) for item in items]
    refs, problems, truncated = parse_refs(data.get("refs"))
    return ExtractedHandoff(content, refs, problems, truncated)


def removed_paths(system_refs: dict[str, Any] | None) -> set[str]:
    """Paths the column removed or renamed away, from the Runner's survey (`handoff_system_refs`)."""
    removed: set[str] = set()
    for entry in (system_refs or {}).get("files") or []:
        if entry.get("change") == "deleted":
            removed.add(entry["path"])
        elif entry.get("change") == "renamed" and entry.get("previous_path"):
            removed.add(entry["previous_path"])
    return removed


def check_existence(refs: dict[str, Any], tracked: set[str], removed: set[str]) -> list[RefProblem]:
    """Each referenced file must be tracked by git at the end of the column or appear as removed/renamed in the
    diff. Folders, untracked, missing and other repositories' files are not."""
    problems: list[RefProblem] = []
    for index, entry in enumerate(refs.get("files") or []):
        path = entry["path"]
        if path in tracked or path in removed:
            continue
        problems.append(
            RefProblem(
                "existence",
                "path",
                f"files[{index}]",
                f"'{path}' is not a file tracked by git in this repository",
                f"'{path}' não é um arquivo versionado deste repositório",
            )
        )
    return problems


def describe_problems(problems: list[RefProblem], *, portuguese: bool = False, limit: int = 3) -> str:
    """The problems as one sentence: for the agent's retry prompt (English) or the operator (pt-BR)."""
    shown = [f"{p.item}: {p.message_pt if portuguese else p.message}" for p in problems[:limit]]
    more = len(problems) - limit
    if more > 0:
        shown.append(f"+{more} outras" if portuguese else f"+{more} more")
    return "; ".join(shown)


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
