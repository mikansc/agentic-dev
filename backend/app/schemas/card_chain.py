import uuid
from typing import Literal

from pydantic import BaseModel, Field

from app.models.enums import AgentRunStatus, CardStatus
from app.schemas.agents import AgentRunRead, AgentSummary
from app.schemas.context_validation import ManifestWarning


class ChainStepRead(BaseModel):
    """One step of the card's column chain with its latest run and the actions allowed on it."""

    step_index: int
    agent_id: uuid.UUID
    # Current configuration of the agent: what a restart would dispatch.
    agent: AgentSummary
    agent_version: int
    chain_previous: bool
    # Non-blocking manifest alerts of this step (epic 04edd5a0, D20).
    warnings: list[ManifestWarning] = Field(default_factory=list)
    # Latest run of this step for this agent in this column; None when the step holds another agent now.
    latest_run: AgentRunRead | None
    status: AgentRunStatus | Literal["not_run"]
    can_restart: bool
    can_stop: bool
    can_run: bool
    # Error code a restart would get (card_not_restartable, card_busy, previous_step_not_done).
    restart_blocked_reason: str | None
    # Error code running this step alone would get (card_not_restartable, card_busy, epic_card_agent_forbidden,
    # step_not_runnable).
    run_blocked_reason: str | None


class CardChainRead(BaseModel):
    card_id: uuid.UUID
    column: str
    # Display name of `column` on the card's board.
    column_name: str
    card_status: CardStatus
    current_job_id: uuid.UUID | None
    resume_step_index: int | None
    isolated_step_index: int | None = None
    steps: list[ChainStepRead]
