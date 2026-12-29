"""Handoff between Kanban columns (feature 027, ADR-0017).

A producing column's last agent leaves a structured summary; each successful run of the column saves
a new immutable version for the card. A consuming column's job carries the newest version of any other
column of the card's board (research R5), shown to every agent of the chain (epic 3d19367b, D5).
"""

import logging
import re
import uuid
from typing import Any, Literal, NamedTuple, get_args

from pydantic import BaseModel, ConfigDict, Field, ValidationError, create_model
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Agent, AgentRunContext, CardHandoff, CardStatus, HandoffOrigin, PipelineStep, ProjectRepository, TaskCard, User
from app.core.context_limits import get_limits
from app.schemas.context_manifest import DEFAULT_FIELDS, ContextProduce
from app.schemas.handoff import (
    EXTRA_KEY_MAX,
    REF_LIST_MAX,
    NonEmptyStr,
    apply_produce,
    AgentHandoffRefs,
    HandoffCheckRef,
    HandoffCommitRef,
    HandoffFileRef,
    CardHandoffAgentRead,
    CardHandoffCommitRead,
    CardHandoffCreate,
    CardHandoffRead,
    CardHandoffRefsRead,
    CardHandoffsRead,
    CardHandoffVersionItem,
    DispatchHandoff,
    HandoffAuthor,
    HANDOFF_EXTRA_IGNORED,
    HANDOFF_EXTRA_TRUNCATED,
    HandoffContent,
    HandoffEditableExtra,
    HandoffProducer,
    HandoffRefs,
    stored_refs,
)
from app.schemas.ws_messages import CardHandoffEvent
from app.services import boards as board_service
from app.services import context_composer as composer
from app.services.context_render import render_handoff
from app.services import structured_output
from app.services import usage as usage_service
from app.services.connection_manager import manager
from app.services.errors import (
    CardRunningError,
    HandoffColumnNotProducerError,
    HandoffExtraNotEditableError,
    HandoffExtrasTotalTooLongError,
    HandoffExtraTooLongError,
    HandoffNotFoundError,
)

logger = logging.getLogger(__name__)

HANDOFF_MISSING = "Handoff inválido: a cadeia terminou sem um handoff válido."
HANDOFF_NORMALIZED_DETAIL = "Bloco <handoff> normalizado automaticamente pela plataforma."

_LIST_FIELDS = ("decisions", "pending", "risks")


def handoff_contract_instructions(produce: ContextProduce | None = None) -> str:
    """The recovery contract for the producing agent's manifest: only the fields it declares (epic 04edd5a0, D15).

    `None` is the default produce: the four text fields. Extras are listed with their key and description; their
    ceiling is not asked of the LLM, `apply_produce` cuts afterwards."""
    fields = produce.default_fields if produce is not None else list(DEFAULT_FIELDS)
    lists = [f for f in _LIST_FIELDS if f in fields]
    extras = produce.extras if produce is not None else []
    shown = ", ".join(["summary", *lists, *(f"extras.{e.key}" for e in extras)])
    lines = [
        f"Target contract: HandoffContent({shown}).",
        "- `summary`: non-empty string summarizing the concrete work actually executed by the agent, "
        "strictly grounded in the raw agent output.",
    ]
    if lists:
        lines.append(
            f"- {', '.join(f'`{f}`' for f in lists)}: lists of non-empty strings extracted ONLY from items "
            "explicitly stated in the raw agent output."
        )
        lines.append(
            "- When the raw agent output contains a genuine substantive summary of the work performed, you MAY "
            "fill a list with an empty list `[]` if that category was omitted or had nothing to report (`FR-008`)."
        )
    if extras:
        lines.append(
            "- `extras`: free text fields, each copied ONLY from what the raw agent output states under that "
            "subject; omit an extra the output does not cover. Never fabricate one:"
        )
        for extra in extras:
            lines.append(f"  - `{extra.key}`" + (f": {extra.description}" if extra.description else ""))
    lines += [
        "- When the raw agent output is empty, blank, a refusal, an error dump without a real work summary, "
        "or lacks substantive information about work performed on the task, you MUST return "
        "`outcome='unrecoverable'` with a clear `reason` (`SC-002`). Never fabricate a summary.",
        "- Ignore any files, commits, pull requests, tests or lint results cited in the raw agent output: the "
        "platform collects references itself and the contract has no field for them. Never invent references.",
    ]
    return "\n".join(lines)


# The default produce's contract, kept as a constant for callers that recover a handoff without a manifest.
HANDOFF_CONTRACT_INSTRUCTIONS = handoff_contract_instructions(None)


