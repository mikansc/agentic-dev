import uuid

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy import select

from app.api.deps import SessionDep
from app.core.current_user import CurrentUserDep
from app.core.permissions import Permission, require
from app.models import AgentRun, Epic
from app.schemas.agents import AgentRunRead, FallbackLogsRead
from app.schemas.epic import (
    ArchiveRequest,
    DeleteRequest,
    EpicCreate,
    EpicProgress,
    EpicRead,
    EpicSummary,
    EpicUpdate,
)
from app.schemas.epic_report import SNAPSHOT_SCHEMAS, EpicReport
from app.schemas.tech_decision import ApproveRequest, ComplementRequest, ConfirmChangesRequest, ReviewRequest, TechDecisionVersionRead
from app.schemas.usage import EpicUsageRead
from app.services import epic_archive as archive_service
from app.services import epic_execution as execution_service
from app.services import epic_report as report_service
from app.services import epic_technical as technical_service
from app.services import epics as service
from app.services import projects as project_service
from app.services import repo_access
from app.services import usage as usage_service
from app.services.errors import ArchivePermanentError, NotFoundError

router = APIRouter(tags=["epics"])


async def _get(session: SessionDep, project_id: uuid.UUID, epic_id: uuid.UUID) -> Epic:
    epic = await service.get_epic(session, epic_id, with_cards=True)
    if epic.project_id != project_id:
        raise NotFoundError("Epic not found")
    return epic


async def _get_light(session: SessionDep, project_id: uuid.UUID, epic_id: uuid.UUID) -> Epic:
    """The epic of the project without loading its cards."""
    epic = await service.get_epic(session, epic_id)
    if epic.project_id != project_id:
        raise NotFoundError("Epic not found")
    return epic


@router.post("/projects/{project_id}/epics", response_model=EpicRead, status_code=status.HTTP_201_CREATED)
async def create_epic(project_id: uuid.UUID, data: EpicCreate, session: SessionDep, user: CurrentUserDep) -> EpicRead:
    """A new epic whose PRD is approved by its creator (the first gate, feature 029)."""
    await project_service.get_project(session, project_id)
    return await service.to_read(session, await service.create_epic(session, project_id, data, user))


@router.get("/projects/{project_id}/epics", response_model=list[EpicSummary])
async def list_epics(project_id: uuid.UUID, session: SessionDep) -> list[EpicSummary]:
    """Active epics only; archived ones are listed by /epics/archived."""
    await project_service.get_project(session, project_id)
    rows = await session.scalars(
        select(Epic).where(Epic.project_id == project_id, Epic.archived_at.is_(None)).order_by(Epic.created_at.desc())
    )
    return await service.summaries(session, list(rows.all()))


@router.get("/projects/{project_id}/epics/archived", response_model=list[EpicSummary])
async def list_archived_epics(project_id: uuid.UUID, session: SessionDep) -> list[EpicSummary]:
    """Most recently archived first."""
    await project_service.get_project(session, project_id)
    rows = await session.scalars(
        select(Epic)
        .where(Epic.project_id == project_id, Epic.archived_at.is_not(None))
        .order_by(Epic.archived_at.desc())
    )
    return await service.summaries(session, list(rows.all()))


@router.get("/projects/{project_id}/epics/{epic_id}", response_model=EpicRead)
async def get_epic(project_id: uuid.UUID, epic_id: uuid.UUID, session: SessionDep) -> EpicRead:
    """The epic with its PRD, technical epic and all cards, active and archived."""
    return await service.to_read(session, await _get(session, project_id, epic_id))


@router.patch("/projects/{project_id}/epics/{epic_id}", response_model=EpicRead)
async def update_epic(project_id: uuid.UUID, epic_id: uuid.UUID, data: EpicUpdate, session: SessionDep) -> EpicRead:
    epic = await service.update_epic(session, await _get(session, project_id, epic_id), data)
    return await service.to_read(session, epic)


