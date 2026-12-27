"""The discover agent's reply envelope (R5, contracts/agent-envelope.md) and the texts sent back to it.

The runner returns the agent's final answer untouched; the envelope is found and validated here, so
the rule lives in one place and a malformed answer still reaches the user as plain text.
"""

import json
import re
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Annotated, Any, Final, Literal, Protocol, cast, overload

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    TypeAdapter,
    ValidationError,
    field_validator,
    model_validator,
)
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import DiscoverAuthor, DiscoverMessageKind, DiscoverMessageState, DiscoverTurnKind
from app.schemas.discover import DiscoverAnswer, DiscoverOption, DiscoverQuestion
from app.services import structured_output
from app.services import usage as usage_service

TRANSCRIPT_LIMIT = 200_000
TRANSCRIPT_CUT_MARKER = "[… histórico anterior omitido …]\n\n"
_JSON_BLOCK = re.compile(r"```json[ \t]*\r?\n(.*?)```", re.DOTALL)


def _not_blank(value: str) -> str:
    if not value.strip():
        raise ValueError("must not be blank")
    return value


Filled = Annotated[str, AfterValidator(_not_blank)]


class _Envelope(BaseModel):
    model_config = ConfigDict(extra="ignore")


class EnvelopeOption(DiscoverOption):
    label: Filled


class EnvelopeQuestion(DiscoverQuestion):
    question: Filled
    header: Filled
    options: list[EnvelopeOption] = Field(min_length=2, max_length=4)  # type: ignore[assignment]

    @field_validator("options")
    @classmethod
    def _unique_labels(cls, options: list[EnvelopeOption]) -> list[EnvelopeOption]:
        labels = [o.label.strip() for o in options]
        if len(set(labels)) != len(labels):
            raise ValueError("option labels must be unique within a question")
        # Several recommended options: only the first one counts.
        first = next((i for i, o in enumerate(options) if o.recommended), None)
        return [o.model_copy(update={"recommended": i == first}) for i, o in enumerate(options)]


class TextEnvelope(_Envelope):
    type: Literal["text"]
    text: Filled


class QuestionsEnvelope(_Envelope):
    type: Literal["questions"]
    # Optional Markdown shown above the questions card.
    text: str | None = None
    questions: list[EnvelopeQuestion] = Field(min_length=1, max_length=4)


class PrdEnvelope(_Envelope):
    """Only valid as the answer of a close turn."""

    type: Literal["prd"]
    title: Filled
    objective: Filled
    prd: Filled


REQUIREMENT_REF = re.compile(r"^(RF|RNF|US)-\d+$")
REQUIREMENT_EXCERPT_MAX = 200
DECISION_KEY = re.compile(r"^D\d+$")


def _requirement_ref(value: str) -> str:
    """`RF-03`, `RNF-01`, `US-02`, or a quote of the PRD of at most 200 characters."""
    value = value.strip()
    if not value:
        raise ValueError("must not be blank")
    if not REQUIREMENT_REF.match(value) and len(value) > REQUIREMENT_EXCERPT_MAX:
        raise ValueError(f"a quoted requirement has at most {REQUIREMENT_EXCERPT_MAX} characters")
    return value