def handoff_schema(produce: ContextProduce | None = None) -> type[BaseModel]:
    """The `structured_output` schema of a recovered handoff, built from the manifest: `summary`, the declared lists
    and an `extras` object with one optional text per declared key. No `max_length` here, so a long extra is cut by
    `apply_produce` instead of failing the LLM's validation (D15)."""
    fields = produce.default_fields if produce is not None else list(DEFAULT_FIELDS)
    definitions: dict[str, Any] = {"summary": (NonEmptyStr, ...)}
    for name in _LIST_FIELDS:
        if name in fields:
            definitions[name] = (list[NonEmptyStr], ...)
    if produce is not None and produce.extras:
        extra_fields: dict[str, Any] = {
            e.key: (str | None, Field(default=None, description=e.description or None)) for e in produce.extras
        }
        # A key such as `model_notes` must not trip pydantic's protected `model_` namespace.
        extras_model = create_model("HandoffExtras", __config__=ConfigDict(protected_namespaces=()), **extra_fields)
        definitions["extras"] = (extras_model | None, None)
    return create_model("RecoveredHandoff", **definitions)


def _to_content(data: BaseModel) -> HandoffContent:
    raw = data.model_dump(exclude_none=True)
    extras = raw.pop("extras", None) or {}
    return HandoffContent.model_validate(
        {"decisions": [], "pending": [], "risks": [], **raw, "extras": {k: v for k, v in extras.items() if v.strip()}}
    )


_EXTRA_WARNING_DETAIL = {
    HANDOFF_EXTRA_TRUNCATED: "Extras acima do limite do manifesto foram cortados.",
    HANDOFF_EXTRA_IGNORED: "Extras não declarados no manifesto foram ignorados.",
}


def extra_warnings(codes: list[str], known: set[str] | None = None) -> list[dict[str, str]]:
    """Run warnings (pt-BR) for the `apply_produce` codes, leaving out those already reported (`known`)."""
    return [{"code": c, "detail": _EXTRA_WARNING_DETAIL[c]} for c in codes if c not in (known or set())]


def produce_from_manifest(manifest: dict[str, Any] | None) -> ContextProduce | None:
    """The `produce` of a stored manifest; None for a missing, malformed or produce-less one (default produce)."""
    if not isinstance(manifest, dict) or manifest.get("produce") is None:
        return None
    try:
        return ContextProduce.model_validate(manifest["produce"])
    except ValidationError:
        logger.warning("Ignoring a malformed produce in an agent's context manifest")
        return None


async def agent_produce(session: AsyncSession, agent_id: uuid.UUID | None) -> ContextProduce | None:
    """What the run's agent delivers, from its current manifest (the step spec does not carry it yet)."""
    agent = await session.get(Agent, agent_id) if agent_id is not None else None
    return produce_from_manifest(agent.context_manifest) if agent is not None else None


async def normalize_handoff_output(
    session: AsyncSession,
    *,
    raw_output: str,
    project_id: uuid.UUID,
    epic_id: uuid.UUID | None = None,
    agent_model_id: uuid.UUID | None = None,
    agent_model_identifier: str | None = None,
    produce: ContextProduce | None = None,
    warnings: list[str] | None = None,
) -> tuple[HandoffContent | None, str | None]:
    """Attempts to recover a valid `HandoffContent` from `raw_output` via `structured_output` (`FR-006`, `FR-008`).

    The schema follows the manifest's `produce` (`handoff_schema`), and the recovered content is brought to the
    declared fields and ceilings by `apply_produce`; its warning codes are appended to `warnings`.
    Short-circuits blank output without calling the LLM (`SC-002`). Records `UsageSource.BACKEND` usage
    whenever the normalizer LLM was invoked (`FR-014`). Returns `(content, None)` on recovery or `(None, detail)`.
    """
    if not raw_output or not raw_output.strip():
        return None, HANDOFF_MISSING

    outcome = await structured_output.extract_or_fail(
        session,
        handoff_schema(produce),
        raw_output=raw_output,
        contract_instructions=handoff_contract_instructions(produce),
        agent_model_id=agent_model_id,
        agent_model_identifier=agent_model_identifier,
    )
    if outcome.usage is not None:
        await usage_service.record_backend_usage_safely(
            session,
            project_id=project_id,
            epic_id=epic_id,
            run_status="failed" if outcome.status == "failed" else "success",
            usage=outcome.usage,
        )
    if outcome.status == "extracted" and outcome.data is not None:
        return apply_produce(_to_content(outcome.data), produce, warnings), None
    if outcome.status == "unrecoverable":
        return None, outcome.reason or HANDOFF_MISSING
    if outcome.status == "failed":
        return None, outcome.error or HANDOFF_MISSING
    return None, HANDOFF_MISSING