@router.get("/projects/{project_id}/epics/{epic_id}/progress", response_model=EpicProgress)
async def epic_progress(project_id: uuid.UUID, epic_id: uuid.UUID, session: SessionDep) -> EpicProgress:
    """Total and done cards, and the active ones per column of each board they are on."""
    return await service.progress(session, await _get(session, project_id, epic_id))


@router.get("/projects/{project_id}/epics/{epic_id}/usage", response_model=EpicUsageRead)
async def epic_usage(
    project_id: uuid.UUID, epic_id: uuid.UUID, session: SessionDep, repository_id: str | None = None
) -> EpicUsageRead:
    """Tokens and US$ spent on the epic, over its whole history (Discover, card generation and cards), with its
    share per repository; `repository_id` (an id or `none`) narrows it (D18)."""
    return await usage_service.epic_usage(session, (await _get(session, project_id, epic_id)).id, repository_id)


@router.get("/projects/{project_id}/epics/{epic_id}/card-generation-run", response_model=AgentRunRead | None)
async def card_generation_run(project_id: uuid.UUID, epic_id: uuid.UUID, session: SessionDep) -> AgentRun | None:
    """The most recent card generation run of the epic (null before the first), with its fallback metadata and
    usages but never the primary attempt's logs (epic 3d2a411e, D6)."""
    return await service.latest_card_generation_run(session, await _get_light(session, project_id, epic_id))


@router.get("/projects/{project_id}/epics/{epic_id}/runs/{run_id}/fallback-logs", response_model=FallbackLogsRead)
async def card_generation_fallback_logs(
    project_id: uuid.UUID, epic_id: uuid.UUID, run_id: uuid.UUID, session: SessionDep
) -> FallbackLogsRead:
    """Redacted tail logs (up to 256 KB) of the failed primary attempt of a card generation run, on demand."""
    return await service.card_generation_fallback_logs(session, await _get_light(session, project_id, epic_id), run_id)


@router.post(
    "/projects/{project_id}/epics/{epic_id}/technical/start", response_model=EpicRead, status_code=status.HTTP_202_ACCEPTED
)
async def start_technical(
    project_id: uuid.UUID, epic_id: uuid.UUID, session: SessionDep, user: CurrentUserDep
) -> EpicRead:
    """Creates the technical conversation with its initial round; its first turn is already running.
    The conversation is then driven through the Discover routes (/ideas/{technical_conversation_id}/…)."""
    epic = await _get(session, project_id, epic_id)
    await repo_access.require_dispatch_access(session, user, project_id, action="epics.start_technical")
    await technical_service.start_technical(session, epic, user.id)
    return await service.to_read(session, await _get(session, project_id, epic_id))


@router.post(
    "/projects/{project_id}/epics/{epic_id}/technical/close", response_model=EpicRead, status_code=status.HTTP_202_ACCEPTED
)
async def close_technical(
    project_id: uuid.UUID, epic_id: uuid.UUID, session: SessionDep, user: CurrentUserDep
) -> EpicRead:
    """Asks the technical agent for the summary and decisions; the round closes when they arrive."""
    epic = await _get(session, project_id, epic_id)
    await repo_access.require_dispatch_access(session, user, project_id, action="epics.close_technical")
    await technical_service.close_round(session, epic, user.id)
    return await service.to_read(session, await _get(session, project_id, epic_id))


@router.post(
    "/projects/{project_id}/epics/{epic_id}/technical/review", response_model=EpicRead, status_code=status.HTTP_202_ACCEPTED
)
async def review_technical(
    project_id: uuid.UUID, epic_id: uuid.UUID, data: ReviewRequest, session: SessionDep, user: CurrentUserDep
) -> EpicRead:
    """Opens a review round on the given decisions; an approved epic loses its approval (cards untouched)."""
    epic = await _get(session, project_id, epic_id)
    await repo_access.require_dispatch_access(session, user, project_id, action="epics.review_technical")
    await technical_service.submit_review(session, epic, data.revision, data.items, user.id)
    return await service.to_read(session, await _get(session, project_id, epic_id))


