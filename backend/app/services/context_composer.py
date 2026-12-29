"""Variable context a consuming agent receives, composed from the card's handoff versions (epic 04edd5a0, D4).

Pure functions: no session, no clock, no I/O. The caller reads the versions at the moment of the call (so the
newest ones are always used, RF-09) and hands them over with the consumer's read spec and the flow.

Rules (RF-08, RF-09, RF-11, RF-12, RF-21, RNF-05):
- only versions of the current board take part (RF-21); the consumer's own versions never do (D9);
- scope `previous_step`: the version of highest `seq` among the other producers; `all_producers`: the newest
  version of each other producer;
- decisions of different producers add up without repeating identical text; pending and risks come from the most
  recent producer; references are united; the summary and the extras come from each producer's newest version;
- extras with the same key stay apart, labelled by author, newest first;
- over the total cap the oldest summaries and extras are cut, with a warning;
- an absent section is omitted; it warns only when it was expected (a producer of it earlier in the flow, or
  ahead of the consumer and already delivered). A first column, or a board without producers, never warns.
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal
from uuid import UUID

from app.schemas.handoff import (
    STANDARD_FIELDS,
    HandoffCheckRef,
    HandoffCommitRef,
    HandoffContent,
    HandoffFileRef,
    HandoffRefs,
)

CONTEXT_TOTAL_CAP = 24_000
SECTION_MISSING = "context_section_missing"
CONTEXT_TRUNCATED = "context_truncated"

Scope = Literal["previous_step", "all_producers"]
SCOPES: tuple[Scope, ...] = ("previous_step", "all_producers")


def producer_key(agent_id: UUID | None, column_key: str) -> str:
    """Identity of who produced a version: the agent, or the column for versions saved without attribution."""
    return f"agent:{agent_id}" if agent_id is not None else f"column:{column_key}"


@dataclass(frozen=True)
class ExtraRead:
    """An extra the consumer reads, optionally from one author only (`agent_id`)."""

    key: str
    agent_id: UUID | None = None


@dataclass(frozen=True)
class ReadSpec:
    scope: Scope = "previous_step"
    fields: frozenset[str] = frozenset(STANDARD_FIELDS)
    extras: tuple[ExtraRead, ...] = ()


@dataclass(frozen=True)
class ProduceSpec:
    fields: frozenset[str] = frozenset(STANDARD_FIELDS)
    extras: frozenset[str] = frozenset()


@dataclass(frozen=True)
class FlowStep:
    """One agent of the flow, in the order the card walks it (column order, then step order)."""

    producer: str
    produce: ProduceSpec = ProduceSpec()


@dataclass(frozen=True)
class VersionView:
    """What the composer needs of a `card_handoffs` row; built by the caller, never read from a session here."""

    id: UUID
    board_id: UUID
    seq: int
    column_key: str
    agent_id: UUID | None
    agent_name: str | None
    agent_version: int | None
    content: HandoffContent
    refs: HandoffRefs | None = None

    @property
    def producer(self) -> str:
        return producer_key(self.agent_id, self.column_key)

    @property
    def author(self) -> str:
        return self.agent_name or self.column_key


@dataclass(frozen=True)
class AuthoredText:
    author: str
    agent_id: UUID | None
    seq: int
    text: str


@dataclass(frozen=True)
class ComposedExtra(AuthoredText):
    key: str = ""


@dataclass(frozen=True)
class ContextSource:
    """A version that contributed to the composition (what the delivery registry stores, D9)."""

    handoff_id: UUID
    seq: int
    agent_id: UUID | None
    agent_name: str | None
    agent_version: int | None
    column_key: str


@dataclass
class ComposedContext:
    summaries: list[AuthoredText] = field(default_factory=list)  # newest first
    decisions: list[str] = field(default_factory=list)
    pending: list[str] = field(default_factory=list)
    risks: list[str] = field(default_factory=list)
    extras: list[ComposedExtra] = field(default_factory=list)  # newest first
    refs: HandoffRefs | None = None
    sources: list[ContextSource] = field(default_factory=list)  # oldest first
    warnings: list[dict[str, str]] = field(default_factory=list)

    @property
    def is_empty(self) -> bool:
        return not (self.summaries or self.decisions or self.pending or self.risks or self.extras or self.refs)

    @property
    def size(self) -> int:
        """Characters of the composed text, the quantity the total cap limits."""
        texts = [s.text for s in self.summaries] + [e.text for e in self.extras]
        return sum(len(t) for t in texts) + sum(len(t) for t in (*self.decisions, *self.pending, *self.risks))


def _text(value: str | None) -> str | None:
    return value if value and value.strip() else None


def _refs_union(versions: Sequence[VersionView]) -> HandoffRefs | None:
    """References of all the versions, oldest to newest: one entry per file path (`changed` wins over `read`,
    the newest note wins) and per commit sha; checks by name, the newest result; the newest PR."""
    files: dict[str, HandoffFileRef] = {}
    commits: dict[str, HandoffCommitRef] = {}
    checks: dict[str, HandoffCheckRef] = {}
    pr_url: str | None = None
    for version in versions:
        refs = version.refs
        if refs is None:
            continue
        for file in refs.files:
            current = files.get(file.path)
            if current is not None and current.access == "changed" and file.access == "read":
                continue
            files[file.path] = file
        for commit in refs.commits:
            commits.setdefault(commit.sha, commit)
        for check in refs.checks:
            checks[check.name] = check
        pr_url = refs.pr_url or pr_url
    merged = HandoffRefs(files=list(files.values()), commits=list(commits.values()), pr_url=pr_url, checks=list(checks.values()))
    return None if merged.is_empty() else merged


def _select(versions: Sequence[VersionView], consumer: str, scope: Scope) -> list[VersionView]:
    others = sorted((v for v in versions if v.producer != consumer), key=lambda v: v.seq)
    if scope == "previous_step":
        return others[-1:]
    newest: dict[str, VersionView] = {}
    for version in others:
        newest[version.producer] = version  # ascending seq: the last one of each producer wins
    return sorted(newest.values(), key=lambda v: v.seq)


def _expected(
    flow: Sequence[FlowStep],
    consumer_index: int,
    delivered: set[str],
    consumer: str,
    *,
    field_name: str | None = None,
    extra_key: str | None = None,
) -> bool:
    """A section was expected when a producer of it came earlier in the flow, or is ahead and already delivered."""
    for index, step in enumerate(flow):
        if step.producer == consumer:
            continue
        produces = (
            field_name in step.produce.fields if field_name is not None else extra_key in step.produce.extras
        )
        if not produces:
            continue
        if index < consumer_index or step.producer in delivered:
            return True
    return False


def _warn_missing(composed: ComposedContext, section: str, label: str) -> None:
    composed.warnings.append(
        {"code": SECTION_MISSING, "section": section, "detail": f"Seção esperada ausente no contexto: {label}"}
    )


def _cut(composed: ComposedContext, cap: int) -> None:
    """Drops the oldest summaries and extras until the composition fits the cap; one warning says how many."""
    cut = 0
    while composed.size > cap:
        oldest_summary = composed.summaries[-1] if composed.summaries else None
        oldest_extra = composed.extras[-1] if composed.extras else None
        if oldest_summary is None and oldest_extra is None:
            break
        if oldest_extra is None or (oldest_summary is not None and oldest_summary.seq < oldest_extra.seq):
            composed.summaries.pop()
        else:
            composed.extras.pop()
        cut += 1
    if cut:
        composed.warnings.append(
            {
                "code": CONTEXT_TRUNCATED,
                "detail": f"Contexto acima do teto de {cap} caracteres: {cut} item(ns) mais antigo(s) cortado(s)",
            }
        )


def compose(
    versions: Iterable[VersionView],
    *,
    board_id: UUID,
    consumer: str,
    read: ReadSpec,
    flow: Sequence[FlowStep] = (),
    consumer_index: int | None = None,
    cap: int = CONTEXT_TOTAL_CAP,
) -> ComposedContext:
    """Composes the context of `consumer` (a `producer_key`) from `versions`; see the module docstring."""
    board_versions = [v for v in versions if v.board_id == board_id]
    position = len(flow) if consumer_index is None else consumer_index
    delivered = {v.producer for v in board_versions if v.producer != consumer}
    selected = _select(board_versions, consumer, read.scope)
    composed = ComposedContext(
        sources=[
            ContextSource(v.id, v.seq, v.agent_id, v.agent_name, v.agent_version, v.column_key) for v in selected
        ]
    )
    produces: dict[str, ProduceSpec] = {step.producer: step.produce for step in flow}

    def produces_field(version: VersionView, name: str) -> bool:
        spec = produces.get(version.producer)
        return spec is None or name in spec.fields

    # summary: the newest version of each producer
    if "summary" in read.fields:
        composed.summaries = [
            AuthoredText(v.author, v.agent_id, v.seq, text)
            for v in reversed(selected)
            if (text := _text(v.content.summary))
        ]
    # decisions: all producers add up, identical text once
    if "decisions" in read.fields:
        seen: set[str] = set()
        for version in selected:
            for decision in version.content.decisions:
                if decision not in seen:
                    seen.add(decision)
                    composed.decisions.append(decision)
    # pending and risks: the most recent producer of the field
    for name in ("pending", "risks"):
        if name not in read.fields:
            continue
        owners = [v for v in selected if produces_field(v, name)]
        if owners:
            setattr(composed, name, list(getattr(owners[-1].content, name)))
    composed.refs = _refs_union(selected)

    # extras: signed ones the consumer reads, same key kept apart by author, newest first
    for version in reversed(selected):
        for extra in read.extras:
            if extra.agent_id is not None and extra.agent_id != version.agent_id:
                continue
            if text := _text(version.content.extras.get(extra.key)):
                composed.extras.append(
                    ComposedExtra(version.author, version.agent_id, version.seq, text, key=extra.key)
                )

    # absent sections: omitted, and a warning only when they were expected
    for name in STANDARD_FIELDS:
        if name in read.fields and not getattr(composed, name if name != "summary" else "summaries"):
            if _expected(flow, position, delivered, consumer, field_name=name):
                _warn_missing(composed, name, name)
    for extra in read.extras:
        if not any(e.key == extra.key and (extra.agent_id in (None, e.agent_id)) for e in composed.extras):
            if _expected(flow, position, delivered, consumer, extra_key=extra.key):
                _warn_missing(composed, f"extras.{extra.key}", f"extra '{extra.key}'")

    _cut(composed, cap)
    return composed


# ---------- tolerant adapter of the agent's manifest (D7) ----------


# Keys that hold the standard fields: `default_fields` is what `ContextManifest` stores, the others are older drafts.
_FIELD_KEYS = ("default_fields", "fields", "standard_fields", "standard")


def _producers_scope(section: Mapping[str, Any]) -> Scope:
    """Which producers feed the context: `read.source` of the stored manifest. `read.scope` is the "Escopo" checkbox
    (a bool) there; before `source` existed it held this selector as text, so a text value is still honoured."""
    for candidate in (section.get("source"), section.get("scope")):
        for scope in SCOPES:
            if candidate == scope:
                return scope
    return "previous_step"


def read_spec_from_manifest(manifest: Mapping[str, Any] | None) -> ReadSpec:
    """The `read` section of an agent's `context_manifest`; missing or malformed parts fall back to the RF-02
    default (previous step, the four standard fields, no extras)."""
    section = manifest.get("read") if isinstance(manifest, Mapping) else None
    if not isinstance(section, Mapping):
        return ReadSpec()
    raw_fields = next((section[k] for k in _FIELD_KEYS if k in section), None)
    fields = _standard_fields(raw_fields)
    extras: list[ExtraRead] = []
    for item in section.get("extras") or []:
        if isinstance(item, str) and item.strip():
            extras.append(ExtraRead(item.strip()))
        elif isinstance(item, Mapping) and isinstance(item.get("key"), str) and item["key"].strip():
            author = item.get("agent_id") or item.get("author_id") or item.get("author")
            extras.append(ExtraRead(item["key"].strip(), _uuid(author)))
    return ReadSpec(
        scope=_producers_scope(section),
        fields=fields if fields is not None else frozenset(STANDARD_FIELDS),
        extras=tuple(extras),
    )


def produce_spec_from_manifest(manifest: Mapping[str, Any] | None) -> ProduceSpec:
    section = manifest.get("produce") if isinstance(manifest, Mapping) else None
    if not isinstance(section, Mapping):
        return ProduceSpec()
    raw_fields = next((section[k] for k in _FIELD_KEYS if k in section), None)
    fields = _standard_fields(raw_fields)
    keys = {
        (item if isinstance(item, str) else item.get("key"))
        for item in section.get("extras") or []
        if isinstance(item, str) or isinstance(item, Mapping)
    }
    return ProduceSpec(
        fields=fields if fields is not None else frozenset(STANDARD_FIELDS),
        extras=frozenset(k.strip() for k in keys if isinstance(k, str) and k.strip()),
    )


def _standard_fields(raw: Any) -> frozenset[str] | None:
    if isinstance(raw, Mapping):  # {"summary": true, "risks": false}
        return frozenset(k for k in STANDARD_FIELDS if raw.get(k))
    if isinstance(raw, (list, tuple, set, frozenset)):
        return frozenset(k for k in raw if k in STANDARD_FIELDS)
    return None


def _uuid(value: Any) -> UUID | None:
    try:
        return UUID(str(value)) if value else None
    except ValueError:
        return None
