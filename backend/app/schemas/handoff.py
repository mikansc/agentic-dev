"""Handoff between Kanban columns (feature 027, ADR-0017).

The runner validates the same content with stdlib (`agentic_runner/handoff.py`); both run the cases
in `contracts/handoff-cases.json`.

References (epic 3d19367b, D1/D4) live beside `HandoffContent`, never inside it: only pointers (path, sha, url,
check result), never file content, snippets, diffs or logs.
"""

import posixpath
import re
import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SerializerFunctionWrapHandler,
    StringConstraints,
    ValidationInfo,
    SerializerFunctionWrapHandler,
    field_validator,
    model_serializer,
    model_validator,
)

from app.models.enums import COLUMN_KEY_MAX, HandoffOrigin
from app.schemas.context_manifest import DEFAULT_FIELDS, ContextProduce
from app.services.errors import HandoffRefsReadOnlyError

NonEmptyStr = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
ColumnKeyStr = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=COLUMN_KEY_MAX)]

# Last <handoff>…</handoff> block of an agent's answer (research R1).
HANDOFF_BLOCK = re.compile(r"<handoff>(.*?)</handoff>", re.S)


STANDARD_FIELDS = ("summary", "decisions", "pending", "risks")
EXTRA_KEY_MAX = 64
HandoffExtraKey = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=EXTRA_KEY_MAX)]
HANDOFF_EXTRA_TRUNCATED = "handoff_extra_truncated"
HANDOFF_EXTRA_IGNORED = "handoff_extra_ignored"


class HandoffContentBase(BaseModel):
    """Fields and serialization of a handoff's content, without required-field checks (used when reading persisted rows).

    `extras` (epic 04edd5a0, D3/D18) holds the free fields of the producing agent's manifest, by key. It is left out of
    the dump when empty, so a handoff without extras keeps the stored shape it always had. Which keys are declared and
    how long each may be depends on the manifest: `apply_produce` enforces it."""

    model_config = ConfigDict(extra="ignore", strict=True)

    summary: NonEmptyStr | None = None
    decisions: list[NonEmptyStr] = []
    pending: list[NonEmptyStr] = []
    risks: list[NonEmptyStr] = []
    # Free text by extra key, declared in the producer's manifest.
    extras: dict[HandoffExtraKey, NonEmptyStr] = {}

    @field_validator("extras", mode="before")
    @classmethod
    def _drop_blank_extras(cls, value: Any) -> Any:
        """A blank extra is an absent one, as in the Runner; anything that is not text still fails the strict type."""
        if not isinstance(value, dict):
            return value
        return {k: v for k, v in value.items() if not (isinstance(v, str) and not v.strip())}

    @model_serializer(mode="wrap")
    def _omit_empty_extras(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        """Empty `extras` stay out of the dump, so content without them keeps the four-key shape of the contract."""
        data: dict[str, Any] = handler(self)
        if not data.get("extras"):
            data.pop("extras", None)
        return data


class HandoffContent(HandoffContentBase):
    """The standard fields and the agent's extras; lists may be empty, unknown keys are dropped.

    Without a `produce` in the validation context (`context={"produce": {...}}`) the four standard fields are
    required, as in `contracts/handoff-cases.json`. With it (epic 04edd5a0, D6) only the produced ones are,
    and the others are optional, left empty or None."""

    @model_validator(mode="after")
    def _required_fields(self, info: ValidationInfo) -> "HandoffContent":
        context = info.context
        produced = context.get("produce") if isinstance(context, dict) else None
        required = STANDARD_FIELDS if produced is None else tuple(f for f in STANDARD_FIELDS if f in produced)
        missing = [f for f in required if f not in self.model_fields_set or (f == "summary" and self.summary is None)]
        if missing:
            raise ValueError(f"missing required handoff fields: {', '.join(missing)}")
        return self


def apply_produce(content: HandoffContent, produce: ContextProduce | None, warnings: list[str] | None = None) -> HandoffContent:
    """Brings `content` to what the manifest's `produce` delivers, the same rules as the Runner's `extract_handoff`:
    extras that are not declared are dropped (`handoff_extra_ignored`), text above its `max_chars` is cut
    (`handoff_extra_truncated`) and lists that are not declared become empty. `None` means the default produce
    (every default field, no extras). Warning codes are appended to `warnings`, once each."""
    found: list[str] = warnings if warnings is not None else []
    fields = produce.default_fields if produce is not None else list(DEFAULT_FIELDS)
    declared = {e.key: e.max_chars for e in produce.extras} if produce is not None else {}
    kept: dict[str, str] = {}
    for key in sorted(content.extras):
        text = content.extras[key]
        if key not in declared:
            code = HANDOFF_EXTRA_IGNORED
        elif len(text) > declared[key]:
            kept[key], code = text[: declared[key]], HANDOFF_EXTRA_TRUNCATED
        else:
            kept[key], code = text, ""
        if code and code not in found:
            found.append(code)
    update: dict[str, Any] = {"extras": kept}
    for name in ("decisions", "pending", "risks"):
        if name not in fields:
            update[name] = []
    return content.model_copy(update=update)


REF_NOTE_MAX = 200
REF_PATH_MAX = 1024
REF_URL_MAX = 2048
REF_LIST_MAX = 500
REF_CHECK_NAME_MAX = 200
HANDOFF_NOTE_TRUNCATED = "handoff_note_truncated"

_DRIVE_LETTER = re.compile(r"^[A-Za-z]:")
_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")
_SHA = re.compile(r"^[0-9a-f]{7,64}$")


def normalize_ref_path(value: str) -> str:
    """Relative POSIX path inside the repository root: no leading `/`, no backslash, no escape through `..`.

    Returns the normalized path (`a/./b` -> `a/b`, `a/../b` -> `b`); raises ValueError otherwise.
    """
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


def _warn(info: ValidationInfo, code: str) -> None:
    """Records a warning in the validation context (`{"warnings": []}`), when the caller gave one."""
    context = info.context
    if isinstance(context, dict) and isinstance(context.get("warnings"), list) and code not in context["warnings"]:
        context["warnings"].append(code)


def _cut_note(value: str | None, info: ValidationInfo) -> str | None:
    if value is None:
        return None
    note = value.strip()
    if not note:
        return None
    if len(note) > REF_NOTE_MAX:
        _warn(info, HANDOFF_NOTE_TRUNCATED)
        return note[:REF_NOTE_MAX]
    return note


class _RefBase(BaseModel):
    model_config = ConfigDict(extra="ignore", strict=True)


class _NoteMixin(_RefBase):
    note: str | None = None

    @field_validator("note")
    @classmethod
    def _note(cls, value: str | None, info: ValidationInfo) -> str | None:
        return _cut_note(value, info)


class AgentFileRef(_NoteMixin):
    """A file as the agent declares it in the `<handoff>` block: path and an optional short note."""

    path: str

    @field_validator("path")
    @classmethod
    def _path(cls, value: str) -> str:
        return normalize_ref_path(value)


class AgentCheckRef(_NoteMixin):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=REF_CHECK_NAME_MAX)]
    result: Literal["passed", "failed", "not_run"]


