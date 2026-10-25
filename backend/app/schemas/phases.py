"""Delivery phase configuration of a project (contracts/rest-api.md, "Fases do projeto")."""

from pydantic import BaseModel


class PhaseRead(BaseModel):
    key: str
    name: str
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
