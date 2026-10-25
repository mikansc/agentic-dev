import uuid

from fastapi import APIRouter

from app.api.deps import SessionDep
from app.schemas.phases import PhaseConfigRead, PhaseConfigUpdate
from app.services import delivery_phases as service

router = APIRouter(tags=["phases"])


@router.get("/projects/{project_id}/phases", response_model=PhaseConfigRead)
async def get_phases(project_id: uuid.UUID, session: SessionDep) -> PhaseConfigRead:
    """The project's delivery phases in order, and whether they can be edited right now."""
    return await service.get_config(session, project_id)


@router.put("/projects/{project_id}/phases", response_model=PhaseConfigRead)
async def replace_phases(project_id: uuid.UUID, data: PhaseConfigUpdate, session: SessionDep) -> PhaseConfigRead:
    """Replaces the ordered list of phases (adds, renames and removes) in one save."""
    return await service.replace_phases(session, project_id, data)