class EnvelopeDecision(BaseModel):
    model_config = ConfigDict(extra="ignore")

    # Missing or repeated keys are assigned by the backend.
    key: str | None = None
    title: Annotated[Filled, Field(max_length=200)]
    description: Filled
    requirement_refs: list[Annotated[str, AfterValidator(_requirement_ref)]] = Field(default_factory=list)
    repositories: list[str] | None = None
    cross_cutting: bool = False
    tradeoffs: Filled
    impacts: Filled
    adr: str | None = None

    @field_validator("key")
    @classmethod
    def _key(cls, value: str | None) -> str | None:
        value = (value or "").strip().upper()
        return value if DECISION_KEY.match(value) else None

    @field_validator("repositories")
    @classmethod
    def _repositories(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        return [item.strip() for item in value if item.strip()]

    @model_validator(mode="after")
    def _refs_or_cross_cutting(self) -> "EnvelopeDecision":
        if not self.requirement_refs and not self.cross_cutting:
            raise ValueError("a decision without requirement_refs must be cross_cutting")
        return self


class DecisionsEnvelope(_Envelope):
    """Only valid as the answer of a technical close turn (feature 029, contracts/agent-envelope.md)."""

    type: Literal["decisions"]
    # Required on the initial round, optional on a review (checked when the round is applied).
    summary: str | None = None
    decisions: list[EnvelopeDecision] = Field(default_factory=list)
    removed: list[str] = Field(default_factory=list)


CloseEnvelope = PrdEnvelope | DecisionsEnvelope
ChatStructuredEnvelope = Annotated[QuestionsEnvelope | TextEnvelope, Field(discriminator="type")]
Envelope = Annotated[
    TextEnvelope | QuestionsEnvelope | PrdEnvelope | DecisionsEnvelope, Field(discriminator="type")
]
_envelope_adapter: TypeAdapter[Envelope] = TypeAdapter(Envelope)
_UNLABELED_JSON_BLOCK = re.compile(r"```[ \t]*\r?\n\s*\{.*?\}\s*```", re.DOTALL)
_OPEN_JSON_FENCE = re.compile(r"```json\b", re.IGNORECASE)
# What each close turn must answer with; chat turns accept neither.
_CLOSE_ENVELOPES: dict[DiscoverTurnKind, type[BaseModel]] = {
    DiscoverTurnKind.CLOSE: PrdEnvelope,
    DiscoverTurnKind.TECH_CLOSE: DecisionsEnvelope,
}


def looks_like_json_attempt(output: str) -> bool:
    """True when a chat reply visibly tried to emit a JSON envelope (FR-007, SC-004).

    Plain conversational Markdown (including typed code fences like ```python / ```ts) returns False,
    guaranteeing zero normalization calls on normal text turns.
    """
    stripped = output.strip()
    if not stripped:
        return False
    if stripped.startswith("{"):
        return True
    if _JSON_BLOCK.search(stripped) or _OPEN_JSON_FENCE.search(stripped):
        return True
    for block in _UNLABELED_JSON_BLOCK.findall(stripped):
        if '"type"' in block or '"questions"' in block:
            return True
    return False


def _candidate(output: str) -> Any:
    """The whole output as JSON, else the last ```json block; None when neither parses."""
    try:
        return json.loads(output)
    except ValueError:
        pass
    blocks = _JSON_BLOCK.findall(output)
    if not blocks:
        return None
    try:
        return json.loads(blocks[-1])
    except ValueError:
        return None


def parse_envelope(
    output: str, kind: DiscoverTurnKind
) -> TextEnvelope | QuestionsEnvelope | PrdEnvelope | DecisionsEnvelope | None:
    """The validated envelope of the agent's answer, or None.

    None means: in a chat turn, show the raw output as text (FR-010); in a close turn, the close failed.
    A `prd` envelope is only accepted in a close turn and a `decisions` one in a technical close turn,
    which accept nothing else.
    """
    data = _candidate(output.strip())
    if not isinstance(data, dict):
        return None
    try:
        envelope = _envelope_adapter.validate_python(data)
    except ValidationError:
        return None
    expected = _CLOSE_ENVELOPES.get(kind)
    if expected is not None:
        return envelope if isinstance(envelope, expected) else None
    return None if isinstance(envelope, CloseEnvelope) else envelope


# ---------- card generation (feature 029, US4) ----------

CARD_TITLE_MAX = 300


class EnvelopeCard(BaseModel):
    model_config = ConfigDict(extra="ignore")

    title: Annotated[Filled, Field(max_length=CARD_TITLE_MAX)]
    description: str = ""
    repository: str | None = None
    requirement_refs: list[Annotated[str, AfterValidator(_requirement_ref)]] = Field(default_factory=list)
    decision_keys: list[str] = Field(default_factory=list)

    @field_validator("repository")
    @classmethod
    def _repository(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None

    @field_validator("decision_keys")
    @classmethod
    def _keys(cls, keys: list[str]) -> list[str]:
        return [key.strip().upper() for key in keys if key.strip()]

    @model_validator(mode="after")
    def _traceable(self) -> "EnvelopeCard":
        # Every card traces back to the PRD or to a decision (SC-002).
        if not self.requirement_refs and not self.decision_keys:
            raise ValueError("a card needs requirement_refs or decision_keys")
        return self


class CardsEnvelope(_Envelope):
    """The card generator's answer (contracts/agent-envelope.md)."""

    type: Literal["cards"]
    cards: list[EnvelopeCard] = Field(min_length=1)


def parse_cards_envelope(output: str) -> CardsEnvelope | None:
    """The validated `cards` envelope of the generator's output, or None (the job then fails)."""
    data = _candidate(output.strip())
    if not isinstance(data, dict):
        return None
    try:
        return CardsEnvelope.model_validate(data)
    except ValidationError:
        return None


# ---------- structured fallback normalization (feature 034, T021, FR-006..FR-008, FR-014) ----------

_PRD_CONTRACT_INSTRUCTIONS: Final[str] = (
    "Target contract: PrdEnvelope (type='prd', title, objective, prd).\n"
    "- Extract non-blank 'title', 'objective', and 'prd' (full PRD Markdown) ONLY when genuine PRD content "
    "(problem/context, objective, and substantive requirements/sections) is explicitly present in raw_output.\n"
    "- NEVER invent, guess, or fabricate requirements, objectives, titles, or PRD sections.\n"
    "- If raw_output is empty, an error/refusal, or conversational text without a genuine PRD, "
    "return outcome='unrecoverable'."
)

_DECISIONS_CONTRACT_INSTRUCTIONS: Final[str] = (
    "Target contract: DecisionsEnvelope (type='decisions', summary, decisions, removed).\n"
    "- Extract 'summary' ONLY when an architectural summary is explicitly present in raw_output; "
    "keep summary=None when omitted (NEVER invent a summary).\n"
    "- Extract each decision ('key' as D<n> when present, 'title' <= 200 chars, 'description', "
    "'requirement_refs' as RF-xx/RNF-xx/US-xx or short quote <= 200 chars, 'repositories' as the list of "
    "repository aliases, owner/repo slugs, or workspace folders explicitly cited as altered by the decision "
    "(empty list [] only for conceptual project-level decisions; keep None only when not mentioned in raw_output), "
    "'cross_cutting' true only when explicitly transversal without requirement_refs, 'tradeoffs', 'impacts', "
    "and optional 'adr') and 'removed' ONLY from content explicitly present in raw_output.\n"
    "- NEVER invent technical decisions, descriptions, rationales/tradeoffs, impacts, repository references, "
    "or requirement references.\n"
    "- If raw_output lacks explicit technical decisions (and has no explicit review removals or summary updates), "
    "return outcome='unrecoverable'."
)

_CHAT_CONTRACT_INSTRUCTIONS: Final[str] = (
    "Target contract: ChatStructuredEnvelope — either QuestionsEnvelope (type='questions', optional 'text', "
    "1 to 4 'questions' each with non-blank 'header', 'question', 'multiSelect', and 2 to 4 unique-label 'options') "
    "or TextEnvelope (type='text', non-blank 'text').\n"
    "- Normalize malformed 'questions' or 'text' JSON envelope attempts using ONLY questions, options, descriptions, "
    "and text explicitly written in raw_output.\n"
    "- When a question in raw_output has more than 4 options or duplicate option labels, consolidate or trim to "
    "2–4 unique options strictly from the options explicitly present in raw_output without inventing new questions "
    "or unrelated options.\n"
    "- If raw_output is empty, blank, or has no usable question or text content, return outcome='unrecoverable'."
)

_CARDS_CONTRACT_INSTRUCTIONS: Final[str] = (
    "Target contract: CardsEnvelope (type='cards', cards with at least 1 item).\n"
    "- Extract 'cards' in their exact order ('title' <= 300 chars, 'description' preserving acceptance criteria "
    "and details from raw_output, optional 'repository' as the repository alias, owner/repo slug, or workspace "
    "folder explicitly assigned to the card (keep None when omitted in raw_output), 'requirement_refs', and "
    "'decision_keys' such as D1, D2) ONLY when explicit backlog card definitions with traceability "
    "(requirement_refs and/or decision_keys) exist in raw_output.\n"
    "- NEVER fabricate or invent backlog cards, titles, descriptions, acceptance criteria, repository references, "
    "requirement references, or decision keys.\n"
    "- If raw_output is empty, an error/refusal, or lacks explicit traceable card definitions, "
    "return outcome='unrecoverable'."
)


async def _record_normalization_usage(
    session: AsyncSession,
    *,
    outcome: structured_output.StructuredCallOutcome[Any],
    project_id: uuid.UUID,
    epic_id: uuid.UUID | None,
) -> None:
    if outcome.usage is not None:
        await usage_service.record_backend_usage_safely(
            session,
            project_id=project_id,
            epic_id=epic_id,
            run_status="failed" if outcome.status == "failed" else "success",
            usage=outcome.usage,
        )


@overload
async def normalize_discover_envelope(
    session: AsyncSession,
    raw_output: str,
    kind: Literal[DiscoverTurnKind.CLOSE],
    *,
    project_id: uuid.UUID,
    epic_id: uuid.UUID | None = None,
    agent_model_identifier: str | None = None,
    agent_model_id: uuid.UUID | None = None,
) -> PrdEnvelope | None: ...


@overload
async def normalize_discover_envelope(
    session: AsyncSession,
    raw_output: str,
    kind: Literal[DiscoverTurnKind.TECH_CLOSE],
    *,
    project_id: uuid.UUID,
    epic_id: uuid.UUID | None = None,
    agent_model_identifier: str | None = None,
    agent_model_id: uuid.UUID | None = None,
) -> DecisionsEnvelope | None: ...


@overload
async def normalize_discover_envelope(
    session: AsyncSession,
    raw_output: str,
    kind: Literal[DiscoverTurnKind.CHAT],
    *,
    project_id: uuid.UUID,
    epic_id: uuid.UUID | None = None,
    agent_model_identifier: str | None = None,
    agent_model_id: uuid.UUID | None = None,
) -> QuestionsEnvelope | TextEnvelope | None: ...


@overload
async def normalize_discover_envelope(
    session: AsyncSession,
    raw_output: str,
    kind: DiscoverTurnKind,
    *,
    project_id: uuid.UUID,
    epic_id: uuid.UUID | None = None,
    agent_model_identifier: str | None = None,
    agent_model_id: uuid.UUID | None = None,
) -> PrdEnvelope | DecisionsEnvelope | QuestionsEnvelope | TextEnvelope | None: ...


async def normalize_discover_envelope(
    session: AsyncSession,
    raw_output: str,
    kind: DiscoverTurnKind,
    *,
    project_id: uuid.UUID,
    epic_id: uuid.UUID | None = None,
    agent_model_identifier: str | None = None,
    agent_model_id: uuid.UUID | None = None,
) -> PrdEnvelope | DecisionsEnvelope | QuestionsEnvelope | TextEnvelope | None:
    """Normalizes a malformed Discover reply (`CLOSE`, `TECH_CLOSE`, or `CHAT` JSON attempt) via Instructor."""
    if not raw_output or not raw_output.strip():
        return None
    if kind == DiscoverTurnKind.CHAT and not looks_like_json_attempt(raw_output):
        return None

    schema: type[Any]
    if kind == DiscoverTurnKind.CLOSE:
        schema = PrdEnvelope
        instructions = _PRD_CONTRACT_INSTRUCTIONS
    elif kind == DiscoverTurnKind.TECH_CLOSE:
        schema = DecisionsEnvelope
        instructions = _DECISIONS_CONTRACT_INSTRUCTIONS
    else:
        schema = cast(type[QuestionsEnvelope | TextEnvelope], ChatStructuredEnvelope)
        instructions = _CHAT_CONTRACT_INSTRUCTIONS

    outcome = await structured_output.extract_or_fail(
        session,
        schema,
        raw_output=raw_output,
        contract_instructions=instructions,
        agent_model_identifier=agent_model_identifier,
        agent_model_id=agent_model_id,
    )
    await _record_normalization_usage(
        session,
        outcome=outcome,
        project_id=project_id,
        epic_id=epic_id,
    )
    if outcome.status != "extracted" or outcome.data is None:
        return None
    if (
        isinstance(outcome.data, DecisionsEnvelope)
        and not outcome.data.decisions
        and not outcome.data.removed
        and not (outcome.data.summary or "").strip()
    ):
        return None
    result: PrdEnvelope | DecisionsEnvelope | QuestionsEnvelope | TextEnvelope = outcome.data
    return result


async def normalize_cards_envelope(
    session: AsyncSession,
    raw_output: str,
    *,
    project_id: uuid.UUID,
    epic_id: uuid.UUID | None = None,
    agent_model_identifier: str | None = None,
    agent_model_id: uuid.UUID | None = None,
) -> CardsEnvelope | None:
    """Normalizes a malformed `generate_cards` output into `CardsEnvelope` via Instructor."""
    if not raw_output or not raw_output.strip():
        return None

    outcome = await structured_output.extract_or_fail(
        session,
        CardsEnvelope,
        raw_output=raw_output,
        contract_instructions=_CARDS_CONTRACT_INSTRUCTIONS,
        agent_model_identifier=agent_model_identifier,
        agent_model_id=agent_model_id,
    )
    await _record_normalization_usage(
        session,
        outcome=outcome,
        project_id=project_id,
        epic_id=epic_id,
    )
    if outcome.status != "extracted" or outcome.data is None:
        return None
    return outcome.data


def _question(raw: DiscoverQuestion | Mapping[str, Any]) -> DiscoverQuestion:
    return raw if isinstance(raw, DiscoverQuestion) else DiscoverQuestion.model_validate(raw)


def render_answers(
    questions: Sequence[DiscoverQuestion | Mapping[str, Any]], answers: Sequence[DiscoverAnswer]
) -> str:
    """The answers as text for the agent, numbered like the questions (R8). Assumes validated answers."""
    lines = ["Respostas:"]
    for answer in sorted(answers, key=lambda a: a.index):
        q = _question(questions[answer.index])
        chosen = list(answer.selected)
        if answer.other is not None and answer.other.strip():
            chosen.append(f"Outro: {answer.other.strip()}")
        lines.append(f"{answer.index + 1}. [{q.header}] {q.question} → {', '.join(chosen)}")
    return "\n".join(lines)


class TranscriptMessage(Protocol):
    """What the transcript reads from a message; DiscoverMessage satisfies it."""

    @property
    def author(self) -> str: ...
    @property
    def kind(self) -> str: ...
    @property
    def body(self) -> str | None: ...
    @property
    def payload(self) -> dict[str, Any] | None: ...
    @property
    def state(self) -> str: ...


@dataclass(frozen=True)
class TranscriptEntry:
    author: str
    kind: str
    body: str | None = None
    payload: dict[str, Any] | None = None
    state: str = DiscoverMessageState.NORMAL


def _render_questions(body: str | None, payload: Mapping[str, Any] | None) -> str:
    parts = [body.strip()] if body and body.strip() else []
    items = []
    for i, raw in enumerate((payload or {}).get("questions", [])):
        q = _question(raw)
        lines = [f"{i + 1}. [{q.header}] {q.question}"]
        for option in q.options:
            label = f"{option.label} (recomendada)" if option.recommended else option.label
            lines.append(f"   - {label}: {option.description}" if option.description else f"   - {label}")
        items.append("\n".join(lines))
    if items:
        parts.append("\n".join(items))
    return "\n\n".join(parts)


def _block(message: TranscriptMessage) -> str | None:
    """One message as a transcript block; None for what the agent never saw (system, failed sends)."""
    if message.author == DiscoverAuthor.USER:
        if message.state == DiscoverMessageState.FAILED or not message.body:
            return None
        return f"### Usuário\n{message.body}"
    if message.author == DiscoverAuthor.AGENT:
        if message.kind == DiscoverMessageKind.QUESTIONS:
            content = _render_questions(message.body, message.payload)
        else:
            content = message.body or ""
        return f"### Agente\n{content}"
    return None


def render_transcript(messages: Sequence[TranscriptMessage], limit: int = TRANSCRIPT_LIMIT) -> str:
    """The conversation as text for the runner's fallback when the session is gone (R3).

    Above `limit` characters it keeps the most recent messages and starts with a cut marker.
    """
    blocks = [block for message in messages if (block := _block(message)) is not None]
    full = "\n\n".join(blocks)
    if len(full) <= limit:
        return full
    budget = limit - len(TRANSCRIPT_CUT_MARKER)
    kept: list[str] = []
    size = 0
    for block in reversed(blocks):
        extra = len(block) + (2 if kept else 0)
        if size + extra > budget:
            break
        kept.append(block)
        size += extra
    tail = "\n\n".join(reversed(kept)) if kept else full[-budget:]
    return TRANSCRIPT_CUT_MARKER + tail