@router.post("/projects/{project_id}/epics/{epic_id}/technical/confirm", response_model=EpicRead)
async def confirm_technical_changes(
    project_id: uuid.UUID, epic_id: uuid.UUID, data: ConfirmChangesRequest, session: SessionDep, user: CurrentUserDep
) -> EpicRead:
    """Confirms the additive novelties as a re-approval at `revision`; the epic prepares again (AD-509)."""
    epic = await _get(session, project_id, epic_id)
    await repo_access.require_dispatch_access(session, user, project_id, action="epics.confirm_technical_changes")
    await service.confirm_changes(session, epic, data.revision, user)
    return await service.to_read(session, await _get(session, project_id, epic_id))


@router.post(
    "/projects/{project_id}/epics/{epic_id}/technical/complement",
    response_model=EpicRead,
    status_code=status.HTTP_202_ACCEPTED,
)
async def complement_technical(
    project_id: uuid.UUID, epic_id: uuid.UUID, data: ComplementRequest, session: SessionDep, user: CurrentUserDep
) -> EpicRead:
    """Opens a complement round with a mandatory objective; existing decisions are not marked for review."""
    epic = await _get(session, project_id, epic_id)
    await repo_access.require_dispatch_access(session, user, project_id, action="epics.complement_technical")
    await technical_service.start_complement(session, epic, data.objective, user.id)
    return await service.to_read(session, await _get(session, project_id, epic_id))


@router.post("/projects/{project_id}/epics/{epic_id}/technical/complement/cancel", response_model=EpicRead)
async def cancel_complement_technical(
    project_id: uuid.UUID, epic_id: uuid.UUID, session: SessionDep, user: CurrentUserDep
) -> EpicRead:
    """Cancels the open complement round (and its active turn); the round is archived without versions."""
    epic = await _get(session, project_id, epic_id)
    await repo_access.require_dispatch_access(session, user, project_id, action="epics.cancel_complement")
    await technical_service.cancel_complement(session, epic)
    epic = await _get(session, project_id, epic_id)
    await archive_service.broadcast_epic(epic)
    return await service.to_read(session, epic)


@router.post("/projects/{project_id}/epics/{epic_id}/approve", response_model=EpicRead)
async def approve_epic(
    project_id: uuid.UUID, epic_id: uuid.UUID, data: ApproveRequest, session: SessionDep, user: CurrentUserDep
) -> EpicRead:
    """Approves the technical epic at `revision`; its cards will go to `board_id`. The epic starts preparing."""
    epic = await _get(session, project_id, epic_id)
    await repo_access.require_dispatch_access(session, user, project_id, action="epics.approve_epic")
    await service.approve_epic(session, epic, data.revision, data.board_id, user)
    return await service.to_read(session, await _get(session, project_id, epic_id))


@router.post("/projects/{project_id}/epics/{epic_id}/prepare/retry", response_model=EpicRead)
async def retry_preparation(
    project_id: uuid.UUID, epic_id: uuid.UUID, session: SessionDep, user: CurrentUserDep
) -> EpicRead:
    """Repeats the preparation step that failed (only in prepare_failed)."""
    epic = await _get(session, project_id, epic_id)
    await repo_access.require_dispatch_access(session, user, project_id, action="epics.retry_preparation")
    await execution_service.retry_preparation(session, epic, user.id)
    return await service.to_read(session, await _get(session, project_id, epic_id))


@router.post(
    "/projects/{project_id}/epics/{epic_id}/cards/generate", response_model=EpicRead, status_code=status.HTTP_202_ACCEPTED
)
async def generate_cards(
    project_id: uuid.UUID, epic_id: uuid.UUID, session: SessionDep, user: CurrentUserDep
) -> EpicRead:
    """Generates cards for the decisions changed since the last generation (executing epics re-approved)."""
    epic = await _get(session, project_id, epic_id)
    await repo_access.require_dispatch_access(session, user, project_id, action="epics.generate_cards")
    await execution_service.generate_for_changes(session, epic, user.id)
    return await service.to_read(session, await _get(session, project_id, epic_id))