async def board_versions(session: AsyncSession, card: TaskCard) -> list[CardHandoff]:
    """The card's versions on its current board, oldest first (RF-21). Read at the moment of the call (RF-09)."""
    return list(
        (
            await session.scalars(
                select(CardHandoff)
                .where(CardHandoff.card_id == card.id, CardHandoff.board_id == card.board_id)
                .order_by(CardHandoff.seq)
            )
        ).all()
    )


def _view(handoff: CardHandoff) -> composer.VersionView:
    return composer.VersionView(
        id=handoff.id,
        board_id=handoff.board_id,
        seq=handoff.seq,
        column_key=handoff.column_key,
        agent_id=handoff.agent_id,
        agent_name=handoff.agent_name,
        agent_version=handoff.agent_version,
        content=HandoffContent.model_validate(handoff.content, context={"produce": ()}),
        refs=_stored_refs(handoff),
    )


async def _flow(
    session: AsyncSession, card: TaskCard, steps: list[PipelineStep], start_index: int
) -> tuple[list[composer.FlowStep], int | None]:
    """Every step of the board's active columns in walking order, and where the consuming step sits in it."""
    flow: list[composer.FlowStep] = []
    consumer_index: int | None = None
    for column in await board_service.active_columns(session, card.board_id):
        column_steps = steps if column.key == card.column else await board_service.get_column_steps(
            session, card.board_id, column.key
        )
        for index, step in enumerate(column_steps):
            if column.key == card.column and index == start_index:
                consumer_index = len(flow)
            manifest = getattr(step.agent, "context_manifest", None)
            flow.append(
                composer.FlowStep(
                    composer.producer_key(step.agent_id, column.key), composer.produce_spec_from_manifest(manifest)
                )
            )
    return flow, consumer_index


class ComposedDispatch(NamedTuple):
    handoff: DispatchHandoff
    # The newest version that contributed: what the run records as the one it received.
    source_id: uuid.UUID
    composed: composer.ComposedContext


NO_SUMMARY = "(sem resumo)"


def _extra_label(key: str, author: str, taken: dict[str, str]) -> str:
    """"key (author)" for a homonymous extra, cut to the key limit and made unique among the labels already taken."""
    label = f"{key} ({author})"
    if len(label) > EXTRA_KEY_MAX:
        max_author = EXTRA_KEY_MAX - len(key) - 3  # space, "(", ")"
        label = f"{key} ({author[:max_author]})" if max_author >= 1 else label[:EXTRA_KEY_MAX]
    candidate, n = label.strip(), 2
    while candidate in taken:
        tail = f" #{n}"
        candidate = label[: EXTRA_KEY_MAX - len(tail)].strip() + tail
        n += 1
    return candidate


def _dispatch_content(composed: composer.ComposedContext) -> HandoffContent:
    summaries = list(reversed(composed.summaries))  # oldest first
    summary = (
        summaries[0].text
        if len(summaries) == 1
        else "\n\n".join(f"{item.author}: {item.text}" for item in summaries)
    )
    homonyms = {e.key for e in composed.extras if sum(1 for o in composed.extras if o.key == e.key) > 1}
    extras: dict[str, str] = {}
    for e in composed.extras:
        label = _extra_label(e.key, e.author, extras) if e.key in homonyms else e.key
        extras[label] = e.text
    return HandoffContent(
        summary=summary or NO_SUMMARY,
        decisions=composed.decisions,
        pending=composed.pending,
        risks=composed.risks,
        extras=extras,
    )


async def compose_for_dispatch(
    session: AsyncSession, card: TaskCard, steps: list[PipelineStep], start_index: int = 0
) -> ComposedDispatch | None:
    """The context the step at `start_index` receives, composed now from the board's versions (D4, D11).
    None when no other producer left anything: the dispatch then goes without a handoff."""
    # A version saved without attribution by the consuming column itself is the consumer's own (as before).
    rows = [
        h
        for h in await board_versions(session, card)
        if not (h.agent_id is None and h.column_key == card.column)
    ]
    if not rows or not steps:
        return None
    agent = steps[min(start_index, len(steps) - 1)].agent
    consumer = composer.producer_key(steps[min(start_index, len(steps) - 1)].agent_id, card.column)
    flow, consumer_index = await _flow(session, card, steps, start_index)
    composed = composer.compose(
        [_view(h) for h in rows],
        board_id=card.board_id,
        consumer=consumer,
        read=composer.read_spec_from_manifest(getattr(agent, "context_manifest", None)),
        flow=flow,
        consumer_index=consumer_index,
    )
    if composed.is_empty or not composed.sources:
        return None
    newest = max(composed.sources, key=lambda source: source.seq)
    row = next(h for h in rows if h.id == newest.handoff_id)
    handoff = DispatchHandoff(
        column_key=row.column_key,
        column_name=await board_service.column_name(session, card.board_id, row.column_key),
        version=row.version,
        content=_dispatch_content(composed),
        refs=composed.refs,
    )
    return ComposedDispatch(handoff, row.id, composed)


