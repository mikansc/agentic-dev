import re
import uuid
from datetime import datetime
from typing import Annotated, Any

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ModelWrapValidatorHandler,
    PrivateAttr,
    StringConstraints,
    field_validator,
    model_validator,
)

from app.models.enums import COLUMN_KEY_MAX, CardStatus, CardType, LogStream

_GITHUB_ISSUE_PLAIN_RE = re.compile(r"^#?([1-9][0-9]*)$")
_GITHUB_ISSUE_URL_RE = re.compile(
    r"^https://github\.com/([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)/issues/([1-9][0-9]*)(?:/)?(?:[?#].*)?$"
)


def _clean_title(title: str) -> str:
    title = title.strip()
    if not title:
        raise ValueError("must not be blank")
    return title


def _parse_github_issue_number(value: Any) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool):
        raise ValueError("github_issue_number must be a positive integer or GitHub issue URL")
    if isinstance(value, int):
        if value <= 0:
            raise ValueError("github_issue_number must be a positive integer")
        return value
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        match = _GITHUB_ISSUE_PLAIN_RE.match(text) or _GITHUB_ISSUE_URL_RE.match(text)
        if match is not None:
            return int(match.group(match.lastindex or 1))
        raise ValueError("github_issue_number must be a positive integer, '#123', or a GitHub issue URL")
    raise ValueError("github_issue_number must be a positive integer or GitHub issue URL")


def _github_issue_repository(value: Any) -> str | None:
    """Lower-case owner/repo of an issue given by URL; None for a number, `#N`, blank or null."""
    if not isinstance(value, str):
        return None
    match = _GITHUB_ISSUE_URL_RE.match(value.strip())
    return match.group(1).lower() if match is not None else None


DECISION_KEY_MAX = 10
REQUIREMENT_REF_MAX = 200
CARD_REFS_MAX = 100


def _normalize_refs(values: list[str] | None, *, max_length: int, field: str) -> list[str] | None:
    """Trimmed, upper-cased and without repetition (first occurrence wins); a blank or long item is a 422."""
    if values is None:
        return None
    if len(values) > CARD_REFS_MAX:
        raise ValueError(f"{field} has at most {CARD_REFS_MAX} items")
    out: list[str] = []
    for value in values:
        item = value.strip().upper()
        if not item:
            raise ValueError(f"{field} must not have blank items")
        if len(item) > max_length:
            raise ValueError(f"{field} items have at most {max_length} characters")
        if item not in out:
            out.append(item)
    return out


class _CardRefs(BaseModel):
    """Manual links of a card to the epic's technical decisions and PRD requirements (AD-510, D10)."""

    @field_validator("decision_keys", check_fields=False)
    @classmethod
    def _decision_keys(cls, values: list[str] | None) -> list[str] | None:
        return _normalize_refs(values, max_length=DECISION_KEY_MAX, field="decision_keys")

    @field_validator("requirement_refs", check_fields=False)
    @classmethod
    def _requirement_refs(cls, values: list[str] | None) -> list[str] | None:
        return _normalize_refs(values, max_length=REQUIREMENT_REF_MAX, field="requirement_refs")


class _IssueRepository(BaseModel):
    """Keeps the repository of an issue given by URL, checked against the card's repository (D7)."""

    _github_issue_repository: str | None = PrivateAttr(default=None)

    @model_validator(mode="wrap")
    @classmethod
    def _issue_repository(cls, data: Any, handler: ModelWrapValidatorHandler[Any]) -> Any:
        model = handler(data)
        if isinstance(data, dict):
            model._github_issue_repository = _github_issue_repository(data.get("github_issue_number"))
        return model

    @property
    def github_issue_repository(self) -> str | None:
        return self._github_issue_repository


class TaskCardCreate(_CardRefs, _IssueRepository):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=300)
    # What the card is (D1): Tarefa unless the request says otherwise; an unknown key is a 422.
    type: CardType = CardType.TASK
    description: str = ""
    # None = standalone card (feature 014); otherwise an active epic of the same project.
    epic_id: uuid.UUID | None = None
    # None = the project's default board (feature 026). Epic cards may go to any board (feature 029).
    board_id: uuid.UUID | None = None
    # Automatic dispatches run agents unless the card opts out; retry and restart always run (D10).
    agentic_execution: bool = True
    # The repository link the card targets (D7); None = the board's default, else the project's only active
    # link, else 422 `repository_required`. Ignored for the epic's controller (`type = epic`), which has none.
    repository_id: uuid.UUID | None = None
    # Optional GitHub issue number (accepts positive int, '#N', or issue URL; blank/null -> None).
    github_issue_number: int | str | None = None
    # Optional links to the epic's active decisions and to requirements its PRD cites; they need `epic_id`.
    decision_keys: list[str] = Field(default_factory=list)
    requirement_refs: list[str] = Field(default_factory=list)

    @field_validator("title")
    @classmethod
    def _title(cls, title: str) -> str:
        return _clean_title(title)

    @field_validator("github_issue_number", mode="before")
    @classmethod
    def _github_issue_number(cls, value: Any) -> int | None:
        return _parse_github_issue_number(value)


