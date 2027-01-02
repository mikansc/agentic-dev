import uuid
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Query, status
from sqlalchemy import select
from sqlalchemy.orm import undefer

from app.api.deps import SessionDep
from app.core.current_user import CurrentUserDep
from app.models import AgentRun, AgentRunContext, AgentRunLog, Epic, KanbanBoard, TaskCard
from app.schemas.agents import AgentRunRead, FallbackLogsRead, RunContextRead, RunContextSummaryRead
from app.schemas.card_chain import CardChainRead
from app.schemas.handoff import CardHandoffCreate, CardHandoffRead, CardHandoffsRead
from app.schemas.task_card import (
    AgenticExecutionUpdate,
    AgentRunLogRead,
    ArchivedCardFilters,
    ArchivedCardPage,
    CardMove,
    StepActionRequest,
    TaskCardCreate,
    TaskCardRead,
    TaskCardUpdate,
)
from app.services import agents as agent_service
from app.services import archived_cards as archived_card_service
from app.services import boards as board_service
from app.services import card_chain
from app.services import cards as card_service
from app.services import epics as epic_service
from app.services import handoffs as handoff_service
from app.services import projects as project_service
from app.services import repo_access
from app.services.errors import CardNotFoundError, ConflictError, NotFoundError, ValidationFailed
from app.services.orchestrator import active_card_filter, get_card, orchestrator

router = APIRouter(tags=["cards"])


@router.get("/projects/{project_id}/board", response_model=list[TaskCardRead])
async def get_board(
    project_id: uuid.UUID,
    session: SessionDep,
    board_id: uuid.UUID | None = None,
    epic_id: uuid.UUID | None = None,
    standalone: bool = False,
    include_archived: bool = False,
) -> list[TaskCard]:
    """Cards of one board (the default when `board_id` is omitted), standalone or of active epics;
    by default only those still on the board.

    `epic_id` keeps the cards of one epic, `standalone` only cards without an epic; `include_archived`
    adds cards already deployed.
    """
    await project_service.get_project(session, project_id)
    board = await board_service.resolve_board(session, project_id, board_id)
    if standalone and epic_id is not None:
        raise ValidationFailed(
            "standalone and epic_id cannot be combined",
            errors=[{"loc": ["query", "standalone"], "msg": "cannot be combined with epic_id"}],
        )
    query = (
        select(TaskCard)
        .outerjoin(Epic, Epic.id == TaskCard.epic_id)
        .where(TaskCard.project_id == project_id, TaskCard.board_id == board.id, active_card_filter())
    )
    if not include_archived:
        query = query.where(TaskCard.is_archived.is_(False))
    if epic_id is not None:
        query = query.where(TaskCard.epic_id == epic_id)
    if standalone:
        query = query.where(TaskCard.epic_id.is_(None))
    return list((await session.scalars(query.order_by(TaskCard.column, TaskCard.position))).all())


@router.get("/epics/{epic_id}/cards", response_model=list[TaskCardRead])
async def list_epic_cards(epic_id: uuid.UUID, session: SessionDep, include_archived: bool = True) -> list[TaskCard]:
    await epic_service.get_epic(session, epic_id)
    query = select(TaskCard).where(TaskCard.epic_id == epic_id)
    if not include_archived:
        query = query.where(TaskCard.is_archived.is_(False))
    return list((await session.scalars(query.order_by(TaskCard.created_at, TaskCard.position))).all())


@router.post("/projects/{project_id}/cards", response_model=TaskCardRead, status_code=status.HTTP_201_CREATED)
async def create_project_card(project_id: uuid.UUID, data: TaskCardCreate, session: SessionDep) -> TaskCard:
    """New card in the Backlog of `board_id` (default board when omitted); `epic_id` and
    `github_issue_number` (positive int, `#N`, or GitHub issue URL) are optional.

    `repository_id` omitted resolves the board's default repository, else the project's only active link,
    else 422 `repository_required` listing the links (D7); an unlinked link is a 409 `repository_unlinked`.
    """
    return await card_service.create_card(session, project_id, data)