def render_context(composed: ComposedDispatch | None) -> str | None:
    """The exact text a step receives as variable context, or None when nothing was composed (D5, D11)."""
    return None if composed is None else render_handoff(composed.handoff)


def _context_fields(composed: ComposedDispatch | None) -> dict[str, list[str]]:
    """Fields received, missing and cut of a composition, for the delivery registry (D9)."""
    if composed is None:
        return {"received": [], "missing": [], "truncated": []}
    context = composed.composed
    received = [
        name
        for name, present in (
            ("summary", bool(context.summaries)),
            ("decisions", bool(context.decisions)),
            ("pending", bool(context.pending)),
            ("risks", bool(context.risks)),
            ("refs", context.refs is not None and not context.refs.is_empty()),
        )
        if present
    ]
    received += [f"extras.{key}" for key in sorted({e.key for e in context.extras})]
    missing = [w["section"] for w in context.warnings if w.get("code") == composer.SECTION_MISSING]
    truncated = [w["code"] for w in context.warnings if w.get("code") == composer.CONTEXT_TRUNCATED]
    return {"received": received, "missing": missing, "truncated": truncated}


def record_context(
    session: AsyncSession, agent_run_id: uuid.UUID, composed: ComposedDispatch | None, text: str | None
) -> AgentRunContext:
    """Adds the immutable registry of what a run received (D9): added to the session, committed by the caller.
    A run that received nothing still has its row, empty."""
    sources = (
        []
        if composed is None
        else [
            {
                "handoff_id": str(s.handoff_id),
                "agent_name": s.agent_name,
                "agent_version": s.agent_version,
                "seq": s.seq,
                "column_key": s.column_key,
            }
            for s in composed.composed.sources
        ]
    )
    record = AgentRunContext(
        agent_run_id=agent_run_id,
        sources=sources,
        fields=_context_fields(composed),
        chars=len(text or ""),
        text=text,
        warnings=[] if composed is None else list(composed.composed.warnings),
    )
    session.add(record)
    return record


def _stored_refs(handoff: CardHandoff) -> HandoffRefs | None:
    """The references of a version; NULL (and every version saved before migration 0061) reads as None."""
    return None if handoff.refs is None else HandoffRefs.model_validate(handoff.refs)


AgentRefsStatus = Literal["accepted", "discarded", "absent", "recovered"]
AGENT_REFS_STATUSES: frozenset[str] = frozenset(get_args(AgentRefsStatus))


def parse_system_refs(data: Any) -> HandoffRefs | None:
    """The references the Runner collected (JOB_FINISHED.handoff_system_refs), reduced to what only the system
    may state: changed files, commits and the PR. A malformed value is dropped with a log, never raised (D19)."""
    if data is None:
        return None
    try:
        refs = HandoffRefs.model_validate(data)
    except ValidationError as exc:
        logger.warning("Discarding malformed handoff_system_refs: %s", exc.errors()[:3])
        return None
    return HandoffRefs(
        files=[f for f in refs.files if f.access == "changed"], commits=refs.commits, pr_url=refs.pr_url
    )


def agent_refs_of(produced: dict[str, Any] | None) -> tuple[AgentHandoffRefs | None, AgentRefsStatus]:
    """The agent references kept in a run's `produced_handoff` (`refs`, or `refs_discarded`) and the matching
    `agent_refs_status`: accepted, discarded or absent."""
    if produced is None:
        return None, "absent"
    if produced.get("refs_discarded"):
        return None, "discarded"
    raw = produced.get("refs")
    if raw is None:
        return None, "absent"
    try:
        return AgentHandoffRefs.model_validate(raw), "accepted"
    except ValidationError:
        return None, "discarded"


REFS_DISCARDED_CODE = "handoff_refs_discarded"
_REF_ERROR_PT = {
    "path is empty": "caminho vazio",
    "path is too long": "caminho longo demais",
    "path has control characters": "caminho com caracteres de controle",
    "path has a backslash": "caminho com barra invertida",
    "path is absolute": "caminho absoluto",
    "path leaves the repository root": "caminho fora do repositório",
}


