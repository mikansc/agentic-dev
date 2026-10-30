import uuid

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy import select

from app.api.deps import SessionDep
from app.models import AgentRun, Delivery, PipelineScope
from app.schemas.agents import AgentRunRead
from app.schemas.board import BoardRef
from app.schemas.delivery_report import SNAPSHOT_SCHEMAS, DeliveryReport
from app.core.current_user import CurrentUserDep
from app.core.permissions import Permission, require
from app.schemas.delivery import (
    ArchiveRequest,
    DeleteRequest,
    DeliveryCreate,
    DeliveryRead,
    DeliverySummary,
    ExecutionPreview,
    StageRead,
    StageUpdate,
)
from app.services import agents as agent_service
from app.services import deliveries as service
from app.services import delivery_archive as archive_service
from app.services import delivery_phases as phase_service
from app.services import delivery_report as report_service
from app.services import projects as project_service
from app.services.errors import ArchivePermanentError, NotFoundError
from app.services.orchestrator import orchestrator

router = APIRouter(tags=["deliveries"])


async def _get(session: SessionDep, project_id: uuid.UUID, delivery_id: uuid.UUID) -> Delivery:
    delivery = await service.get_delivery(session, delivery_id, with_cards=True)
    if delivery.project_id != project_id:
        raise NotFoundError("Delivery not found")
    return delivery


async def _read(session: SessionDep, delivery: Delivery) -> DeliveryRead:
    names = await phase_service.phase_names(session, delivery.project_id)
    read = DeliveryRead.model_validate(delivery)
    return read.model_copy(update={"phase_name": names.get(delivery.phase, delivery.phase)})


async def _summaries(session: SessionDep, project_id: uuid.UUID, deliveries: list[Delivery]) -> list[DeliverySummary]:
    """One phase-names query for the whole list."""
    names = await phase_service.phase_names(session, project_id)
    return [
        DeliverySummary.model_validate(d).model_copy(update={"phase_name": names.get(d.phase, d.phase)})
        for d in deliveries
    ]


@router.post(
    "/projects/{project_id}/deliveries", response_model=DeliveryRead, status_code=status.HTTP_201_CREATED
)
async def create_delivery(project_id: uuid.UUID, data: DeliveryCreate, session: SessionDep) -> DeliveryRead:
    await project_service.get_project(session, project_id)
    return await _read(session, await service.create_delivery(session, project_id, data))


@router.get("/projects/{project_id}/deliveries", response_model=list[DeliverySummary])
async def list_deliveries(project_id: uuid.UUID, session: SessionDep) -> list[DeliverySummary]:
    """Active deliveries only; archived ones are listed by /deliveries/archived."""
    await project_service.get_project(session, project_id)
    rows = await session.scalars(
        select(Delivery)
        .where(Delivery.project_id == project_id, Delivery.archived_at.is_(None))
        .order_by(Delivery.created_at.desc())
    )
    return await _summaries(session, project_id, list(rows.all()))


@router.get("/projects/{project_id}/deliveries/archived", response_model=list[DeliverySummary])
async def list_archived_deliveries(project_id: uuid.UUID, session: SessionDep) -> list[DeliverySummary]:
    """Most recently archived first."""
    await project_service.get_project(session, project_id)
    rows = await session.scalars(
        select(Delivery)
        .where(Delivery.project_id == project_id, Delivery.archived_at.is_not(None))
        .order_by(Delivery.archived_at.desc())
    )
    return await _summaries(session, project_id, list(rows.all()))


@router.get("/projects/{project_id}/deliveries/{delivery_id}", response_model=DeliveryRead)
async def get_delivery(project_id: uuid.UUID, delivery_id: uuid.UUID, session: SessionDep) -> DeliveryRead:
    """Full delivery with every phase artifact and all cards, active and archived."""
    return await _read(session, await _get(session, project_id, delivery_id))


@router.get("/projects/{project_id}/deliveries/{delivery_id}/report", response_model=DeliveryReport)
async def delivery_report(project_id: uuid.UUID, delivery_id: uuid.UUID, session: SessionDep) -> DeliveryReport:
    """Read-only one-page report: stages, run summary, latest result per agent and cards."""
    delivery = await _get(session, project_id, delivery_id)
    if delivery.archived_at is None:
        return await report_service.build_report(session, delivery_id)
    # Archived: the audit snapshot is the report (FR-025), backfilled here if it is still missing.
    snapshot = delivery.report_snapshot
    if snapshot is not None:
        return SNAPSHOT_SCHEMAS[snapshot["schema_version"]].model_validate(snapshot["report"])
    report = await report_service.build_report(session, delivery_id)
    await archive_service.save_snapshot(session, delivery_id, report, backfilled=True)
    await session.commit()
    return report


