"""Discover REST API (contracts/discover-api.md)."""

import uuid
from datetime import datetime
from typing import Annotated, Any

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from app.models.discover import IDEA_CONTEXT_CHARS_MAX, IDEA_FILES_MAX, IDEA_LINKS_MAX, IDEA_TEXT_MAX
from app.models.enums import (
    DiscoverAuthor,
    DiscoverMessageKind,
    DiscoverMessageState,
    DiscoverTurnKind,
    DiscoverTurnStatus,
    IdeaStatus,
)
from app.schemas.agents import FallbackStatus
from app.schemas.user import UserRef
from app.services.fallback_errors import FallbackReasonCode


def _stripped(value: str) -> str:
    value = value.strip()
    if not value:
        raise ValueError("must not be blank")
    return value


def _within_text_limit(value: str) -> str:
    if len(value) > IDEA_TEXT_MAX:
        raise ValueError(f"must have at most {IDEA_TEXT_MAX} characters")
    return value


# 1 to 20,000 characters after strip.
IdeaText = Annotated[str, AfterValidator(_stripped), AfterValidator(_within_text_limit)]
NonBlank = Annotated[str, AfterValidator(_stripped)]


# ---------- questions and answers ----------


class DiscoverOption(BaseModel):
    label: str
    description: str = ""
    recommended: bool = False


class DiscoverQuestion(BaseModel):
    question: str
    header: str
    options: list[DiscoverOption]
    multiSelect: bool = False  # noqa: N815 - the AskUserQuestion field name, kept for the agent and the UI


class DiscoverAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    index: int = Field(ge=0)
    selected: list[str] = Field(default_factory=list)
    other: str | None = None


# ---------- reads ----------


class IdeaMessageRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    seq: int
    author: DiscoverAuthor
    kind: DiscoverMessageKind
    body: str | None
    payload: dict[str, Any] | None
    state: DiscoverMessageState
    turn_id: uuid.UUID | None
    created_at: datetime


class IdeaTurnRead(BaseModel):
    id: uuid.UUID
    kind: DiscoverTurnKind
    status: DiscoverTurnStatus
    agent_name: str | None
    # Reasoning effort the turn's snapshot recorded (epic f075e931, D13); null when the agent has none.
    # Optional in the read model so turns snapshotted before the epic still validate.
    effort: str | None = None
    started_at: datetime
    finished_at: datetime | None


class IdeaDraft(BaseModel):
    title: str
    objective: str
    prd: str
    drafted_at: datetime


class IdeaSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    project_id: uuid.UUID
    title: str
    status: IdeaStatus
    created_at: datetime
    updated_at: datetime  # last activity
    epic_id: uuid.UUID | None
    has_active_turn: bool


class IdeaFileRead(BaseModel):
    """A file of the context, without its content (D3): the content only leaves through the file endpoint."""

    id: uuid.UUID
    name: str
    char_count: int
    byte_size: int
    created_by: UserRef | None
    created_at: datetime


class IdeaLinkRead(BaseModel):
    """A reference link of the context (D3): the address and what the people wrote about it, never its page."""

    id: uuid.UUID
    url: str
    title: str | None
    description: str | None
    created_by: UserRef | None
    created_at: datetime


class IdeaFileContentRead(IdeaFileRead):
    """A file of the context with its content: what GET /ideas/{id}/files/{file_id} answers (D3)."""

    content: str


class ContextLimit(BaseModel):
    used: int
    max: int


class ContextLimits(BaseModel):
    files: ContextLimit
    chars: ContextLimit
    links: ContextLimit


class IdeaContextRead(BaseModel):
    """What the idea carries as context, with how much of each limit it uses (D3, D5)."""

    files: list[IdeaFileRead] = Field(default_factory=list)
    links: list[IdeaLinkRead] = Field(default_factory=list)
    limits: ContextLimits = Field(
        default_factory=lambda: ContextLimits(
            files=ContextLimit(used=0, max=IDEA_FILES_MAX),
            chars=ContextLimit(used=0, max=IDEA_CONTEXT_CHARS_MAX),
            links=ContextLimit(used=0, max=IDEA_LINKS_MAX),
        )
    )


class IdeaRead(IdeaSummary):
    initial_text: str
    messages: list[IdeaMessageRead]  # ordered by seq
    active_turn: IdeaTurnRead | None
    draft: IdeaDraft | None
    closed_at: datetime | None
    discarded_at: datetime | None
    started_at: datetime | None
    context_revision: int
    context: IdeaContextRead = Field(default_factory=IdeaContextRead)
    # The latest turn when it is a failed retryable turn (chat, close or tech_close) of an editable
    # conversation: what "Tentar novamente" retries (D1/D4).
    retry_turn_id: uuid.UUID | None = None


