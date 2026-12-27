import uuid
from typing import Annotated

from fastapi import APIRouter, Query

from app.api.deps import SessionDep
from app.schemas.operations import MultiRepoOperationsRead, OperationsSummaryRead
from app.services import operations as service

router = APIRouter(prefix="/operations", tags=["operations"])


@router.get("/summary", response_model=OperationsSummaryRead)
async def read_summary(
    session: SessionDep,
    project_id: uuid.UUID | None = None,
    tz: Annotated[str, Query()] = "UTC",
) -> OperationsSummaryRead:
    """The shell's operating picture for any signed-in user (feature 037): job counts, tokens today, recent activity."""
    return await service.summarize(session, project_id=project_id, tz_name=tz)


@router.get("/multi-repo", response_model=MultiRepoOperationsRead)
async def read_multi_repo(
    session: SessionDep,
    days: Annotated[int, Query(ge=1, le=365)] = 30,
) -> MultiRepoOperationsRead:
    """Multi-repository operational indicators over the last `days` days, open to any signed-in user (D19)."""
    return await service.multi_repo_metrics(session, days=days)