@router.get("/projects/{project_id}/cards/archived", response_model=ArchivedCardPage)
async def list_archived_cards(
    project_id: uuid.UUID,
    session: SessionDep,
    q: str | None = None,
    date_from: Annotated[date | None, Query(alias="from")] = None,
    date_to: Annotated[date | None, Query(alias="to")] = None,
    tz: str | None = None,
    epic_id: str | None = None,
    requested_by_id: str | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ArchivedCardPage:
    """Finalized cards of the project across all boards, newest archive first (UC041, D2-D5, D13).

    `q` matches the title ignoring case and accents or the exact card key ignoring case; `from`/`to`
    are inclusive local days in the required `tz`; `epic_id` and `requested_by_id` accept a UUID or
    `none`; `limit` is 1-100 (default 30) and `offset` starts at 0.
    """
    await project_service.get_project(session, project_id)
    filters = archived_card_service.parse_archived_filters(
        q=q,
        date_from=date_from,
        date_to=date_to,
        tz_name=tz,
        epic_id=epic_id,
        requested_by_id=requested_by_id,
        limit=limit,
        offset=offset,
    )
    return await archived_card_service.list_archived_cards(session, project_id, filters)


@router.get("/projects/{project_id}/cards/archived/filters", response_model=ArchivedCardFilters)
async def list_archived_card_filters(
    project_id: uuid.UUID, session: SessionDep
) -> ArchivedCardFilters:
    """Epics and requesters that have finalized cards in the project, plus `has_unrequested` (D4).

    Computed over every archived card of the project, without cascading; any authenticated user can read.
    """
    await project_service.get_project(session, project_id)
    return await archived_card_service.list_archived_filters(session, project_id)


@router.get("/projects/{project_id}/cards/by-key/{key}", response_model=TaskCardRead)
async def get_card_by_key(project_id: uuid.UUID, key: str, session: SessionDep) -> TaskCard:
    """Resolves a readable key such as SPEC-7 within the project (used by the MCP server)."""
    parsed = card_service.parse_card_key(key)
    card = None
    if parsed is not None:
        prefix, number = parsed
        card = await session.scalar(
            select(TaskCard)
            .join(KanbanBoard, KanbanBoard.id == TaskCard.board_id)
            .where(
                TaskCard.project_id == project_id,
                KanbanBoard.prefix == prefix,
                TaskCard.number == number,
            )
        )
    if card is None:
        raise CardNotFoundError(f"Card {key} não encontrado")
    return card


@router.post("/epics/{epic_id}/cards", response_model=TaskCardRead, status_code=status.HTTP_201_CREATED)
async def create_card(epic_id: uuid.UUID, data: TaskCardCreate, session: SessionDep) -> TaskCard:
    """New card linked to `epic_id`; `github_issue_number` (positive int, `#N`, or GitHub issue URL) is optional."""
    epic = await epic_service.get_epic(session, epic_id)
    return await card_service.create_card(session, epic.project_id, data.model_copy(update={"epic_id": epic.id}))


async def _get_active_card(session: SessionDep, card_id: uuid.UUID) -> TaskCard:
    card = await get_card(session, card_id)
    await card_service.ensure_card_active(session, card)
    return card


@router.get("/cards/{card_id}", response_model=TaskCardRead)
async def read_card(card_id: uuid.UUID, session: SessionDep) -> TaskCard:
    return await get_card(session, card_id)


@router.patch("/cards/{card_id}", response_model=TaskCardRead)
async def update_card(card_id: uuid.UUID, data: TaskCardUpdate, session: SessionDep) -> TaskCard:
    """Edit a card's fields; it keeps its column, position, board, number and key (D2).

    `title`, `description`, `epic_id`, `repository_id` and `github_issue_number` (positive int, `#N`, GitHub
    issue URL, or `null` to unlink) stay restricted to a card idle in the Backlog, not archived, of an active
    epic; `epic_id: null` is rejected with 422 when the resulting card type is `epic`.
    A payload with only `type` edits the type in any column and status, including a running job, and
    on an archived card; a card that is not archived stays read-only while its epic is archived. A
    payload mixing `type` with another field follows the Backlog rule and applies nothing when
    refused. Becoming `epic` clears the repository; leaving it resolves one like a new card (D7, D8).
    """
    return await card_service.update_card(session, await get_card(session, card_id), data)


@router.patch("/cards/{card_id}/agentic-execution", response_model=TaskCardRead)
async def update_agentic_execution(
    card_id: uuid.UUID, data: AgenticExecutionUpdate, session: SessionDep
) -> TaskCard:
    """Turns the card's automatic agent dispatch on or off in any non-archived column (D5)."""
    card = await _get_active_card(session, card_id)
    return await orchestrator.set_agentic_execution(session, card, data.agentic_execution)


@router.delete("/cards/{card_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_card(card_id: uuid.UUID, session: SessionDep, user: CurrentUserDep) -> None:
    """Permanent: removes the card, its runs and its logs."""
    await card_service.delete_card(session, await get_card(session, card_id), user)


@router.get("/cards/{card_id}/logs", response_model=list[AgentRunLogRead])
async def read_card_logs(
    card_id: uuid.UUID, session: SessionDep, job_id: uuid.UUID | None = None, limit: int = 2000
) -> list[AgentRunLog]:
    await get_card(session, card_id)
    query = select(AgentRunLog).where(AgentRunLog.card_id == card_id)
    if job_id is not None:
        query = query.where(AgentRunLog.job_id == job_id)
    rows = await session.scalars(query.order_by(AgentRunLog.created_at.desc(), AgentRunLog.seq.desc()).limit(limit))
    return list(reversed(rows.all()))


@router.get("/cards/{card_id}/runs", response_model=list[AgentRunRead])
async def read_card_runs(card_id: uuid.UUID, session: SessionDep) -> list[AgentRun]:
    """Response, skills and warnings of every agent step run for this card."""
    await get_card(session, card_id)
    return await agent_service.list_runs(session, AgentRun.card_id == card_id)


@router.get("/cards/{card_id}/runs/{run_id}/fallback-logs", response_model=FallbackLogsRead)
async def read_card_run_fallback_logs(
    card_id: uuid.UUID, run_id: uuid.UUID, session: SessionDep
) -> FallbackLogsRead:
    """Redacted tail logs (up to 256 KB) of the failed primary attempt for a run that triggered fallback (D5)."""
    await get_card(session, card_id)
    run = await session.scalar(
        select(AgentRun)
        .options(undefer(AgentRun.fallback_primary_logs))
        .where(AgentRun.id == run_id, AgentRun.card_id == card_id)
    )
    if run is None or run.fallback_primary_logs is None:
        raise NotFoundError("Fallback logs not found")
    info = run.fallback_info if isinstance(run.fallback_info, dict) else {}
    return FallbackLogsRead(
        logs=run.fallback_primary_logs,
        truncated=bool(info.get("primary_logs_truncated", False)),
    )


@router.get("/cards/{card_id}/runs/{run_id}/context", response_model=RunContextRead)
async def read_card_run_context(card_id: uuid.UUID, run_id: uuid.UUID, session: SessionDep) -> RunContextRead:
    """What the run received: origins, fields, size, warnings and the exact text of the variable context (D9).

    The text never includes the agent's fixed prompt or the platform instructions."""
    await get_card(session, card_id)
    record = await session.scalar(
        select(AgentRunContext)
        .join(AgentRun, AgentRun.id == AgentRunContext.agent_run_id)
        .options(undefer(AgentRunContext.text))
        .where(AgentRun.id == run_id, AgentRun.card_id == card_id)
    )
    if record is None:
        raise NotFoundError("Run context not found")
    return RunContextRead(**RunContextSummaryRead.from_record(record).model_dump(), context_text=record.text or "")


@router.get("/cards/{card_id}/chain", response_model=CardChainRead)
async def read_card_chain(card_id: uuid.UUID, session: SessionDep) -> CardChainRead:
    """Agents of the card's current column, each with its latest run and whether it can restart or stop."""
    return await card_chain.build_chain_view(session, await get_card(session, card_id))


@router.get("/cards/{card_id}/handoffs", response_model=CardHandoffsRead)
async def read_card_handoffs(card_id: uuid.UUID, session: SessionDep) -> CardHandoffsRead:
    """Handoffs of the card grouped by producing agent, with their history by `seq` (epic 04edd5a0, D13)."""
    return await handoff_service.list_for_card(session, await get_card(session, card_id))


@router.get("/cards/{card_id}/handoff-versions/{seq}", response_model=CardHandoffRead)
async def read_card_handoff_by_seq(card_id: uuid.UUID, seq: int, session: SessionDep) -> CardHandoffRead:
    """One version of any producing agent, by its position (`seq`) in the card's order."""
    return await handoff_service.get_version_by_seq(session, await get_card(session, card_id), seq)


@router.get("/cards/{card_id}/handoffs/{column_key}/{version}", response_model=CardHandoffRead)
async def read_card_handoff_version(
    card_id: uuid.UUID, column_key: str, version: int, session: SessionDep
) -> CardHandoffRead:
    return await handoff_service.get_version(session, await get_card(session, card_id), column_key, version)


@router.post("/cards/{card_id}/handoffs", response_model=CardHandoffRead, status_code=status.HTTP_201_CREATED)
async def create_card_handoff(
    card_id: uuid.UUID, data: CardHandoffCreate, session: SessionDep, user: CurrentUserDep
) -> CardHandoffRead:
    """A new human version of a producing column's handoff; refused while the card's job runs.

    The new version keeps the references of the previous one; sending `refs` (top level or inside `content`)
    answers `422 handoff_refs_read_only`."""
    return await handoff_service.create_human(session, await get_card(session, card_id), data, user.id)


@router.post("/cards/{card_id}/steps/{step_index}/restart", response_model=TaskCardRead)
async def restart_card_step(
    card_id: uuid.UUID, step_index: int, data: StepActionRequest, session: SessionDep, user: CurrentUserDep
) -> TaskCard:
    """Runs the chain again from this agent, with the previous agent's output and current agent versions."""
    card = await _get_active_card(session, card_id)
    await repo_access.require_dispatch_access(session, user, card.project_id, action="cards.restart_step")
    return await orchestrator.restart_step(session, card, step_index, data.agent_id, requested_by=user.id)


@router.post("/cards/{card_id}/steps/{step_index}/run", response_model=TaskCardRead)
async def run_card_step(
    card_id: uuid.UUID, step_index: int, data: StepActionRequest, session: SessionDep, user: CurrentUserDep
) -> TaskCard:
    """Runs only this agent of the chain (Play), regardless of the card's agentic flag."""
    card = await _get_active_card(session, card_id)
    await repo_access.require_dispatch_access(session, user, card.project_id, action="cards.run_step")
    return await orchestrator.run_step(session, card, step_index, data.agent_id, requested_by=user.id)


@router.post("/cards/{card_id}/steps/{step_index}/stop", response_model=TaskCardRead)
async def stop_card_step(card_id: uuid.UUID, step_index: int, data: StepActionRequest, session: SessionDep) -> TaskCard:
    """Stops the running agent; the following agents of the chain do not run."""
    card = await _get_active_card(session, card_id)
    return await orchestrator.stop_step(session, card, step_index, data.agent_id)


@router.post("/cards/{card_id}/move", response_model=TaskCardRead)
async def move_card(card_id: uuid.UUID, data: CardMove, session: SessionDep, user: CurrentUserDep) -> TaskCard:
    """The column's agents run on the runners of the user who moved the card (D1), if GitHub does not
    deny them the repository (D2).

    `board_id` of another board of the project moves the card there, with a new number and key (D7);
    without it, or with the card's current board, the move stays within the card's board."""
    card = await _get_active_card(session, card_id)
    await repo_access.require_dispatch_access(session, user, card.project_id, action="cards.move")
    if data.board_id is not None and data.board_id != card.board_id:
        return await orchestrator.change_board(session, card, data.board_id, data.column, force=data.force)
    return await orchestrator.move_card(
        session, card, data.column, position=data.position, force=data.force, requested_by=user.id
    )


@router.post("/cards/{card_id}/retry", response_model=TaskCardRead)
async def retry_card(card_id: uuid.UUID, session: SessionDep, user: CurrentUserDep) -> TaskCard:
    card = await _get_active_card(session, card_id)
    await repo_access.require_dispatch_access(session, user, card.project_id, action="cards.retry")
    return await orchestrator.retry_card(session, card, requested_by=user.id)


@router.post("/cards/{card_id}/run", response_model=TaskCardRead)
async def run_card(card_id: uuid.UUID, session: SessionDep, user: CurrentUserDep) -> TaskCard:
    """Runs the whole chain of the card's current column on demand, regardless of the agentic flag
    (RF-16, D6); the card must have no active run and its column must have agents."""
    card = await _get_active_card(session, card_id)
    await repo_access.require_dispatch_access(session, user, card.project_id, action="cards.run")
    return await orchestrator.run_card(session, card, requested_by=user.id)


@router.post("/cards/{card_id}/cancel", response_model=TaskCardRead)
async def cancel_card(card_id: uuid.UUID, session: SessionDep) -> TaskCard:
    return await orchestrator.cancel_card(session, await _get_active_card(session, card_id))


@router.post("/cards/{card_id}/archive", response_model=TaskCardRead)
async def archive_card(card_id: uuid.UUID, session: SessionDep) -> TaskCard:
    """Manual deploy confirmation for cards in the board's final column, whatever its auto-archive option."""
    card = await _get_active_card(session, card_id)
    if not await board_service.is_final(session, card.board_id, card.column):
        raise ConflictError("Only cards in the final column can be archived")
    return await orchestrator.archive_card(session, card)