class AgentHandoffRefs(_RefBase):
    """What the agent may declare in the block; commits and the PR are collected by the Runner."""

    files: list[AgentFileRef] = []
    checks: list[AgentCheckRef] = []


class HandoffFileRef(AgentFileRef):
    access: Literal["read", "changed"]
    # Only for `changed`; `previous_path` only, and always, with `renamed`.
    change: Literal["created", "modified", "deleted", "renamed"] | None = None
    previous_path: str | None = None

    @field_validator("previous_path")
    @classmethod
    def _previous_path(cls, value: str | None) -> str | None:
        return None if value is None else normalize_ref_path(value)

    @model_validator(mode="after")
    def _invariants(self) -> "HandoffFileRef":
        if self.access == "read":
            if self.change is not None or self.previous_path is not None:
                raise ValueError("a read file has no change or previous_path")
        elif self.change is None:
            raise ValueError("a changed file needs a change")
        if (self.change == "renamed") != (self.previous_path is not None):
            raise ValueError("previous_path goes with, and only with, change=renamed")
        return self


class HandoffCommitRef(_NoteMixin):
    sha: str

    @field_validator("sha")
    @classmethod
    def _sha(cls, value: str) -> str:
        sha = value.strip().lower()
        if not _SHA.match(sha):
            raise ValueError("sha must be 7 to 64 hexadecimal characters")
        return sha


class HandoffCheckRef(AgentCheckRef):
    pass


class HandoffRefs(_RefBase):
    """Pointers a handoff leaves for the next column (RF-01..RF-03). Empty structures are stored as NULL."""

    files: Annotated[list[HandoffFileRef], Field(max_length=REF_LIST_MAX)] = []
    commits: Annotated[list[HandoffCommitRef], Field(max_length=REF_LIST_MAX)] = []
    pr_url: str | None = None
    checks: Annotated[list[HandoffCheckRef], Field(max_length=REF_LIST_MAX)] = []

    @field_validator("pr_url")
    @classmethod
    def _pr_url(cls, value: str | None) -> str | None:
        if value is None:
            return None
        url = value.strip()
        if not url:
            return None
        if len(url) > REF_URL_MAX or not re.match(r"^https?://\S+$", url, re.I):
            raise ValueError("pr_url must be an http(s) URL")
        return url

    def is_empty(self) -> bool:
        return not (self.files or self.commits or self.pr_url or self.checks)


