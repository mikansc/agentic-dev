"""Delivery phase configuration of a project (contracts/rest-api.md, "Fases do projeto")."""

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from app.models.enums import MAX_PHASES, PHASE_DESCRIPTION_MAX, PHASE_KEY_MAX, PHASE_NAME_MAX


class PhaseRead(BaseModel):
    key: str
    name: str
    description: str | None
    position: int
    # Task Breakdown and Execution: renamable, never removed or moved.
    fixed: bool
    # Steps in the phase's pipeline (always 0 for Execution, whose agents live in the columns).
    agent_count: int


class PhaseConfigRead(BaseModel):
    version: int
    # Informative only: PUT /phases decides (research R4).
    editable: bool
    active_deliveries: int
    phases: list[PhaseRead]


class PhaseWrite(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Existing phase (possibly renamed); omitted for a new phase, whose key the server generates.
    key: Annotated[str, Field(min_length=1, max_length=PHASE_KEY_MAX)] | None = None
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=PHASE_NAME_MAX)]
    # Omitted on an existing phase keeps the current text; null clears it (research R3).
    description: Annotated[str, StringConstraints(strip_whitespace=True, max_length=PHASE_DESCRIPTION_MAX)] | None = None

    @field_validator("description")
    @classmethod
    def _blank_is_none(cls, value: str | None) -> str | None:
        return value or None


class PhaseConfigUpdate(BaseModel):
    """The whole ordered list; existing keys missing from it are removed (research R3)."""

    model_config = ConfigDict(extra="forbid")

    version: int
    phases: list[PhaseWrite] = Field(min_length=2, max_length=MAX_PHASES)
