from typing import Literal

from pydantic import BaseModel

ReadSection = Literal["card", "epic", "scope", "handoff"]


class ActionGroupRead(BaseModel):
    id: str
    label: str
    actions: list[str]


class BlockedActionRead(BaseModel):
    name: str
    reason: str


class ActionReasonRead(BaseModel):
    id: str
    label: str


class AgentActionsRead(BaseModel):
    """Operations of the MCP server: selectable ones by group and the always-blocked ones with their reason."""

    groups: list[ActionGroupRead]
    blocked: list[BlockedActionRead]
    reasons: list[ActionReasonRead]
    # Context sections each selectable action reads; actions that read none are absent.
    reads: dict[str, list[ReadSection]]
