from fastapi import APIRouter

from app.core.agent_actions import get_catalog
from app.schemas.agent_actions import ActionGroupRead, ActionReasonRead, AgentActionsRead, BlockedActionRead

router = APIRouter(prefix="/agent-actions", tags=["agent-actions"])


@router.get("", response_model=AgentActionsRead)
async def get_agent_actions() -> AgentActionsRead:
    """Catalog of the MCP operations: selectable ones by group and the always-blocked ones with their reason."""
    catalog = get_catalog()
    return AgentActionsRead(
        groups=[ActionGroupRead(id=g.id, label=g.label, actions=list(g.actions)) for g in catalog.groups],
        blocked=[BlockedActionRead(name=b.name, reason=b.reason) for b in catalog.blocked],
        reasons=[ActionReasonRead(id=r.id, label=r.label) for r in catalog.reasons],
        reads={name: list(sections) for name, sections in catalog.reads.items()},
    )
