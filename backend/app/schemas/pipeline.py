from pydantic import BaseModel, ConfigDict

from app.schemas.agents import StepRead, StepWrite


def first_step_unchained(steps: list[StepWrite]) -> list[StepWrite]:
    if steps and steps[0].chain_previous:
        raise ValueError("the first step has no previous agent to chain from")
    return steps


class PipelineRead(BaseModel):
    """The project-level pipelines; column pipelines live on each board (feature 026).

    Each has at most one step, empty when no agent is linked (features 019 and 029).
    """

    discover: list[StepRead] = []
    technical: list[StepRead] = []
    card_generation: list[StepRead] = []


class PipelineUpdate(BaseModel):
    """Partial update: an omitted pipeline is unchanged; [] unlinks its agent. At most one step each
    (checked by the service)."""

    model_config = ConfigDict(extra="forbid")

    discover: list[StepWrite] | None = None
    technical: list[StepWrite] | None = None
    card_generation: list[StepWrite] | None = None
