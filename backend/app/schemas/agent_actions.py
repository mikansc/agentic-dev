from pydantic import BaseModel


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
