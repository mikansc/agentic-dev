import uuid
from typing import Annotated

from fastapi import APIRouter, Query

from app.api.deps import SessionDep
from app.schemas.operations import OperationsSummaryRead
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
