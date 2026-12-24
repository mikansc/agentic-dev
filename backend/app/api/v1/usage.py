import uuid
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Query

from app.api.deps import SessionDep
from app.models.enums import UsageSource
from app.schemas.usage import HandoffMetricsRead, UsageAgentOption, UsageSummaryRead
from app.services import handoff_metrics as handoff_service
from app.services import usage as service

router = APIRouter(prefix="/usage", tags=["usage"])

RunStatus = Annotated[list[Literal["success", "failed", "cancelled"]] | None, Query()]


@router.get("/summary", response_model=UsageSummaryRead)
async def read_summary(
    session: SessionDep,
    date_from: Annotated[date, Query(alias="from")],
    to: date,
    tz: str,
    project_id: uuid.UUID | None = None,
    agent: str | None = None,
    source: UsageSource | None = None,
    status: RunStatus = None,
    epic_id: str | None = None,
    repository_id: str | None = None,
) -> UsageSummaryRead:
    """Claude usage of every project in a range of local days (feature 020); any signed-in user."""
    return await service.summarize(
        session, date_from=date_from, date_to=to, tz_name=tz, project_id=project_id, agent=agent, source=source,
        statuses=status, epic_id=epic_id, repository_id=repository_id,
    )


@router.get("/handoff-metrics", response_model=HandoffMetricsRead)
async def read_handoff_metrics(
    session: SessionDep,
    date_from: Annotated[date, Query(alias="from")],
    to: date,
    tz: str,
    project_id: uuid.UUID | None = None,
    board_id: uuid.UUID | None = None,
) -> HandoffMetricsRead:
    """Handoff metrics per column and period, the baseline and re-measurement of the handoff references; any signed-in user."""
    return await handoff_service.handoff_metrics(
        session, date_from=date_from, date_to=to, tz_name=tz, project_id=project_id, board_id=board_id
    )


@router.get("/agents", response_model=list[UsageAgentOption])
async def read_agent_options(session: SessionDep, project_id: uuid.UUID | None = None) -> list[UsageAgentOption]:
    return await service.list_agent_options(session, project_id)
