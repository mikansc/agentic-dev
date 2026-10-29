from typing import Any

from pydantic import BaseModel, ConfigDict, field_validator

from app.models.enums import KanbanColumn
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


class PhasePipelineRead(BaseModel):
    """Pipeline of one refinement phase, in the project's phase order."""

    key: str
    name: str
    steps: list[StepRead]


class PipelineRead(BaseModel):
    phases: list[PhasePipelineRead]
    columns: dict[KanbanColumn, ColumnPipelineRead]
    # The discover agent (feature 019): at most one step, empty when none is linked.
    discover: list[StepRead] = []


class PipelineUpdate(BaseModel):
    """Partial update: only the phases / columns present are replaced."""

    model_config = ConfigDict(extra="forbid")

    # Keyed by phase key; keys are checked against the project's phases by the service.
    phases: dict[str, list[StepWrite]] = {}
    columns: dict[KanbanColumn, ColumnPipelineWrite] = {}
    # Omitted: unchanged; []: unlinks the discover agent. At most one step (checked by the service).
    discover: list[StepWrite] | None = None

    @field_validator("phases")
    @classmethod
    def _phases_chain(cls, phases: dict[str, list[StepWrite]]) -> dict[str, Any]:
        for steps in phases.values():
            _first_step_unchained(steps)
        return phases


class AutoAdvanceUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    auto_advance: bool