@router.put("/projects/{project_id}/deliveries/{delivery_id}/stages/{phase}", response_model=StageRead)
async def update_stage(
    project_id: uuid.UUID, delivery_id: uuid.UUID, phase: str, data: StageUpdate, session: SessionDep
) -> object:
    return await service.update_stage(session, await _get(session, project_id, delivery_id), phase, data)


@router.post("/projects/{project_id}/deliveries/{delivery_id}/stages/{phase}/approve", response_model=StageRead)
async def approve_stage(
    project_id: uuid.UUID, delivery_id: uuid.UUID, phase: str, session: SessionDep
) -> object:
    return await service.approve_stage(session, await _get(session, project_id, delivery_id), phase)


@router.get(
    "/projects/{project_id}/deliveries/{delivery_id}/stages/{phase}/runs", response_model=list[AgentRunRead]
)
async def stage_runs(
    project_id: uuid.UUID, delivery_id: uuid.UUID, phase: str, session: SessionDep
) -> list[AgentRun]:
    delivery = await _get(session, project_id, delivery_id)
    return await agent_service.list_runs(
        session,
        AgentRun.delivery_id == delivery.id,
        AgentRun.scope == PipelineScope.PHASE,
        AgentRun.target == phase,
    )


@router.post(
    "/projects/{project_id}/deliveries/{delivery_id}/stages/{phase}/run",
    response_model=StageRead,
    status_code=status.HTTP_202_ACCEPTED,
)
async def run_stage(
    project_id: uuid.UUID, delivery_id: uuid.UUID, phase: str, session: SessionDep
) -> object:
    """Dispatches the phase's agent pipeline to the project's Local Runner."""
    delivery = await _get(session, project_id, delivery_id)
    archive_service.ensure_active(delivery)
    stage = service.stage_of(delivery, phase)
    await orchestrator.run_stage(session, delivery, stage)
    return stage


@router.post("/projects/{project_id}/deliveries/{delivery_id}/advance", response_model=DeliveryRead)
async def advance_delivery(project_id: uuid.UUID, delivery_id: uuid.UUID, session: SessionDep) -> DeliveryRead:
    delivery, board = await service.advance_delivery(session, await _get(session, project_id, delivery_id))
    read = await _read(session, delivery)
    return read if board is None else read.model_copy(update={"execution_board": BoardRef.model_validate(board)})


@router.get(
    "/projects/{project_id}/deliveries/{delivery_id}/execution-preview", response_model=ExecutionPreview
)
async def execution_preview(project_id: uuid.UUID, delivery_id: uuid.UUID, session: SessionDep) -> ExecutionPreview:
    """The default board and the number of cards an advance into Execution would create (FR-034)."""
    board, count = await service.execution_preview(session, await _get(session, project_id, delivery_id))
    return ExecutionPreview(board=BoardRef.model_validate(board), card_count=count)


@router.post("/projects/{project_id}/deliveries/{delivery_id}/archive", response_model=DeliveryRead)
async def archive_delivery(
    project_id: uuid.UUID, delivery_id: uuid.UUID, data: ArchiveRequest, session: SessionDep, user: CurrentUserDep
) -> DeliveryRead:
    """Takes the delivery out of the list and the board and makes it read-only."""
    delivery = await _get(session, project_id, delivery_id)
    await archive_service.archive_delivery(session, delivery, data.reason, user)
    return await _read(session, await _get(session, project_id, delivery_id))


# Kept so older clients get a clear answer: archiving is permanent for every user (FR-016).
@router.post("/projects/{project_id}/deliveries/{delivery_id}/unarchive", response_model=DeliveryRead)
async def unarchive_delivery(project_id: uuid.UUID, delivery_id: uuid.UUID) -> DeliveryRead:
    raise ArchivePermanentError("Archived deliveries are permanent")


@router.delete(
    "/projects/{project_id}/deliveries/{delivery_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(require(Permission.DELIVERY_DELETE))],
)
async def delete_delivery(
    project_id: uuid.UUID, delivery_id: uuid.UUID, data: DeleteRequest, session: SessionDep, user: CurrentUserDep
) -> Response:
    """Permanent: removes the delivery, its stages, cards, runs and logs."""
    delivery = await _get(session, project_id, delivery_id)
    await archive_service.delete_delivery(session, delivery, data.confirm_title, user)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
