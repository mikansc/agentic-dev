"""GET /projects/{id}/agent-call-groups (registro de chamadas, D8)."""

import uuid
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Query

from app.api.deps import SessionDep
from app.schemas.usage import AgentCallGroupList
from app.services import candidates as service
from app.services import projects as projects_service

router = APIRouter(prefix="/projects/{project_id}/agent-call-groups", tags=["usage"])


@router.get("", response_model=AgentCallGroupList)
async def list_agent_call_groups(
    project_id: uuid.UUID,
    session: SessionDep,
    date_from: Annotated[date | None, Query(alias="from")] = None,
    to: date | None = None,
    tz: str = "UTC",
) -> AgentCallGroupList:
    """Calls grouped by stage + agent, with metrics and savings signals; any signed-in user."""
    await projects_service.get_project(session, project_id)
    return await service.list_groups(session, project_id, date_from=date_from, date_to=to, tz_name=tz)
