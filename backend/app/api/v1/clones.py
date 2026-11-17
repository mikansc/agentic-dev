"""Clone of a project on the current user's machines, from the project settings (epic 3a00a718, D11, D12)."""

import uuid

from fastapi import APIRouter, status

from app.api.deps import SessionDep
from app.core.current_user import CurrentUserDep
from app.schemas.clone import MachineCloneRead, ProjectClonesRead
from app.services import clones as clone_service
from app.services import projects as project_service

router = APIRouter(prefix="/projects", tags=["clones"])


@router.get("/{project_id}/clones", response_model=ProjectClonesRead)
async def project_clones(project_id: uuid.UUID, user: CurrentUserDep, session: SessionDep) -> ProjectClonesRead:
    """The project's clone on each of the user's machines: path, status, progress and size (RF-30)."""
    project = await project_service.get_project(session, project_id)
    return ProjectClonesRead(machines=await clone_service.project_clones(session, user.id, project))


@router.post("/{project_id}/clones/{runner_id}", response_model=MachineCloneRead, status_code=status.HTTP_202_ACCEPTED)
async def clone_project(
    project_id: uuid.UUID, runner_id: uuid.UUID, user: CurrentUserDep, session: SessionDep
) -> MachineCloneRead:
    """"Clonar": the clone starts on the machine right away, with no confirmation step (D9). A second click
    while it runs returns the same request (RF-21). Another user's machine is refused with 403 (RNF-02)."""
    project = await project_service.get_project(session, project_id)
    request = await clone_service.request_clone(session, user.id, project, runner_id)
    await clone_service.notify_state(user.id, project.id, request.runner_id)
    runner = await clone_service.owned_runner(session, user.id, runner_id)
    return await clone_service.machine_state(session, project, runner)
