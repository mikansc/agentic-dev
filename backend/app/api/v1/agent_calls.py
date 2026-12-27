import uuid
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Query

from app.api.deps import SessionDep
from app.models.enums import UsageState
from app.schemas.usage import AgentCallDetail, AgentCallPage, CallSort, SortOrder
from app.services import projects as projects_service
from app.services import usage as service

router = APIRouter(prefix="/projects/{project_id}/agent-calls", tags=["usage"])

RunStatus = Annotated[list[Literal["success", "failed", "cancelled"]] | None, Query()]
States = Annotated[list[UsageState] | None, Query()]


@router.get("", response_model=AgentCallPage)
async def list_agent_calls(
    project_id: uuid.UUID,
    session: SessionDep,
    date_from: Annotated[date, Query(alias="from")],
    to: date,
    tz: str,
    agent: str | None = None,
    stage_kind: str | None = None,
    stage_key: str | None = None,
    status: RunStatus = None,
    state: States = None,
    repository_id: str | None = None,
    sort: CallSort = "cost",
    order: SortOrder = "desc",
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> AgentCallPage:
    """Agent calls of a project (registro de chamadas, D7); any signed-in user."""
    await projects_service.get_project(session, project_id)
    return await service.list_calls(
        session, project_id, date_from=date_from, date_to=to, tz_name=tz, agent=agent, stage_kind=stage_kind,
        stage_key=stage_key, statuses=status, states=state, repository_id=repository_id, sort=sort, order=order, limit=limit, offset=offset,
    )


@router.get("/{call_id}", response_model=AgentCallDetail)
async def read_agent_call(project_id: uuid.UUID, call_id: uuid.UUID, session: SessionDep) -> AgentCallDetail:
    await projects_service.get_project(session, project_id)
    return await service.get_call(session, project_id, call_id)