def parse_refs(data: Any, warnings: list[str] | None = None) -> HandoffRefs | None:
    """Validates `data` (None stays None) and normalizes an empty structure to None; warnings go to the list."""
    if data is None:
        return None
    refs = HandoffRefs.model_validate(data, context={"warnings": warnings if warnings is not None else []})
    return None if refs.is_empty() else refs


def stored_refs(refs: HandoffRefs | None) -> dict[str, Any] | None:
    """What the `card_handoffs.refs` column holds: the JSON of non-empty refs, else NULL."""
    return None if refs is None or refs.is_empty() else refs.model_dump(mode="json")


class DispatchHandoff(BaseModel):
    """The handoff a consuming column's job carries in JOB_DISPATCH."""

    column_key: ColumnKeyStr
    column_name: str
    version: int
    content: HandoffContent
    refs: HandoffRefs | None = None


class HandoffAuthor(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str | None
    github_login: str | None


class CardHandoffCommitRead(HandoffCommitRef):
    """A commit as the UI reads it: `url` is derived from the card's repository, never stored (D8)."""

    url: str | None = None


class CardHandoffRefsRead(HandoffRefs):
    commits: list[CardHandoffCommitRead] = []  # type: ignore[assignment]


class CardHandoffRead(BaseModel):
    id: uuid.UUID
    column_key: str
    column_name: str
    version: int
    origin: HandoffOrigin
    agent_run_id: uuid.UUID | None
    seq: int = 0
    agent_id: uuid.UUID | None = None
    agent_name: str | None = None
    agent_version: int | None = None
    step_index: int | None = None
    warnings: list[dict[str, Any]] | None = None
    edited_by: HandoffAuthor | None
    created_at: datetime
    content: HandoffContentBase
    refs: CardHandoffRefsRead | None = None


class CardHandoffVersionItem(BaseModel):
    seq: int
    version: int
    origin: HandoffOrigin
    created_at: datetime
    # The agent's name and version when the version was saved (the epoch's, not the current one).
    agent_name: str | None = None
    agent_version: int | None = None


class HandoffEditableExtra(BaseModel):
    """An extra a human edit may fill: declared by the agent's current manifest, or present in its latest version."""

    key: str
    max_chars: int
    declared: bool


class CardHandoffAgentRead(BaseModel):
    """The versions one producing agent left on the card, newest first (epic 04edd5a0, D13)."""

    # `agent_id`, or `column:<key>` for versions saved before the attribution (grouped by column, D14).
    key: str
    agent_id: uuid.UUID | None
    agent_name: str | None
    column_key: str
    column_name: str
    latest: CardHandoffRead
    versions: list[CardHandoffVersionItem]
    editable_extras: list[HandoffEditableExtra]


class HandoffProducer(BaseModel):
    """A producing step of an active column: where "Criar handoff" can start (`agent_id` is None without steps)."""

    key: str
    name: str
    agent_id: uuid.UUID | None = None
    agent_name: str | None = None


class CardHandoffsRead(BaseModel):
    producers: list[HandoffProducer]
    # One entry per producing agent with a version, the most recent first.
    agents: list[CardHandoffAgentRead]


HANDOFF_REFS_READ_ONLY = "As referências do handoff não são editáveis; a nova versão mantém as da versão anterior."


class CardHandoffCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    @model_validator(mode="before")
    @classmethod
    def _refs_read_only(cls, data: Any) -> Any:
        """Refuses `refs` at the top or inside `content` (even null) with the `handoff_refs_read_only` code (D7).

        Raised as a DomainError, not a ValueError, so the API answers with `code` at the top of the 422."""
        if isinstance(data, dict):
            content = data.get("content")
            if "refs" in data or (isinstance(content, dict) and "refs" in content):
                raise HandoffRefsReadOnlyError(
                    HANDOFF_REFS_READ_ONLY, errors=[{"loc": ["body", "refs"], "msg": "handoff_refs_read_only"}]
                )
        return data

    # The producing agent (preferred, D10) or, for versions without attribution and the MCP tool, its column.
    column_key: ColumnKeyStr | None = None
    content: HandoffContent
    agent_id: uuid.UUID | None = None

    @model_validator(mode="after")
    def _has_target(self) -> "CardHandoffCreate":
        if self.column_key is None and self.agent_id is None:
            raise ValueError("agent_id or column_key is required")
        return self