class RestartPreview(BaseModel):
    """What restarting from `message_id` would discard (recomeçar conversas, D5); the restart checks it again."""

    message_id: uuid.UUID
    # The chosen reply and every active message after it.
    messages_count: int
    # The PRD draft came from the discarded part of the conversation and is cleared.
    draft_discarded: bool
    # The idea was confirmed into an epic in planning: restarting reopens it and puts the epic's product
    # in review, blocking the technical actions and the approval until the PRD is confirmed again (D6/D7).
    reopens_product: bool = False
    # A technical restart (D9): the seqs of the rounds it reverts (the reply's round reopens, later ones are
    # archived) and the keys of the decisions they changed, which go back to how they were before.
    rounds_reverted: list[int] = Field(default_factory=list)
    decisions_reverted: list[str] = Field(default_factory=list)


class IdeaPage(BaseModel):
    items: list[IdeaSummary]
    next_offset: int | None
    # Ideas that meet the filters, and the project's product ideas without them (D2).
    total: int
    project_total: int


# ---------- requests ----------


class IdeaCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: IdeaText


class IdeaTextUpdate(BaseModel):
    """`expected_revision` is the `context_revision` the editor read: a stale one is refused (D6)."""

    model_config = ConfigDict(extra="forbid")

    text: IdeaText
    expected_revision: int = Field(ge=0)


class IdeaTitleUpdate(BaseModel):
    """`expected_title` is the title the editor read: a different one is refused (D3). Both fields are only
    bounded here; the service normalizes and validates the new title (D4)."""

    model_config = ConfigDict(extra="forbid")

    title: str = Field(max_length=1000)
    expected_title: str = Field(max_length=1000)


class IdeaStart(BaseModel):
    """`expected_revision` is the `context_revision` the confirmation summarized: a stale one is refused (D6)."""

    model_config = ConfigDict(extra="forbid")

    expected_revision: int = Field(ge=0)


# Guards of the payload, not the rules of the files: the service validates those and answers per file (D4).
IDEA_FILES_PER_REQUEST_MAX = 20
IDEA_FILE_CONTENT_PAYLOAD_MAX = 1_000_000
IDEA_FILE_NAME_PAYLOAD_MAX = 1_000


class IdeaFileCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(max_length=IDEA_FILE_NAME_PAYLOAD_MAX)
    content: str = Field(max_length=IDEA_FILE_CONTENT_PAYLOAD_MAX)


class IdeaFilesCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    files: list[IdeaFileCreate] = Field(min_length=1, max_length=IDEA_FILES_PER_REQUEST_MAX)


# Guards of the payload too: the rules of the address, title and description answer with `link_invalid`.
IDEA_LINK_URL_PAYLOAD_MAX = 10_000
IDEA_LINK_TEXT_PAYLOAD_MAX = 5_000


class IdeaLinkCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    url: str = Field(max_length=IDEA_LINK_URL_PAYLOAD_MAX)
    title: str | None = Field(default=None, max_length=IDEA_LINK_TEXT_PAYLOAD_MAX)
    description: str | None = Field(default=None, max_length=IDEA_LINK_TEXT_PAYLOAD_MAX)


class IdeaFileRejection(BaseModel):
    """A file the context did not take, and why: `message` is for the person, `code` for the program."""

    name: str
    code: str
    message: str


class IdeaFilesAdded(BaseModel):
    idea: IdeaRead
    rejected: list[IdeaFileRejection]


class IdeaMessageCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: IdeaText


class IdeaAnswersCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question_message_id: uuid.UUID
    answers: list[DiscoverAnswer]


class IdeaConfirm(BaseModel):
    """The values edited on the review screen, not the stored draft."""

    model_config = ConfigDict(extra="forbid")

    title: Annotated[NonBlank, Field(max_length=300)]
    objective: str = ""
    prd: NonBlank
    board_id: uuid.UUID | None = None


class IdeaTurnFallbackItem(BaseModel):
    """Fallback metadata of a Discover/technical turn (epic 3d2a411e, D6/D7).

    Omits `primary_usage`, `primary_usage_record_id`, tokens and cost: conversations only show the compact notice
    and load redacted primary-attempt logs on demand from `/ideas/{idea_id}/turns/{turn_id}/fallback-logs`.
    """

    model_config = ConfigDict(extra="ignore")

    turn_id: uuid.UUID
    status: FallbackStatus
    reason_code: FallbackReasonCode | None = None
    reason_summary: str | None = None
    model: str | None = None
    title: str | None = None
    harness: str | None = None
    effort: str | None = None
    error: str | None = None
    primary_model: str | None = None
    primary_harness: str | None = None
    primary_effort: str | None = None
    primary_error: str | None = None
    primary_logs_available: bool = False
    primary_logs_truncated: bool = False


class IdeaConfirmed(BaseModel):
    idea: IdeaRead
    epic_id: uuid.UUID
