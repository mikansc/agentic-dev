from pydantic import BaseModel, ConfigDict

from app.models.enums import DeliveryPhase, KanbanColumn
from app.schemas.agents import AgentSpec


class ColumnPipeline(BaseModel):
    model_config = ConfigDict(extra="forbid")

    agents: list[AgentSpec]
    auto_advance: bool = False


class PipelineRead(BaseModel):
    phases: dict[DeliveryPhase, list[AgentSpec]]
    columns: dict[KanbanColumn, ColumnPipeline]


class PipelineUpdate(BaseModel):
    """Partial update: only the phases / columns present are replaced."""

    model_config = ConfigDict(extra="forbid")

    phases: dict[DeliveryPhase, list[AgentSpec]] = {}
    columns: dict[KanbanColumn, ColumnPipeline] = {}


class AutoAdvanceUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    auto_advance: bool