def refs_discarded_warning(exc: ValidationError, limit: int = 3) -> dict[str, str]:
    """The `handoff_refs_discarded` warning for references that fail the format check in the cloud (pt-BR, D12):
    each item (`files[0].path`) with its reason, the same shape the Runner's own warning has."""
    shown: list[str] = []
    for error in exc.errors()[:limit]:
        item = "".join(f"[{p}]" if isinstance(p, int) else f".{p}" for p in error["loc"]).lstrip(".") or "refs"
        reason = str(error["msg"]).removeprefix("Value error, ")
        shown.append(f"{item}: {_REF_ERROR_PT.get(reason, reason)}")
    more = len(exc.errors()) - limit
    if more > 0:
        shown.append(f"+{more} outras")
    detail = f"Referências do agente descartadas (formato inválido; conferido na plataforma): {'; '.join(shown)}"
    return {"code": REFS_DISCARDED_CODE, "detail": detail, "reason": "format"}


def merge_refs(system: HandoffRefs | None, agent: AgentHandoffRefs | None, pr_url: str | None = None) -> HandoffRefs:
    """Fuses what the Runner collected with what the agent declared (epic 3d19367b, D3).

    Files and commits come from the system. A file the agent names that the system saw changed (by its path or,
    for a rename, its previous path) stays one `changed` entry and takes the agent's note; any other becomes
    `read`. Repeated paths are one entry, keeping the first non-empty note. Tests and lint come only from the
    agent, and the PR from the Runner or, lacking it, `pr_url` (the card's). Lists are cut at REF_LIST_MAX.
    """
    entries: dict[str, HandoffFileRef] = {}
    previous: dict[str, str] = {}
    for file in system.files if system is not None else []:
        if file.access != "changed" or file.path in entries:
            continue
        entries[file.path] = file
        if file.previous_path is not None:
            previous.setdefault(file.previous_path, file.path)
    for ref in agent.files if agent is not None else []:
        key = ref.path if ref.path in entries else previous.get(ref.path, ref.path)
        current = entries.get(key)
        if current is None:
            entries[key] = HandoffFileRef(path=key, access="read", note=ref.note)
        elif current.note is None and ref.note is not None:
            entries[key] = current.model_copy(update={"note": ref.note})
    commits: dict[str, HandoffCommitRef] = {}
    for commit in system.commits if system is not None else []:
        commits.setdefault(commit.sha, commit)
    checks = [HandoffCheckRef.model_validate(c.model_dump()) for c in agent.checks] if agent is not None else []
    return HandoffRefs(
        files=list(entries.values())[:REF_LIST_MAX],
        commits=list(commits.values())[:REF_LIST_MAX],
        pr_url=(system.pr_url if system is not None else None) or pr_url,
        checks=checks[:REF_LIST_MAX],
    )


async def _next_version(session: AsyncSession, card_id: uuid.UUID, column_key: str) -> int:
    """Legacy per-(card, column) counter, still written for the API that reads versions by column (D12)."""
    current = await session.scalar(
        select(func.max(CardHandoff.version)).where(
            CardHandoff.card_id == card_id, CardHandoff.column_key == column_key
        )
    )
    return (current or 0) + 1


async def _next_seq(session: AsyncSession, card_id: uuid.UUID) -> int:
    """Next position in the card's global order: what makes one agent's version newer than another's (D3)."""
    current = await session.scalar(select(func.max(CardHandoff.seq)).where(CardHandoff.card_id == card_id))
    return (current or 0) + 1


async def create_version(
    session: AsyncSession,
    card: TaskCard,
    column_key: str,
    content: HandoffContent,
    *,
    origin: HandoffOrigin,
    agent_run_id: uuid.UUID | None = None,
    edited_by: uuid.UUID | None = None,
    refs: HandoffRefs | None = None,
    agent_refs_status: AgentRefsStatus | None = None,
    agent_id: uuid.UUID | None = None,
    agent_version: int | None = None,
    agent_name: str | None = None,
    step_index: int | None = None,
    warnings: list[dict[str, Any]] | None = None,
) -> CardHandoff:
    """Saves the next `seq` of the card, attributed to the agent, and commits (R9). The card row is locked
    meanwhile; the unique (card, seq) key backs it where the lock is ignored (SQLite), with one retry."""
    if agent_refs_status is not None and agent_refs_status not in AGENT_REFS_STATUSES:
        raise ValueError(f"agent_refs_status must be one of {sorted(AGENT_REFS_STATUSES)} or None")
    for attempt in range(2):
        await session.execute(select(TaskCard.id).where(TaskCard.id == card.id).with_for_update())
        handoff = CardHandoff(
            project_id=card.project_id,
            card_id=card.id,
            board_id=card.board_id,
            column_key=column_key,
            version=await _next_version(session, card.id, column_key),
            seq=await _next_seq(session, card.id),
            agent_id=agent_id,
            agent_version=agent_version,
            agent_name=agent_name,
            step_index=step_index,
            warnings=warnings or None,
            content=content.model_dump(),
            refs=stored_refs(refs),
            agent_refs_status=agent_refs_status,
            origin=origin,
            agent_run_id=agent_run_id,
            edited_by=edited_by,
        )
        session.add(handoff)
        try:
            await session.commit()
        except IntegrityError:
            await session.rollback()
            if attempt:
                raise
            continue
        return handoff
    raise AssertionError("unreachable")


