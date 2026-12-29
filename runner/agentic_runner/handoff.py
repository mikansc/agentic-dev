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
from pathlib import Path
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

# Section titles of a consumed handoff, in the order they are shown; extras follow, by key (`extra_title`).
SECTIONS = (("summary", "Resumo"), ("decisions", "Decisões"), ("pending", "Pendências"), ("risks", "Riscos"))

DEFAULT_FIELDS = ("summary", "decisions", "pending", "risks", "refs")
HANDOFF_EXTRA_TRUNCATED = "handoff_extra_truncated"
HANDOFF_EXTRA_IGNORED = "handoff_extra_ignored"

# Epic 04edd5a0, D2: the ceilings live in contracts/context-limits.json, shared with the backend and the agent form.
# The wheel ships only `agentic_runner`, so the file is read when it sits beside the package (a checkout) and the
# same values are embedded as the fallback; a test keeps both equal.
_LIMITS_PATH = Path(__file__).resolve().parents[2] / "contracts" / "context-limits.json"
_FALLBACK_LIMITS: dict[str, Any] = {
    "schema_version": 1,
    "extra": {
        "max_chars": {"min": 1, "max": 6000, "default": 2000},
        "max_count": 8,
        "key": {"min_length": 2, "max_length": 40, "pattern": "^[a-z][a-z0-9_]*$"},
    },
    "delivery": {"extras_total_max_chars": 24000},
}