class TaskCardUpdate(_CardRefs, _IssueRepository):
    """Partial edit: absent fields stay as they are; `epic_id: null` unlinks the card unless the
    resulting `type` is `epic` (which requires a linked epic), and `github_issue_number: null`
    clears the linked GitHub issue.

    `type` alone edits any card (D2); `null`, blank or unknown values are a 422. `decision_keys` and
    `requirement_refs` replace the card's links (an empty list clears them); alone, in either or both, they
    edit any card in any column (AD-510, D8).
    """

    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=1, max_length=300)
    description: str | None = None
    type: CardType | None = None
    epic_id: uuid.UUID | None = None
    # Another repository of the project, only while the card waits idle in the Backlog (D7). Changing it on a
    # card with an issue requires `github_issue_number` in the same request.
    repository_id: uuid.UUID | None = None
    github_issue_number: int | str | None = None
    decision_keys: list[str] | None = None
    requirement_refs: list[str] | None = None

    @field_validator("title")
    @classmethod
    def _title(cls, title: str | None) -> str | None:
        return None if title is None else _clean_title(title)

    @field_validator("github_issue_number", mode="before")
    @classmethod
    def _github_issue_number(cls, value: Any) -> int | None:
        return _parse_github_issue_number(value)

    @model_validator(mode="after")
    def _not_empty(self) -> "TaskCardUpdate":
        if not self.model_fields_set:
            raise ValueError("at least one field is required")
        for field in ("title", "description", "type", "repository_id", "decision_keys", "requirement_refs"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null")
        return self


class AgenticExecutionUpdate(BaseModel):
    """Toggles the card's automatic agent dispatch from any non-archived column (D5)."""

    model_config = ConfigDict(extra="forbid")

    agentic_execution: bool


class RequestedByRead(BaseModel):
    """Who asked for a card's work (D13): just enough for "Aguardando runner de <nome>"."""

    id: uuid.UUID
    # The user's name, else the GitHub login; None when neither is known yet (never the email).
    name: str | None

    @model_validator(mode="before")
    @classmethod
    def _from_user(cls, value: Any) -> Any:
        if isinstance(value, dict):
            return value
        return {"id": value.id, "name": value.name or value.github_login}


class CardRepositoryRead(BaseModel):
    """The repository a card targets, as the board and the detail show it (D20)."""

    id: uuid.UUID
    # Alias of the link, else owner/repo.
    label: str
    # Lower-case owner/repo.
    slug: str
    # The link was unlinked from the project after the card was archived: shown, never dispatched.
    unlinked: bool

    @model_validator(mode="before")
    @classmethod
    def _from_link(cls, value: Any) -> Any:
        if isinstance(value, dict):
            return value
        return {"id": value.id, "label": value.label, "slug": value.repo_slug, "unlinked": value.unlinked_at is not None}


class CardIssueRef(BaseModel):
    """GitHub issue linked to a card, resolved in the card's repository (D7)."""

    number: int
    repository_id: uuid.UUID
    repository_slug: str
    url: str


class TaskCardRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    project_id: uuid.UUID
    epic_id: uuid.UUID | None
    # Title of `epic`; filled when the epic is loaded with the card (board and card reads).
    epic_title: str | None = None
    board_id: uuid.UUID
    number: int
    # Readable key, e.g. SPEC-7 (feature 026).
    key: str
    type: CardType
    title: str
    description: str
    column: str
    position: int
    status: CardStatus
    # Off blocks only the automatic dispatches (entry in a column, auto-advance, end of job); D2.
    agentic_execution: bool
    branch_name: str | None
    commit_hash: str | None
    last_summary: str | None
    last_error: str | None
    current_job_id: uuid.UUID | None
    resume_step_index: int | None
    # Who triggered the card's last dispatch (AD-137); null on cards never dispatched (D13).
    requested_by: RequestedByRead | None = None
    # The repository the card targets (D7); null only on the epic's controller card (D8).
    repository_id: uuid.UUID | None = None
    repository: CardRepositoryRead | None = None
    # Feature 029: traceability to the epic and the card's pull request.
    requirement_refs: list[str] = []
    decision_keys: list[str] = []
    github_issue_number: int | None = None
    issue: CardIssueRef | None = None
    pr_url: str | None = None
    pr_merged_at: datetime | None = None
    merge_conflict_at: datetime | None = None
    is_archived: bool
    archived_at: datetime | None
    created_at: datetime
    updated_at: datetime


class ArchivedEpicOption(BaseModel):
    """An epic that has finalized cards in the project (D4)."""

    id: uuid.UUID
    title: str
    archived: bool


class ArchivedCardFilters(BaseModel):
    """Options for the finalized-cards filters: epics and requesters with archived cards (D4)."""

    epics: list[ArchivedEpicOption]
    requesters: list[RequestedByRead]
    has_unrequested: bool


class ArchivedCardPage(BaseModel):
    """One page of the project's finalized cards (D2)."""

    items: list[TaskCardRead]
    total: int
    next_offset: int | None


class CardMove(BaseModel):
    model_config = ConfigDict(extra="forbid")

    column: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=COLUMN_KEY_MAX)]
    position: int | None = None
    # Required to interrupt a running agent job (the UI asks the user to confirm first).
    force: bool = False
    # Another board of the same project moves the card there (new number and key); omitted or the
    # card's current board keeps the column move of the board it is on (D7).
    board_id: uuid.UUID | None = None


class StepActionRequest(BaseModel):
    """Restart / stop of one chain step: the agent expected at that position (feature 016, R6)."""

    model_config = ConfigDict(extra="forbid")

    agent_id: uuid.UUID


class AgentRunLogRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    job_id: uuid.UUID
    column: str
    seq: int
    stream: LogStream
    chunk: str
    created_at: datetime