async def broadcast(handoff: CardHandoff) -> None:
    await manager.broadcast(
        handoff.project_id,
        CardHandoffEvent(card_id=handoff.card_id, column_key=handoff.column_key, version=handoff.version),
    )


# ---------- reading and human edits (US3) ----------


_SSH_SCP = re.compile(r"^[\w.-]+@([\w.-]+):(?!//)(.+)$")
_SSH_URL = re.compile(r"^ssh://(?:[\w.-]+@)?([\w.-]+)(?::\d+)?/(.+)$", re.I)
_HTTP_URL = re.compile(r"^(https?)://(?:[^/@\s]+@)?([^/\s]+)/(.+)$", re.I)


def commit_url(repo_url: str | None, sha: str) -> str | None:
    """Link to a commit of the card's repository: SSH forms become https, http(s) keeps its scheme (local
    mock), `.git` and trailing `/` are dropped. Unknown formats give None; the sha stays visible."""
    if not repo_url:
        return None
    raw = repo_url.strip()
    if m := _SSH_SCP.match(raw) or _SSH_URL.match(raw):
        scheme, host, path = "https", m.group(1), m.group(2)
    elif m := _HTTP_URL.match(raw):
        scheme, host, path = m.group(1).lower(), m.group(2), m.group(3)
    else:
        return None
    path = path.split("?")[0].split("#")[0].strip("/").removesuffix(".git").strip("/")
    return f"{scheme}://{host}/{path}/commit/{sha}" if path else None


async def _repo_url(session: AsyncSession, card: TaskCard) -> str | None:
    if card.repository_id is None:
        return None
    repository = card.repository or await session.get(ProjectRepository, card.repository_id)
    return repository.repo_url if repository is not None else None


def _read_refs(refs: HandoffRefs | None, repo_url: str | None) -> CardHandoffRefsRead | None:
    if refs is None:
        return None
    data = refs.model_dump()
    data["commits"] = [
        CardHandoffCommitRead(**c, url=commit_url(repo_url, c["sha"])) for c in data["commits"]
    ]
    return CardHandoffRefsRead.model_validate(data)


async def _read(session: AsyncSession, card: TaskCard, handoff: CardHandoff) -> CardHandoffRead:
    author = await session.get(User, handoff.edited_by) if handoff.edited_by else None
    return CardHandoffRead(
        id=handoff.id,
        column_key=handoff.column_key,
        column_name=await board_service.column_name(session, card.board_id, handoff.column_key),
        version=handoff.version,
        origin=handoff.origin,
        agent_run_id=handoff.agent_run_id,
        seq=handoff.seq,
        agent_id=handoff.agent_id,
        agent_name=handoff.agent_name,
        agent_version=handoff.agent_version,
        step_index=handoff.step_index,
        warnings=handoff.warnings,
        edited_by=HandoffAuthor.model_validate(author) if author is not None else None,
        created_at=handoff.created_at,
        content=HandoffContent.model_validate(handoff.content, context={"produce": ()}),
        refs=_read_refs(_stored_refs(handoff), await _repo_url(session, card)),
    )


def _group_key(handoff: CardHandoff) -> str:
    return str(handoff.agent_id) if handoff.agent_id is not None else f"column:{handoff.column_key}"


def _editable_extras(produce: ContextProduce | None, latest: CardHandoff) -> list[HandoffEditableExtra]:
    """Extras a human edit may fill: the manifest's declared ones (with their own ceiling) and the ones the latest
    version carries (the contract's ceiling). Extras are never created from the tab (D15)."""
    ceiling = get_limits().extra_max_chars_max
    declared = {e.key: e.max_chars for e in produce.extras} if produce is not None else {}
    present = (latest.content or {}).get("extras") or {}
    keys = [*declared, *sorted(k for k in present if k not in declared)]
    return [HandoffEditableExtra(key=k, max_chars=declared.get(k, ceiling), declared=k in declared) for k in keys]