def load_limits(path: Path = _LIMITS_PATH) -> dict[str, Any]:
    """The limits of the shared contract; the embedded copy when the file is missing or malformed."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        extra = data["extra"]
        for value in (extra["max_chars"]["min"], extra["max_chars"]["max"], extra["max_chars"]["default"]):
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise ValueError("bad max_chars")
        re.compile(extra["key"]["pattern"])
        int(extra["key"]["min_length"]), int(extra["key"]["max_length"]), int(extra["max_count"])
        loaded: dict[str, Any] = data
        return loaded
    except (OSError, ValueError, KeyError, TypeError):
        fallback: dict[str, Any] = json.loads(json.dumps(_FALLBACK_LIMITS))
        return fallback


LIMITS = load_limits()
_EXTRA_LIMITS = LIMITS["extra"]
EXTRA_MAX_CHARS_DEFAULT: int = _EXTRA_LIMITS["max_chars"]["default"]
EXTRA_MAX_CHARS_MIN: int = _EXTRA_LIMITS["max_chars"]["min"]
EXTRA_MAX_CHARS_MAX: int = _EXTRA_LIMITS["max_chars"]["max"]
EXTRA_MAX_COUNT: int = _EXTRA_LIMITS["max_count"]
_KEY_RE = re.compile(_EXTRA_LIMITS["key"]["pattern"])
_KEY_MIN: int = _EXTRA_LIMITS["key"]["min_length"]
_KEY_MAX: int = _EXTRA_LIMITS["key"]["max_length"]

# What a producing step delivers when its manifest says nothing: every default field, no extras (RF-02).
DEFAULT_PRODUCE: dict[str, Any] = {"default_fields": list(DEFAULT_FIELDS), "extras": []}


def valid_extra_key(key: Any) -> bool:
    return (
        isinstance(key, str)
        and _KEY_MIN <= len(key) <= _KEY_MAX
        and bool(_KEY_RE.match(key))
        and key not in DEFAULT_FIELDS
    )


def normalize_produce(raw: Any) -> dict[str, Any] | None:
    """The `produce` of a step's context manifest as the Runner uses it: default fields in their canonical order and
    extras sorted by key (stable, so equal manifests give equal text). None when `raw` is not an object.

    The backend already validated the manifest; this only guards against a malformed one (invalid extras are dropped)."""
    if not isinstance(raw, dict):
        return None
    declared = raw.get("default_fields")
    fields = [f for f in DEFAULT_FIELDS if f in declared] if isinstance(declared, list) else list(DEFAULT_FIELDS)
    extras: dict[str, dict[str, Any]] = {}
    for entry in raw.get("extras") or []:
        if not isinstance(entry, dict) or not valid_extra_key(entry.get("key")) or entry["key"] in extras:
            continue
        max_chars = entry.get("max_chars", EXTRA_MAX_CHARS_DEFAULT)
        if isinstance(max_chars, bool) or not isinstance(max_chars, int):
            max_chars = EXTRA_MAX_CHARS_DEFAULT
        description = entry.get("description")
        extras[entry["key"]] = {
            "key": entry["key"],
            "description": description.strip() if isinstance(description, str) else "",
            "max_chars": min(max(max_chars, EXTRA_MAX_CHARS_MIN), EXTRA_MAX_CHARS_MAX),
        }
    return {"default_fields": fields, "extras": [extras[k] for k in sorted(extras)][:EXTRA_MAX_COUNT]}


def step_produce(job: dict[str, Any], step: dict[str, Any], last: bool) -> dict[str, Any] | None:
    """What `step` delivers, or None when it is not a producer (epic 04edd5a0, D7).

    A step whose `context_manifest.produce` is set produces it. Without one, the last step of a producing column
    delivers `DEFAULT_PRODUCE` (the backend does not send the manifest yet). `last` says whether `step` closes the chain."""
    manifest = step.get("context_manifest")
    if isinstance(manifest, dict) and (produce := normalize_produce(manifest.get("produce"))) is not None:
        return produce
    return DEFAULT_PRODUCE if job.get("produce_handoff") and last else None


def build_handoff_instruction(produce: dict[str, Any] | None = None) -> str:
    """The delivery instruction, a pure function of `produce` (equal manifests give the same text on any board).

    It lists only the declared fields and extras with their ceilings, forbids plan files and says where files,
    tests and the summary go."""
    spec = normalize_produce(produce if produce is not None else DEFAULT_PRODUCE) or DEFAULT_PRODUCE
    fields: list[str] = spec["default_fields"]
    extras: list[dict[str, Any]] = spec["extras"]
    example: list[str] = ['"summary": "What was done, in a few sentences."']
    lines = ["- `summary` (required text): what this column did and the result, in a few sentences."]
    for name in LIST_FIELDS:
        if name in fields:
            example.append(f'"{name}": ["…"]')
            lines.append(f"- `{name}` (list of texts, may be empty): " + _LIST_HELP[name])
    if "refs" in fields:
        example.append(
            '"refs": {"files": [{"path": "src/app.py", "note": "why it matters"}], '
            '"checks": [{"name": "pytest", "result": "passed", "note": "optional"}]}'
        )
    if extras:
        example.append('"extras": {' + ", ".join(f'"{e["key"]}": "…"' for e in extras) + "}")
    out = [
        "## Handoff",
        "The next Kanban column will receive a summary of this column's work. End your answer with exactly one",
        "block in this format (valid JSON; `summary` is required, the other keys are optional where noted):",
        "",
        f"<handoff>{{{', '.join(example)}}}</handoff>",
        "",
        "Fields:",
        *lines,
    ]
    if "refs" in fields:
        out += [
            "- `refs` (optional): pointers for the next column, never content, snippets, diffs or logs.",
            "  - `files`: the files you changed and the files you read that matter, as paths relative to the repository",
            "    root, each with a short note (at most 200 characters) saying why it matters. Only files tracked by git",
            "    in this repository; no directories, absolute paths or files of other repositories. Files this column",
            "    removed or renamed are fine.",
            "  - `checks`: the tests and lint you ran, with `name` and `result` (`passed`, `failed` or `not_run`).",
            "  Omit `refs`, or leave its lists empty, when there is nothing to point at.",
        ]
    if extras:
        out += ["", "Extras (inside the `extras` object; each a plain text, omit one you have nothing to say about):"]
        for extra in extras:
            detail = f": {extra['description']}" if extra["description"] else ""
            out.append(f"- `{extra['key']}` (text, at most {extra['max_chars']} characters, longer text is cut){detail}")
    out += ["", "Where things go:"]
    if "refs" in fields:
        out.append("- Files you changed or read and the tests you ran go in `refs`, not in the text of the other fields.")
    else:
        out.append("- Do not list files, commits or test results: the platform collects the changed files and commits itself.")
    out += [
        "- The summary of the work goes in `summary`" + (", and what you decided, left open or fear in the lists." if any(f in fields for f in LIST_FIELDS) else "."),
        "- Do not create a plan file (such as PLAN.md, plan.md or plano.md) or any other document to deliver your work: "
        "put it in the handoff fields" + (" and extras above." if extras else " above."),
        "Keys that are not listed here are ignored.",
    ]
    return "\n".join(out)


_LIST_HELP = {
    "decisions": "the decisions you made and why.",
    "pending": "what is left to do or to review.",
    "risks": "the risks the next column should watch.",
}


def extra_title(key: str) -> str:
    """Heading of an extra in a consumed handoff: its key as words (`pontos_de_atencao` -> `Pontos de atencao`)."""
    return key.replace("_", " ").capitalize()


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
    # Warnings about the extras (`handoff_extra_truncated`, `handoff_extra_ignored`), one per code: {code, detail}.
    warnings: list[dict[str, str]] = field(default_factory=list)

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


def _extras(data: Any, spec: list[dict[str, Any]]) -> tuple[dict[str, str], list[dict[str, str]]]:
    """The declared extras of the block's `extras` object (strings stripped, empty ones left out, text above the
    ceiling cut) and the warnings: undeclared or invalid ones are ignored, never an error (D12)."""
    declared = {e["key"]: e for e in spec}
    if not isinstance(data, dict):
        return {}, []
    kept: dict[str, str] = {}
    cut: list[str] = []
    ignored: list[str] = []
    for key, value in data.items():
        entry = declared.get(key) if isinstance(key, str) else None
        if entry is None:
            ignored.append(str(key))
        elif isinstance(value, str) and value.strip():
            text = value.strip()
            if len(text) > entry["max_chars"]:
                cut.append(f"{key} ({entry['max_chars']})")
                text = text[: entry["max_chars"]]
            kept[key] = text
        elif value is not None and not isinstance(value, str):
            ignored.append(str(key))
    warnings: list[dict[str, str]] = []
    if cut:
        warnings.append(
            {"code": HANDOFF_EXTRA_TRUNCATED, "detail": "Extras acima do limite foram cortados: " + ", ".join(cut) + "."}
        )
    if ignored:
        warnings.append(
            {"code": HANDOFF_EXTRA_IGNORED, "detail": "Extras ignorados (não declarados ou inválidos): " + ", ".join(ignored) + "."}
        )
    return {e["key"]: kept[e["key"]] for e in spec if e["key"] in kept}, warnings


def extract_handoff(output: str, produce: dict[str, Any] | None = None) -> ExtractedHandoff:
    """The last handoff block of `output`: text content (strings stripped, undeclared keys dropped), the declared
    extras and the agent's references. `produce` is what the step delivers (`DEFAULT_PRODUCE` when omitted).

    `summary` is always required; a declared list is required too, an undeclared one becomes `[]` and `refs` that
    is not declared is ignored (D13). Raises HandoffError when the text is invalid; invalid references do not
    raise, they come back in `problems` so the caller can ask for one correction together with the text's. Extras
    never raise: see `_extras`."""
    spec = normalize_produce(produce if produce is not None else DEFAULT_PRODUCE) or DEFAULT_PRODUCE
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
        if list_field not in spec["default_fields"]:
            content[list_field] = []
            continue
        items = data.get(list_field)
        if not isinstance(items, list):
            raise HandoffError(f"field '{list_field}' missing or invalid")
        content[list_field] = [_text(item, list_field) for item in items]
    extras, warnings = _extras(data.get("extras"), spec["extras"])
    if extras:
        content["extras"] = extras
    refs, problems, truncated = parse_refs(data.get("refs")) if "refs" in spec["default_fields"] else (None, [], False)
    return ExtractedHandoff(content, refs, problems, truncated, warnings)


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
    extras = content.get("extras") or {}
    for key in sorted(extras):
        parts.append(f"### {extra_title(key)}\n{extras[key]}")
    if refs := render_refs(handoff.get("refs")):
        parts.append(refs)
    return "\n\n".join(parts)
