"""Clone of a project on the current user's machines, from the project settings and from the confirmation a dispatch
asks for (epic 3a00a718, D9, D11, D12)."""

import uuid

from fastapi import APIRouter, status

from app.api.deps import SessionDep
from app.core.current_user import CurrentUserDep
from app.models import CloneRequest, CloneStatus
from app.schemas.clone import (
    CloneConfirmBody,
    CloneDeleteBody,
    CloneRequestRead,
    MachineCloneRead,
    PendingCloneRead,
    ProjectClonesRead,
)
from app.services import clones as clone_service
from app.services import projects as project_service
from app.services.orchestrator import orchestrator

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
    while it runs returns the same request (RF-21). Another user's machine is refused with 403 (RNF-02). A
    request a dispatch opened is confirmed on this machine, which closes the modal in every tab (RF-09)."""
    project = await project_service.get_project(session, project_id)
    previous = await clone_service.owner_request(session, user.id, project.id)
    request = await clone_service.request_clone(session, user.id, project, runner_id)
    await _notify(user.id, project.id, request, previous.runner_id if previous is not None else None)
    runner = await clone_service.owned_runner(session, user.id, runner_id)
    return await clone_service.machine_state(session, project, runner)


@router.post(
    "/{project_id}/clones/{runner_id}/rescan", response_model=MachineCloneRead, status_code=status.HTTP_202_ACCEPTED
)
async def rescan_machine(
    project_id: uuid.UUID, runner_id: uuid.UUID, user: CurrentUserDep, session: SessionDep
) -> MachineCloneRead:
    """"Verificar agora" (RF-26, D11): the machine scans its root now and answers with RUNNER_REPOS, which
    resumes the items waiting for a clone made by hand (RF-27). The project goes with the request, so v11
    runners also verify and measure its clone (epic 2866c246, D1/D5). Returns the row as it is: the change
    arrives as CLONE_STATE. Another user's machine is refused with 403 (RNF-02), an offline one with 409."""
    project = await project_service.get_project(session, project_id)
    runner = await clone_service.rescan(session, user.id, runner_id, project)
    return await clone_service.machine_state(session, project, runner)


@router.delete("/{project_id}/clones/{runner_id}", response_model=MachineCloneRead)
async def delete_clone(
    project_id: uuid.UUID,
    runner_id: uuid.UUID,
    user: CurrentUserDep,
    session: SessionDep,
    body: CloneDeleteBody | None = None,
) -> MachineCloneRead:
    """Deletes the project's clone on the user's machine (epic 2866c246, D2, D3, D4). The machine must be
    online, speak protocol v11+, have the clone, no clone in flight and no job of this project running;
    active jobs block even `force`, while git pendings need `force` plus `confirm_name` equal to the
    repository name. Another user's machine is refused with 403 (RNF-02)."""
    project = await project_service.get_project(session, project_id)
    return await clone_service.delete_clone(
        session,
        user.id,
        project,
        runner_id,
        force=body.force if body is not None else False,
        confirm_name=body.confirm_name if body is not None else None,
    )


@router.get("/{project_id}/clone-requests/pending", response_model=PendingCloneRead)
async def pending_clone(project_id: uuid.UUID, user: CurrentUserDep, session: SessionDep) -> PendingCloneRead:
    """The project's clone request waiting for the user's confirmation, so a reload shows the modal again (D9)."""
    project = await project_service.get_project(session, project_id)
    return PendingCloneRead(request=await clone_service.pending_confirmation(session, user.id, project))


@router.post("/{project_id}/clone-requests/{request_id}/confirm", response_model=CloneRequestRead)
async def confirm_clone(
    project_id: uuid.UUID,
    request_id: uuid.UUID,
    user: CurrentUserDep,
    session: SessionDep,
    body: CloneConfirmBody | None = None,
) -> CloneRequest:
    """Confirms the clone on the chosen machine (the pre-selected one without `runner_id`): CLONE_REQUEST goes
    there only (RF-06, RF-09). The first confirmation wins; another tab gets the request as it is (D9)."""
    project = await project_service.get_project(session, project_id)
    previous = await session.get(CloneRequest, request_id)
    previous_runner = previous.runner_id if previous is not None else None
    request = await clone_service.confirm(session, user.id, project, request_id, body.runner_id if body else None)
    await _notify(user.id, project.id, request, previous_runner)
    if request.status == CloneStatus.SUCCEEDED:
        # The machine already had the clone: the items go on right away (RF-16).
        await orchestrator.resume_waiting_clone(user.id, project.id)
    elif request.status == CloneStatus.FAILED:
        # The machine disconnected on the send: nothing will report on this request (RF-20).
        await orchestrator.fail_waiting_clone(user.id, project.id, clone_service.failure_error(request))
    return request


@router.post("/{project_id}/clone-requests/{request_id}/refuse", response_model=CloneRequestRead)
async def refuse_clone(
    project_id: uuid.UUID, request_id: uuid.UUID, user: CurrentUserDep, session: SessionDep
) -> CloneRequest:
    """Refuses the clone (RF-08): the items waiting on it fail with "Clone recusado pelo usuário", and their
    normal retry opens a new request."""
    project = await project_service.get_project(session, project_id)
    request = await clone_service.refuse(session, user.id, project, request_id)
    await _notify(user.id, project.id, request)
    await orchestrator.fail_waiting_clone(user.id, project.id, clone_service.REFUSED_MESSAGE)
    return request


async def _notify(
    user_id: uuid.UUID, project_id: uuid.UUID, request: CloneRequest, previous_runner: uuid.UUID | None = None
) -> None:
    """CLONE_REQUEST_STATE to the user's tabs, and CLONE_STATE for the machine's row (and the one the request was
    pre-selected on, when the confirmation picked another)."""
    await clone_service.notify_request(user_id, request.id)
    await clone_service.notify_state(user_id, project_id, request.runner_id)
    if previous_runner is not None and previous_runner != request.runner_id:
        await clone_service.notify_state(user_id, project_id, previous_runner)