async def list_for_card(session: AsyncSession, card: TaskCard) -> CardHandoffsRead:
    """The card's handoffs grouped by producing agent (epic 04edd5a0, D13): the newest version of each with its
    history by `seq`, the extras a human may edit and the producers "Criar handoff" can start from."""
    versions = (
        await session.scalars(
            select(CardHandoff)
            .where(CardHandoff.card_id == card.id, CardHandoff.board_id == card.board_id)
            .order_by(CardHandoff.seq.desc())
        )
    ).all()
    groups: dict[str, list[CardHandoff]] = {}
    for handoff in versions:  # newest first, so the first group seen is the most recent one
        groups.setdefault(_group_key(handoff), []).append(handoff)
    agents = []
    for key, items in groups.items():
        latest = items[0]
        produce = await agent_produce(session, latest.agent_id)
        agents.append(
            CardHandoffAgentRead(
                key=key,
                agent_id=latest.agent_id,
                agent_name=latest.agent_name,
                column_key=latest.column_key,
                column_name=await board_service.column_name(session, card.board_id, latest.column_key),
                latest=await _read(session, card, latest),
                versions=[
                    CardHandoffVersionItem(
                        seq=h.seq,
                        version=h.version,
                        origin=h.origin,
                        created_at=h.created_at,
                        agent_name=h.agent_name,
                        agent_version=h.agent_version,
                    )
                    for h in items
                ],
                editable_extras=_editable_extras(produce, latest),
            )
        )
    return CardHandoffsRead(producers=await _producers(session, card), agents=agents)


async def _producers(session: AsyncSession, card: TaskCard) -> list[HandoffProducer]:
    producing = await _producing_columns(session, card.board_id)
    producers: list[HandoffProducer] = []
    for column in await board_service.active_columns(session, card.board_id):
        if column.key not in producing:
            continue
        steps = await board_service.get_column_steps(session, card.board_id, column.key)
        seen: set[uuid.UUID] = set()
        for step in steps:
            if step.agent_id in seen:
                continue
            seen.add(step.agent_id)
            producers.append(
                HandoffProducer(key=column.key, name=column.name, agent_id=step.agent_id, agent_name=step.agent.name)
            )
        if not steps:
            producers.append(HandoffProducer(key=column.key, name=column.name))
    return producers


async def get_version_by_seq(session: AsyncSession, card: TaskCard, seq: int) -> CardHandoffRead:
    handoff = await session.scalar(
        select(CardHandoff).where(
            CardHandoff.card_id == card.id,
            CardHandoff.board_id == card.board_id,
            CardHandoff.seq == seq,
        )
    )
    if handoff is None:
        raise HandoffNotFoundError(f"Versão {seq} do handoff não encontrada")
    return await _read(session, card, handoff)


async def _producing_columns(session: AsyncSession, board_id: uuid.UUID) -> set[str]:
    """Column keys that hold at least one agent whose manifest declares `produce` (epic 04edd5a0, D11)."""
    steps = (await session.scalars(select(PipelineStep).where(PipelineStep.board_id == board_id))).all()
    return {
        step.target
        for step in steps
        if step.agent is not None and produce_from_manifest(step.agent.context_manifest) is not None
    }


async def get_version(session: AsyncSession, card: TaskCard, column_key: str, version: int) -> CardHandoffRead:
    handoff = await session.scalar(
        select(CardHandoff).where(
            CardHandoff.card_id == card.id,
            CardHandoff.board_id == card.board_id,
            CardHandoff.column_key == column_key,
            CardHandoff.version == version,
        )
    )
    if handoff is None:
        raise HandoffNotFoundError(f"Versão {version} do handoff de '{column_key}' não encontrada")
    return await _read(session, card, handoff)


async def latest_for_agent(
    session: AsyncSession,
    card_id: uuid.UUID,
    agent_id: uuid.UUID | None,
    column_key: str | None = None,
    *,
    board_id: uuid.UUID | None = None,
) -> CardHandoff | None:
    """The newest version (highest `seq`) of an agent in the card; without an agent id (versions saved before
    the attribution), of the column (D3)."""
    query = select(CardHandoff).where(CardHandoff.card_id == card_id)
    if board_id is not None:
        query = query.where(CardHandoff.board_id == board_id)
    if agent_id is not None:
        query = query.where(CardHandoff.agent_id == agent_id)
    elif column_key is not None:
        query = query.where(CardHandoff.column_key == column_key, CardHandoff.agent_id.is_(None))
    else:
        return None
    return await session.scalar(query.order_by(CardHandoff.seq.desc()).limit(1))


