import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models.enums import COLUMN_KEY_MAX, CardStatus, CardType, LogStream


def _clean_title(title: str) -> str:
    title = title.strip()
    if not title:
        raise ValueError("must not be blank")
    return title


class TaskCardCreate(BaseModel):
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

    @field_validator("title")
    @classmethod
    def _title(cls, title: str) -> str:
        return _clean_title(title)


class TaskCardUpdate(BaseModel):
    """Partial edit: absent fields stay as they are; `epic_id: null` unlinks the card unless the
    resulting `type` is `epic` (which requires a linked epic).

    `type` alone edits any card (D2); `null`, blank or unknown values are a 422.
    """

    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=1, max_length=300)
    description: str | None = None
    type: CardType | None = None
    epic_id: uuid.UUID | None = None

    @field_validator("title")
    @classmethod
    def _title(cls, title: str | None) -> str | None:
        return None if title is None else _clean_title(title)

    @model_validator(mode="after")
    def _not_empty(self) -> "TaskCardUpdate":
        if not self.model_fields_set:
            raise ValueError("at least one field is required")
        for field in ("title", "description", "type"):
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
    # Feature 029: traceability to the epic and the card's pull request.
    requirement_refs: list[str] = []
    decision_keys: list[str] = []
    pr_url: str | None = None
    pr_merged_at: datetime | None = None
    merge_conflict_at: datetime | None = None
    is_archived: bool
    archived_at: datetime | None
    created_at: datetime
    updated_at: datetime


class CardMove(BaseModel):
    model_config = ConfigDict(extra="forbid")

    column: str = Field(min_length=1, max_length=COLUMN_KEY_MAX)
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
