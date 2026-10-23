import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import CardStatus, KanbanColumn, LogStream


class TaskCardCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=300)
    description: str = ""


class TaskCardRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    project_id: uuid.UUID
    delivery_id: uuid.UUID
    title: str
    description: str
    column: KanbanColumn
    position: int
    status: CardStatus
    branch_name: str | None
    commit_hash: str | None
    last_summary: str | None
    last_error: str | None
    current_job_id: uuid.UUID | None
    is_archived: bool
    archived_at: datetime | None
    created_at: datetime
    updated_at: datetime


class CardMove(BaseModel):
    model_config = ConfigDict(extra="forbid")

    column: KanbanColumn
    position: int | None = None
    # Required to interrupt a running agent job (the UI asks the user to confirm first).
    force: bool = False


class AgentRunLogRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    job_id: uuid.UUID
    column: KanbanColumn
    seq: int
    stream: LogStream
    chunk: str
    created_at: datetime