@router.post(
    "/projects/{project_id}/epics/{epic_id}/repositories/{repository_id}/adr-comment/publish",
    response_model=EpicRead,
    status_code=status.HTTP_202_ACCEPTED,
)
async def publish_adr_comment(
    project_id: uuid.UUID, epic_id: uuid.UUID, repository_id: uuid.UUID, session: SessionDep, user: CurrentUserDep
) -> EpicRead:
    """"Publicar de novo": queues the job that republishes the repository's single ADR comment on its feature PR."""
    epic = await _get(session, project_id, epic_id)
    await repo_access.require_dispatch_access(session, user, project_id, action="epics.publish_adr_comment")
    await execution_service.publish_adr_comment(session, epic, repository_id, user.id)
    return await service.to_read(session, await _get(session, project_id, epic_id))


@router.get(
    "/projects/{project_id}/epics/{epic_id}/decisions/{key}/versions", response_model=list[TechDecisionVersionRead]
)
async def decision_versions(
    project_id: uuid.UUID, epic_id: uuid.UUID, key: str, session: SessionDep
) -> list[TechDecisionVersionRead]:
    """Every version of a decision, oldest first."""
    epic = await _get(session, project_id, epic_id)
    repo_map = await technical_service.repositories_by_id(session, epic.project_id)
    return [
        technical_service.version_read(v, repo_map) for v in await technical_service.versions(session, epic, key)
    ]


@router.get("/projects/{project_id}/epics/{epic_id}/report", response_model=EpicReport)
async def epic_report(project_id: uuid.UUID, epic_id: uuid.UUID, session: SessionDep) -> EpicReport:
    """Read-only one-page report: PRD, technical epic, run summary, latest result per agent and cards."""
    epic = await _get(session, project_id, epic_id)
    if epic.archived_at is None:
        return await report_service.build_report(session, epic_id)
    # Archived: the audit snapshot is the report (FR-025), backfilled here if it is still missing.
    snapshot = epic.report_snapshot
    if snapshot is not None:
        return SNAPSHOT_SCHEMAS[snapshot["schema_version"]](snapshot["report"])
    report = await report_service.build_report(session, epic_id)
    await archive_service.save_snapshot(session, epic_id, report, backfilled=True)
    await session.commit()
    return report


@router.post("/projects/{project_id}/epics/{epic_id}/archive", response_model=EpicRead)
async def archive_epic(
    project_id: uuid.UUID, epic_id: uuid.UUID, data: ArchiveRequest, session: SessionDep, user: CurrentUserDep
) -> EpicRead:
    """Takes the epic out of the list and the board and makes it read-only."""
    epic = await _get(session, project_id, epic_id)
    await archive_service.archive_epic(session, epic, data.reason, user)
    return await service.to_read(session, await _get(session, project_id, epic_id))


# Kept so older clients get a clear answer: archiving is permanent for every user (FR-016).
@router.post("/projects/{project_id}/epics/{epic_id}/unarchive", response_model=EpicRead)
async def unarchive_epic(project_id: uuid.UUID, epic_id: uuid.UUID) -> EpicRead:
    raise ArchivePermanentError("Archived epics are permanent")


@router.delete(
    "/projects/{project_id}/epics/{epic_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(require(Permission.EPIC_DELETE))],
)
async def delete_epic(
    project_id: uuid.UUID, epic_id: uuid.UUID, data: DeleteRequest, session: SessionDep, user: CurrentUserDep
) -> Response:
    """Permanent: removes the epic, its technical epic, cards, runs and logs."""
    epic = await _get(session, project_id, epic_id)
    await archive_service.delete_epic(session, epic, data.confirm_title, user)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
