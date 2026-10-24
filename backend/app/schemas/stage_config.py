from typing import Any

from pydantic import BaseModel, ConfigDict, field_validator

from app.models.enums import DeliveryPhase, KanbanColumn
from app.schemas.agents import StepRead, StepWrite


def _first_step_unchained(steps: list[StepWrite]) -> list[StepWrite]:
    if steps and steps[0].chain_previous:
        raise ValueError("the first step has no previous agent to chain from")
    return steps


class ColumnPipelineRead(BaseModel):
    steps: list[StepRead]
    auto_advance: bool = False


class ColumnPipelineWrite(BaseModel):
    model_config = ConfigDict(extra="forbid")

    steps: list[StepWrite]
    auto_advance: bool = False

    first_unchained = field_validator("steps")(_first_step_unchained)


class PipelineRead(BaseModel):
    phases: dict[DeliveryPhase, list[StepRead]]
    columns: dict[KanbanColumn, ColumnPipelineRead]


class PipelineUpdate(BaseModel):
    """Partial update: only the phases / columns present are replaced."""

    model_config = ConfigDict(extra="forbid")

    phases: dict[DeliveryPhase, list[StepWrite]] = {}
    columns: dict[KanbanColumn, ColumnPipelineWrite] = {}

    @field_validator("phases")
    @classmethod
    def _phases_chain(cls, phases: dict[DeliveryPhase, list[StepWrite]]) -> dict[DeliveryPhase, Any]:
        for steps in phases.values():
            _first_step_unchained(steps)
        return phases


class AutoAdvanceUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    auto_advance: bool