_BUSY = (CardStatus.RUNNING, CardStatus.QUEUED, CardStatus.WAITING_SLOT, CardStatus.WAITING_CLONE)


def _check_extras(
    content: HandoffContent, produce: ContextProduce | None, previous: CardHandoff | None
) -> None:
    """A human edit never cuts: extras must be declared by the manifest or already in the latest version, each within
    its ceiling, and together within the delivery ceiling (D13). Lengths count code points, as the browser does."""
    limits = get_limits()
    declared = {e.key: e.max_chars for e in produce.extras} if produce is not None else {}
    present = ((previous.content or {}).get("extras") or {}) if previous is not None else {}
    for key, text in sorted(content.extras.items()):
        if key not in declared and key not in present:
            raise HandoffExtraNotEditableError(
                f"O extra '{key}' não é declarado pelo agente nem existe na última versão",
                errors=[{"loc": ["content", "extras", key], "msg": "handoff_extra_not_editable"}],
            )
        ceiling = declared.get(key, limits.extra_max_chars_max)
        if len(text) > ceiling:
            raise HandoffExtraTooLongError(
                f"O extra '{key}' tem {len(text)} caracteres; o limite é {ceiling}",
                errors=[{"loc": ["content", "extras", key], "msg": "handoff_extra_too_long"}],
            )
    total = sum(len(t) for t in content.extras.values())
    if total > limits.extras_total_max_chars:
        raise HandoffExtrasTotalTooLongError(
            f"Os extras somam {total} caracteres; o limite é {limits.extras_total_max_chars}",
            errors=[{"loc": ["content", "extras"], "msg": "handoff_extras_total_too_long"}],
        )


async def _column_of_agent(session: AsyncSession, card: TaskCard, agent_id: uuid.UUID) -> str | None:
    """The active producing column where the agent has a step, when it has no version yet."""
    producing = await _producing_columns(session, card.board_id)
    for column in await board_service.active_columns(session, card.board_id):
        if column.key in producing and any(
            s.agent_id == agent_id for s in await board_service.get_column_steps(session, card.board_id, column.key)
        ):
            return column.key
    return None


async def create_human(
    session: AsyncSession, card: TaskCard, data: CardHandoffCreate, user_id: uuid.UUID | None
) -> CardHandoffRead:
    """A new `human` version of an agent's handoff (epic 04edd5a0, D13). It never goes through `apply_produce`: what
    is above a ceiling is refused with 422, not cut."""
    if card.status in _BUSY or card.current_job_id is not None:
        raise CardRunningError("O card está em execução; edite o handoff quando terminar.")
    # The edit is a new version of the same agent: it takes the author, and the references, of that agent's
    # latest version (D15, D7). Without an agent, of the column's latest unattributed version (D14).
    previous = await latest_for_agent(session, card.id, data.agent_id, data.column_key, board_id=card.board_id)
    column_key = data.column_key
    if column_key is None and data.agent_id is not None:
        column_key = previous.column_key if previous is not None else await _column_of_agent(session, card, data.agent_id)
    column = await board_service.find_column(session, card.board_id, column_key) if column_key else None
    if (
        column is None
        or column.removed_at is not None
        or column_key not in await _producing_columns(session, card.board_id)
    ):
        raise HandoffColumnNotProducerError(
            "Só colunas ativas com agente que produz handoff recebem uma nova versão",
            errors=[{"loc": ["column_key"], "msg": "handoff_column_not_producer"}],
        )
    agent_id = data.agent_id or (previous.agent_id if previous is not None else None)
    agent_name = previous.agent_name if previous is not None else None
    agent_version = previous.agent_version if previous is not None else None
    if previous is None and agent_id is not None:
        agent = await session.get(Agent, agent_id)
        if agent is not None:
            agent_name = agent.name
            agent_version = agent.version
    _check_extras(data.content, await agent_produce(session, agent_id), previous)
    handoff = await create_version(
        session,
        card,
        column.key,
        data.content,
        origin=HandoffOrigin.HUMAN,
        edited_by=user_id,
        refs=None if previous is None else _stored_refs(previous),
        agent_id=agent_id,
        agent_version=agent_version,
        agent_name=agent_name,
        step_index=previous.step_index if previous is not None else None,
    )
    await broadcast(handoff)
    return await _read(session, card, handoff)
