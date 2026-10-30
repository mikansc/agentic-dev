"""Kanban / job orchestration: column triggers, dispatch to Local Runners, auto-advance and archiving.

Every state change is committed first and then broadcast to the project's browser clients,
so the UI never shows a state that is not persisted.
"""

import logging
import re
import uuid
from collections import defaultdict
from typing import Any

from sqlalchemy import ColumnElement, func, or_, select, update
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import db
from app.models import (
    AgentRun,
    AgentRunLog,
    AgentRunStatus,
    CardStatus,
    TASK_BREAKDOWN,
    Delivery,
    DeliveryStageData,
    DiscoverIdea,
    DiscoverMessage,
    DiscoverTurn,
    DiscoverTurnStatus,
    FINAL_KEY,
    HandoffOrigin,
    PipelineScope,
    PipelineStep,
    Project,
    StageStatus,
    TaskCard,
)
from app.models.mixins import utcnow
from app.schemas.agents import AgentRunRead, StepSpec
from app.schemas.handoff import HandoffContent
from app.schemas.task_card import TaskCardRead
from app.schemas.ws_messages import (
    AgentRunFinished,
    AgentRunStarted,
    AgentRunUpdated,
    CardEvent,
    CardLogEvent,
    DeliveryEvent,
    DiscoverDispatch,
    DiscoverFinished,
    DiscoverLogEvent,
    DiscoverUpdatedEvent,
    JobCancel,
    JobDispatch,
    JobFinished,
    LogStreamMsg,
    RunnerStatusEvent,
    StageDispatch,
    StageFinished,
    StageLogEvent,
)
from app.services import boards as board_service
from app.services import projects as project_service
from app.services import card_chain
from app.services import discover as discover_service
from app.services import handoffs as handoff_service
from app.services import usage as usage_service
from app.services.connection_manager import ConnectionManager, RunnerConnection, manager
from app.services.delivery_phases import ordered_phases
from app.services.discover_envelope import render_transcript
from app.services.errors import CardBusyError, ConflictError, JobRunningError, NoRunnerError, NotFoundError
from app.services.task_parser import parse_tasks

logger = logging.getLogger(__name__)

# Column key -> built-in runner actions executed before the column's agents. Only the default
# columns have them: custom columns (c_<hex>) run just their agents (feature 026, research R8).
COLUMN_ACTIONS: dict[str, list[str]] = {
    "review": ["ensure_pull_request"],
}

RETRYABLE = {CardStatus.FAILED, CardStatus.RUNNER_DISCONNECTED, CardStatus.CANCELLED, CardStatus.QUEUED}


def step_specs(steps: list[PipelineStep], start_index: int = 0) -> list[StepSpec]:
    """Snapshots each step's agent as it is now: later edits only affect later dispatches.

    From `start_index` on (a restarted chain), keeping each step's original index.
    """
    return [
        StepSpec(step_index=i, agent_id=s.agent_id, chain_previous=s.chain_previous and i > 0, **s.agent.snapshot())
        for i, s in enumerate(steps)
        if i >= start_index
    ]


def active_card_filter() -> ColumnElement[bool]:
    """Cards that are standalone or belong to an active delivery (feature 014).

    Use with `outerjoin(Delivery, Delivery.id == TaskCard.delivery_id)`.
    """
    return or_(TaskCard.delivery_id.is_(None), Delivery.archived_at.is_(None))


def branch_name_for(card: TaskCard) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", card.title.lower()).strip("-")[:40].strip("-") or "task"
    return f"feature/{str(card.id)[:8]}-{slug}"


class Orchestrator:
    def __init__(self, connections: ConnectionManager) -> None:
        self.connections = connections
        self._log_seq: dict[uuid.UUID, int] = defaultdict(int)

    # ---------- broadcasting ----------

    async def broadcast_card(self, card: TaskCard) -> None:
        await self.connections.broadcast(
            card.project_id, CardEvent(card=TaskCardRead.model_validate(card).model_dump(mode="json"))
        )

    async def broadcast_runner_status(self, project_id: uuid.UUID) -> None:
        runners = self.connections.runners_for(project_id)
        await self.connections.broadcast(
            project_id,
            RunnerStatusEvent(project_id=project_id, online=bool(runners), runners=[r.name for r in runners]),
        )

    # ---------- card transitions ----------

    async def _next_position(self, session: AsyncSession, board_id: uuid.UUID, column: str) -> int:
        """End of the column on the board, which mixes cards of every delivery and standalone ones."""
        current = await session.scalar(
            select(func.max(TaskCard.position)).where(
                TaskCard.board_id == board_id, TaskCard.column == column, TaskCard.is_archived.is_(False)
            )
        )
        return 0 if current is None else current + 1

    async def move_card(
        self,
        session: AsyncSession,
        card: TaskCard,
        column: str,
        *,
        position: int | None = None,
        force: bool = False,
    ) -> TaskCard:
        if card.is_archived:
            raise ConflictError("Archived cards cannot be moved")
        await board_service.get_active_column(session, card.board_id, column)
        if card.column == column:
            if position is not None:
                card.position = position
                await session.commit()
                await self.broadcast_card(card)
            return card
        if card.status == CardStatus.RUNNING:
            if not force:
                raise JobRunningError(
                    "An agent job is running for this card; confirm to interrupt it before moving."
                )
            await self._cancel_job(card)
        card.column = column
        card.position = position if position is not None else await self._next_position(session, card.board_id, column)
        card.status = CardStatus.IDLE
        card.current_job_id = None
        card.last_error = None
        card.resume_step_index = None
        await session.commit()
        await self.trigger_column(session, card)
        return card

    async def trigger_column(self, session: AsyncSession, card: TaskCard) -> None:
        """Reacts to a card entering (or being retried in) its current column.

        A card queued by a restart (`resume_step_index`) resumes from that step if the chain still allows it.
        """
        if card.resume_step_index is not None:
            await self._resume_card_job(session, card, card.resume_step_index)
            return
        steps = await board_service.get_column_steps(session, card.board_id, card.column)
        if steps:
            await self._dispatch_card_job(session, card, steps)
        elif card.column == FINAL_KEY:
            await self.archive_card(session, card)
        else:
            await session.commit()
            await self.broadcast_card(card)

    async def _resume_card_job(self, session: AsyncSession, card: TaskCard, start: int) -> None:
        """Dispatches a queued restart; fails the card if the chain changed while it waited (research R4)."""
        steps, latest = await card_chain.load_chain(session, card)
        try:
            card_chain.validate_resume(steps, latest, start)
        except ConflictError as exc:
            hint = "" if "Tentar novamente" in exc.detail else ' Use "Tentar novamente" para rodar a cadeia inteira.'
            card.status = CardStatus.FAILED
            card.last_error = f"Não foi possível retomar a partir do agente {start + 1}: {exc.detail}{hint}"
            card.resume_step_index = None
            await session.commit()
            await self.broadcast_card(card)
            return
        previous_output = card_chain.previous_output_for(steps, latest, start)
        await self._dispatch_card_job(session, card, steps, start, previous_output)

    async def _dispatch_card_job(
        self,
        session: AsyncSession,
        card: TaskCard,
        steps: list[PipelineStep],
        start_index: int = 0,
        previous_output: str | None = None,
    ) -> None:
        """Dispatches the chain from `start_index`; without a runner the card waits in the queue
        and remembers where to resume.

        Every card job goes through here (move, retry, restart, queue, recovery), so this is where a
        consuming column picks the handoff of the moment — or fails when there is none (feature 027, R6).
        """
        column = await board_service.find_column(session, card.board_id, card.column)
        handoff = None
        if column is not None and column.handoff_consumes:
            handoff = await handoff_service.latest_for_dispatch(session, card)
            if handoff is None:
                card.status = CardStatus.FAILED
                card.last_error = handoff_service.HANDOFF_UNAVAILABLE
                card.current_job_id = None
                card.resume_step_index = None
                await session.commit()
                await self.broadcast_card(card)
                return
        runner = self.connections.pick_runner(card.project_id)
        if runner is None:
            card.status = CardStatus.QUEUED
            card.resume_step_index = start_index or None
            await session.commit()
            await self.broadcast_card(card)
            return
        project = await session.get(Project, card.project_id)
        assert project is not None
        job_id = uuid.uuid4()
        card.current_job_id = job_id
        card.status = CardStatus.RUNNING
        card.last_error = None
        card.resume_step_index = None
        card.branch_name = card.branch_name or branch_name_for(card)
        specs = step_specs(steps, start_index)
        runs = self._pending_runs(
            card.project_id, job_id, PipelineScope.COLUMN, card.column, specs, card_id=card.id, board_id=card.board_id
        )
        # Only the chain's first agent gets the handoff; a restart from step N > 0 does not run it (R7).
        if handoff is not None and start_index == 0 and runs:
            runs[0].consumed_handoff_id = handoff.id
        session.add_all(runs)
        await session.commit()
        await self._broadcast_runs(card.project_id, runs)
        message = JobDispatch(
            task_id=card.id,
            job_id=job_id,
            delivery_id=card.delivery_id,
            column=card.column,
            column_name=column.name if column is not None else None,
            board_name=card.board.name,
            branch_name=card.branch_name,
            base_branch=project.default_branch,
            title=card.title,
            description=card.description,
            steps=specs,
            actions=COLUMN_ACTIONS.get(card.column, []),
            previous_output=previous_output,
            produce_handoff=column is not None and column.handoff_produces,
            handoff=await handoff_service.to_dispatch(session, card, handoff) if handoff is not None else None,
        )
        runner.active_jobs[job_id] = card.id
        if not await self.connections.send_to_runner(runner, message):
            runner.active_jobs.pop(job_id, None)
            card.status = CardStatus.RUNNER_DISCONNECTED
            card.current_job_id = None
            await self._close_runs(session, job_id, "Failed to reach runner")
            await session.commit()
        await self.broadcast_card(card)

    async def _cancel_job(self, card: TaskCard) -> None:
        if card.current_job_id is None:
            return
        runner = self.connections.find_job(card.project_id, card.current_job_id)
        if runner is not None:
            runner.active_jobs.pop(card.current_job_id, None)
            await self.connections.send_to_runner(runner, JobCancel(task_id=card.id, job_id=card.current_job_id))
        await self._close_runs_of_job(card.project_id, card.current_job_id, "Job cancelled", AgentRunStatus.CANCELLED)

    async def cancel_card(self, session: AsyncSession, card: TaskCard) -> TaskCard:
        if card.status != CardStatus.RUNNING:
            raise ConflictError("No job is running for this card")
        return await self._cancel_running(session, card)

    async def _cancel_running(self, session: AsyncSession, card: TaskCard) -> TaskCard:
        await self._cancel_job(card)
        card.status = CardStatus.CANCELLED
        card.current_job_id = None
        card.resume_step_index = None
        await session.commit()
        await self.broadcast_card(card)
        return card

    async def retry_card(self, session: AsyncSession, card: TaskCard) -> TaskCard:
        if card.status not in RETRYABLE:
            raise ConflictError(f"Cards with status '{card.status}' cannot be retried")
        # Retry always runs the whole chain, even over a queued restart.
        card.resume_step_index = None
        await self.trigger_column(session, card)
        return card

    async def restart_step(
        self, session: AsyncSession, card: TaskCard, step_index: int, agent_id: uuid.UUID
    ) -> TaskCard:
        """Runs the chain again from `step_index` as the automatic flow would (feature 016, R1):
        a new job with steps `step_index..end`, fed the output of the previous step."""
        steps, latest = await card_chain.validate_restart(session, card, step_index, agent_id)
        # Compare-and-set on the status read above: of two concurrent restarts only one matches
        # the row (R8). The update stays in the dispatch's transaction, so no one sees it half done.
        claimed = await session.execute(
            update(TaskCard)
            .where(TaskCard.id == card.id, TaskCard.status == card.status)
            .values(status=CardStatus.QUEUED)
            .execution_options(synchronize_session=False)
        )
        if claimed.rowcount == 0:  # type: ignore[attr-defined]
            await session.rollback()
            raise CardBusyError(card_chain.CARD_BUSY)
        card.status = CardStatus.QUEUED
        card.last_error = None
        previous_output = card_chain.previous_output_for(steps, latest, step_index)
        await self._dispatch_card_job(session, card, steps, step_index, previous_output)
        return card

    async def stop_step(
        self, session: AsyncSession, card: TaskCard, step_index: int, agent_id: uuid.UUID
    ) -> TaskCard:
        """Stops the running agent and the rest of the chain: the card's job is cancelled (R7)."""
        await card_chain.validate_stop(session, card, step_index, agent_id)
        return await self._cancel_running(session, card)

    async def archive_card(self, session: AsyncSession, card: TaskCard) -> TaskCard:
        card.is_archived = True
        card.archived_at = utcnow()
        if card.status not in (CardStatus.SUCCESS,):
            card.status = CardStatus.SUCCESS
        card.current_job_id = None
        await session.commit()
        await self.broadcast_card(card)
        return card

    # ---------- runner lifecycle ----------

    async def recover_after_restart(self) -> None:
        """No runner is connected at startup, so any job still marked running died with the old process."""
        async with db.session() as session:
            await session.execute(
                update(TaskCard)
                .where(TaskCard.status == CardStatus.RUNNING)
                .values(
                    status=CardStatus.RUNNER_DISCONNECTED,
                    current_job_id=None,
                    last_error="Server restarted during the job",
                )
            )
            running_stages = await session.scalars(
                select(DeliveryStageData).where(DeliveryStageData.status == StageStatus.RUNNING)
            )
            for stage in running_stages.all():
                stage.status = StageStatus.FAILED
                stage.artifacts = {**stage.artifacts, "job_id": None, "error": "Server restarted during the job"}
            await session.execute(
                update(AgentRun)
                .where(AgentRun.status == AgentRunStatus.RUNNING)
                .values(status=AgentRunStatus.FAILED, error="runner_disconnected", finished_at=utcnow())
            )
            await session.execute(
                update(AgentRun).where(AgentRun.status == AgentRunStatus.PENDING).values(status=AgentRunStatus.SKIPPED)
            )
            running_turns = await session.scalars(
                select(DiscoverTurn).where(DiscoverTurn.status == DiscoverTurnStatus.RUNNING)
            )
            for turn in running_turns.all():
                idea = await session.get(DiscoverIdea, turn.idea_id)
                if idea is not None:
                    await discover_service.finish_turn(
                        session, idea, turn, DiscoverTurnStatus.FAILED, error="Servidor reiniciado durante o turno"
                    )
            await session.commit()

    async def on_runner_online(self, project_id: uuid.UUID) -> None:
        await self.broadcast_runner_status(project_id)
        async with db.session() as session:
            queued = (
                await session.scalars(
                    select(TaskCard)
                    .outerjoin(Delivery, Delivery.id == TaskCard.delivery_id)
                    .where(
                        TaskCard.project_id == project_id,
                        TaskCard.status == CardStatus.QUEUED,
                        TaskCard.is_archived.is_(False),
                        active_card_filter(),
                    )
                    .order_by(TaskCard.updated_at)
                )
            ).all()
            for card in queued:
                await self.trigger_column(session, card)

    async def on_runner_lost(self, conn: RunnerConnection) -> None:
        """Runner disconnected or missed heartbeats: its in-flight jobs can no longer complete."""
        async with db.session() as session:
            for job_id in conn.active_jobs:
                await self._close_runs(session, job_id, "runner_disconnected")
            await session.commit()
            for job_id, task_id in list(conn.active_jobs.items()):
                if task_id is not None:
                    card = await session.get(TaskCard, task_id)
                    if card is not None and card.current_job_id == job_id:
                        card.status = CardStatus.RUNNER_DISCONNECTED
                        card.current_job_id = None
                        card.last_error = f"Runner '{conn.name}' disconnected during the job"
                        await session.commit()
                        await self.broadcast_card(card)
                else:
                    stage = await session.scalar(
                        select(DeliveryStageData).where(DeliveryStageData.artifacts["job_id"].as_string() == str(job_id))
                    )
                    if stage is not None and stage.status == StageStatus.RUNNING:
                        await self._finish_stage(session, stage, StageStatus.FAILED, None, "Runner disconnected")
                    elif stage is None:
                        await self._fail_discover_job(session, job_id, discover_service.RUNNER_LOST)
            conn.active_jobs.clear()
        await self.broadcast_runner_status(conn.project_id)

    # ---------- agent runs ----------

    @staticmethod
    def _pending_runs(
        project_id: uuid.UUID,
        job_id: uuid.UUID,
        scope: PipelineScope,
        target: str,
        specs: list[StepSpec],
        *,
        card_id: uuid.UUID | None = None,
        delivery_id: uuid.UUID | None = None,
        board_id: uuid.UUID | None = None,
    ) -> list[AgentRun]:
        """One `pending` row per dispatched step, so the UI shows the whole pipeline while it runs."""
        return [
            AgentRun(
                id=uuid.uuid4(),
                project_id=project_id,
                job_id=job_id,
                card_id=card_id,
                delivery_id=delivery_id,
                board_id=board_id,
                scope=scope,
                target=target,
                step_index=spec.step_index,
                agent_id=spec.agent_id,
                agent_snapshot=spec.model_dump(
                    mode="json", include={"name", "model", "prompt", "skills", "command", "can_write", "version"}
                ),
                output="",
                skills_called=[],
                warnings=[],
                status=AgentRunStatus.PENDING,
            )
            for spec in specs
        ]

    async def _broadcast_runs(self, project_id: uuid.UUID, runs: list[AgentRun]) -> None:
        for run in runs:
            await self.connections.broadcast(project_id, AgentRunUpdated(run=AgentRunRead.model_validate(run)))

    async def _close_runs(
        self,
        session: AsyncSession,
        job_id: uuid.UUID,
        reason: str,
        running_status: AgentRunStatus = AgentRunStatus.FAILED,
    ) -> list[AgentRun]:
        """Ends a job's unfinished runs: the running step ends with `running_status`, pending steps never ran."""
        runs = (
            await session.scalars(
                select(AgentRun).where(
                    AgentRun.job_id == job_id,
                    AgentRun.status.in_((AgentRunStatus.PENDING, AgentRunStatus.RUNNING)),
                )
            )
        ).all()
        for run in runs:
            if run.status == AgentRunStatus.RUNNING:
                run.status = running_status
                run.error = reason
                run.finished_at = utcnow()
            else:
                run.status = AgentRunStatus.SKIPPED
        return list(runs)

    async def _close_runs_of_job(
        self,
        project_id: uuid.UUID,
        job_id: uuid.UUID,
        reason: str,
        running_status: AgentRunStatus = AgentRunStatus.FAILED,
    ) -> None:
        async with db.session() as session:
            runs = await self._close_runs(session, job_id, reason, running_status)
            await session.commit()
        await self._broadcast_runs(project_id, runs)

    async def _get_run(self, session: AsyncSession, conn: RunnerConnection, job_id: uuid.UUID, step: int) -> AgentRun | None:
        return await session.scalar(
            select(AgentRun).where(
                AgentRun.job_id == job_id, AgentRun.step_index == step, AgentRun.project_id == conn.project_id
            )
        )

    async def handle_agent_run_started(self, conn: RunnerConnection, msg: AgentRunStarted) -> None:
        async with db.session() as session:
            run = await self._get_run(session, conn, msg.job_id, msg.step_index)
            if run is None or run.status != AgentRunStatus.PENDING:
                return
            run.status = AgentRunStatus.RUNNING
            run.started_at = msg.started_at or utcnow()
            await session.commit()
        await self._broadcast_runs(conn.project_id, [run])

    async def handle_agent_run_finished(self, conn: RunnerConnection, msg: AgentRunFinished) -> None:
        async with db.session() as session:
            run = await self._get_run(session, conn, msg.job_id, msg.step_index)
            if run is None or run.status not in (AgentRunStatus.PENDING, AgentRunStatus.RUNNING):
                return
            run.status = AgentRunStatus(msg.status)
            run.output = msg.output
            run.skills_called = msg.skills_called
            run.warnings = [w.model_dump() for w in msg.warnings]
            run.chained_input = msg.chained_input
            run.error = msg.error
            if msg.handoff is not None and msg.status == "success":
                # The runner validated the block; the cloud does not trust it blindly (feature 027, R4).
                try:
                    run.produced_handoff = HandoffContent.model_validate(msg.handoff).model_dump()
                except ValidationError as exc:
                    run.status = AgentRunStatus.FAILED
                    run.error = f"Invalid handoff: {exc.errors()[0]['msg']}"
            run.started_at = run.started_at or utcnow()
            run.finished_at = msg.finished_at or utcnow()
            await usage_service.record_usage_safely(session, run=run, run_status=msg.status, usage=msg.usage)
            await session.commit()
            await session.refresh(run, ["usage"])  # browsers show the run's usage right away (US3)
        await self._broadcast_runs(conn.project_id, [run])

    # ---------- runner messages ----------

    async def handle_log(self, conn: RunnerConnection, msg: LogStreamMsg) -> None:
        if msg.task_id is not None:
            async with db.session() as session:
                card = await session.get(TaskCard, msg.task_id)
                if card is None or card.project_id != conn.project_id:
                    return
                job_id = msg.job_id or card.current_job_id or uuid.UUID(int=0)
                self._log_seq[job_id] += 1
                session.add(
                    AgentRunLog(
                        card_id=card.id,
                        job_id=job_id,
                        board_id=card.board_id,
                        column=card.column,
                        seq=self._log_seq[job_id],
                        stream=msg.stream,
                        chunk=msg.chunk,
                    )
                )
                await session.commit()
            await self.connections.broadcast(
                conn.project_id, CardLogEvent(task_id=msg.task_id, job_id=job_id, stream=msg.stream, chunk=msg.chunk)
            )
        elif msg.delivery_id is not None and msg.phase is not None:
            await self.connections.broadcast(
                conn.project_id,
                StageLogEvent(delivery_id=msg.delivery_id, phase=msg.phase, stream=msg.stream, chunk=msg.chunk),
            )
        elif msg.idea_id is not None:
            await self._relay_discover_log(conn, msg)

    async def handle_job_finished(self, conn: RunnerConnection, msg: JobFinished) -> None:
        if msg.job_id is not None:
            conn.active_jobs.pop(msg.job_id, None)
            self._log_seq.pop(msg.job_id, None)
            await self._close_runs_of_job(conn.project_id, msg.job_id, msg.error or msg.status)
        async with db.session() as session:
            card = await session.get(TaskCard, msg.task_id)
            if card is None or card.project_id != conn.project_id:
                return
            if card.status != CardStatus.RUNNING or (msg.job_id is not None and msg.job_id != card.current_job_id):
                logger.info("Ignoring stale JOB_FINISHED for card %s", card.id)
                return
            card.current_job_id = None
            card.commit_hash = msg.commit_hash or card.commit_hash
            card.last_summary = msg.summary
            if msg.status == "failed":
                # Edge case: a failing agent never advances the card.
                card.status = CardStatus.FAILED
                card.last_error = msg.error or msg.summary or "Agent job failed"
                await session.commit()
                await self.broadcast_card(card)
                return
            if msg.status == "cancelled":
                card.status = CardStatus.CANCELLED
                await session.commit()
                await self.broadcast_card(card)
                return

            column = await board_service.find_column(session, card.board_id, card.column)
            if column is not None and column.handoff_produces and msg.job_id is not None:
                # Before the auto-advance below, so the next column already finds it (feature 027, R4).
                # Filtered in Python: an unset JSON column may hold JSON null rather than SQL NULL.
                runs = await session.scalars(
                    select(AgentRun).where(AgentRun.job_id == msg.job_id).order_by(AgentRun.step_index.desc())
                )
                produced = next((r for r in runs if r.produced_handoff is not None), None)
                if produced is None or produced.produced_handoff is None:
                    card.status = CardStatus.FAILED
                    card.last_error = handoff_service.HANDOFF_MISSING
                    await session.commit()
                    await self.broadcast_card(card)
                    return
                handoff = await handoff_service.create_version(
                    session,
                    card,
                    card.column,
                    HandoffContent.model_validate(produced.produced_handoff),
                    origin=HandoffOrigin.AGENT,
                    agent_run_id=produced.id,
                )
                await handoff_service.broadcast(handoff)

            card.status = CardStatus.SUCCESS
            if card.column == FINAL_KEY:
                # Successful pipeline in the final column == deploy confirmed.
                await self.archive_card(session, card)
                return
            following = await board_service.next_column(session, card.board_id, card.column)
            if column is not None and column.auto_advance and following is not None:
                await self.move_card(session, card, following.key)
            else:
                card.status = CardStatus.READY_FOR_REVIEW
                await session.commit()
                await self.broadcast_card(card)

    # ---------- delivery stage jobs ----------

    async def run_stage(self, session: AsyncSession, delivery: Delivery, stage: DeliveryStageData) -> None:
        if stage.status == StageStatus.RUNNING:
            raise ConflictError("Stage agents are already running")
        steps = await project_service.get_steps(session, delivery.project_id, PipelineScope.PHASE, stage.phase)
        if not steps:
            raise ConflictError(f"No agents configured for phase '{stage.phase}'")
        runner = self.connections.pick_runner(delivery.project_id)
        if runner is None:
            raise NoRunnerError("No Local Runner is online for this project")
        job_id = uuid.uuid4()
        phases = await ordered_phases(session, delivery.project_id)
        names = {phase.key: phase.name for phase in phases}
        approved = {
            s.phase: s.content
            for s in delivery.stages
            if s.status == StageStatus.APPROVED and s.phase != stage.phase
        }
        # Keyed by phase name, in the project's order, so agents read "Approved artifact — Estudos Técnicos".
        context = {phase.name: approved[phase.key] for phase in phases if phase.key in approved}
        stage.status = StageStatus.RUNNING
        stage.artifacts = {**stage.artifacts, "job_id": str(job_id), "error": None}
        specs = step_specs(steps)
        runs = self._pending_runs(
            delivery.project_id, job_id, PipelineScope.PHASE, stage.phase, specs, delivery_id=delivery.id
        )
        session.add_all(runs)
        await session.commit()
        await self._broadcast_runs(delivery.project_id, runs)
        runner.active_jobs[job_id] = None
        sent = await self.connections.send_to_runner(
            runner,
            StageDispatch(
                job_id=job_id,
                delivery_id=delivery.id,
                phase=stage.phase,
                phase_name=names.get(stage.phase, stage.phase),
                title=delivery.title,
                objective=delivery.objective,
                context=context,
                steps=specs,
            ),
        )
        if not sent:
            runner.active_jobs.pop(job_id, None)
            await self._close_runs(session, job_id, "Failed to reach runner")
            await self._finish_stage(session, stage, StageStatus.FAILED, None, "Failed to reach runner")
            raise NoRunnerError("Failed to reach the Local Runner")
        await self.connections.broadcast(delivery.project_id, DeliveryEvent(delivery_id=delivery.id, phase=delivery.phase))

    async def _finish_stage(
        self,
        session: AsyncSession,
        stage: DeliveryStageData,
        status: StageStatus,
        output: str | None,
        error: str | None,
    ) -> None:
        artifacts: dict[str, Any] = {**stage.artifacts, "job_id": None, "error": error}
        if output is not None:
            stage.content = output
            if stage.phase == TASK_BREAKDOWN:
                artifacts["tasks"] = list(parse_tasks(output))
        stage.artifacts = artifacts
        stage.status = status
        await session.commit()
        delivery = await session.get(Delivery, stage.delivery_id)
        if delivery is not None:
            await self.connections.broadcast(
                delivery.project_id, DeliveryEvent(delivery_id=delivery.id, phase=delivery.phase)
            )

    async def handle_stage_finished(self, conn: RunnerConnection, msg: StageFinished) -> None:
        if msg.job_id is not None:
            conn.active_jobs.pop(msg.job_id, None)
            await self._close_runs_of_job(conn.project_id, msg.job_id, msg.error or msg.status)
        async with db.session() as session:
            stage = await session.scalar(
                select(DeliveryStageData).where(
                    DeliveryStageData.delivery_id == msg.delivery_id, DeliveryStageData.phase == msg.phase
                )
            )
            if stage is None or stage.status != StageStatus.RUNNING:
                return
            if msg.job_id is not None and stage.artifacts.get("job_id") not in (None, str(msg.job_id)):
                return
            delivery = await session.get(Delivery, stage.delivery_id)
            if delivery is None or delivery.project_id != conn.project_id:
                return
            if msg.status == "success":
                # Output lands as a draft: the developer reviews / edits it and approves explicitly.
                await self._finish_stage(session, stage, StageStatus.DRAFT, msg.output, None)
            else:
                await self._finish_stage(session, stage, StageStatus.FAILED, None, msg.error or msg.status)


    # ---------- discover turns (feature 019) ----------

    async def broadcast_idea(self, project_id: uuid.UUID, idea_id: uuid.UUID) -> None:
        await self.connections.broadcast(project_id, DiscoverUpdatedEvent(idea_id=idea_id))

    async def dispatch_discover_turn(self, session: AsyncSession, idea: DiscoverIdea, turn: DiscoverTurn) -> bool:
        """Sends a committed running turn to the project's runner and broadcasts DISCOVER_UPDATED.

        Without a runner, or when sending fails, the turn is finished as failed (no queue, R7) and
        False is returned; the outcome is committed either way.
        """
        runner = self.connections.pick_runner(idea.project_id)
        project = await session.get(Project, idea.project_id)
        assert project is not None
        trigger = await session.get(DiscoverMessage, turn.trigger_message_id) if turn.trigger_message_id else None
        earlier = [
            m
            for m in await discover_service.list_messages(session, idea.id)
            if trigger is None or m.seq < trigger.seq
        ]
        message = DiscoverDispatch(
            job_id=turn.job_id,
            idea_id=idea.id,
            turn_id=turn.id,
            kind=turn.kind.value,
            project_name=project.name,
            base_branch=project.default_branch,
            session_id=turn.resumed_session_id,
            message=discover_service.turn_content(turn, trigger),
            transcript=render_transcript(earlier),
            step=StepSpec(
                step_index=0,
                agent_id=turn.agent_id or uuid.UUID(int=0),
                chain_previous=False,
                **{k: v for k, v in turn.agent_snapshot.items() if k in StepSpec.model_fields},
            ),
        )
        sent = False
        if runner is not None:
            runner.active_jobs[turn.job_id] = None
            sent = await self.connections.send_to_runner(runner, message)
            if not sent:
                runner.active_jobs.pop(turn.job_id, None)
        if not sent:
            error = "Falha ao contatar o Local Runner" if runner is not None else discover_service.NO_RUNNER
            await self._fail_discover_job(session, turn.job_id, error, broadcast=False)
        await self.broadcast_idea(idea.project_id, idea.id)
        return sent

    async def cancel_discover_job(self, project_id: uuid.UUID, job_id: uuid.UUID) -> None:
        """Asks the runner running `job_id` to stop it (JOB_CANCEL without a card). The turn itself is
        finished by the caller: a late DISCOVER_FINISHED is then ignored as stale (R14)."""
        runner = self.connections.find_job(project_id, job_id)
        if runner is not None:
            runner.active_jobs.pop(job_id, None)
            await self.connections.send_to_runner(runner, JobCancel(task_id=None, job_id=job_id))

    async def _fail_discover_job(
        self, session: AsyncSession, job_id: uuid.UUID, error: str, *, broadcast: bool = True
    ) -> None:
        """Fails the running turn of `job_id`, if any, and commits."""
        turn = await session.scalar(select(DiscoverTurn).where(DiscoverTurn.job_id == job_id))
        if turn is None:
            return
        idea = await discover_service.lock_idea(session, turn.idea_id)
        await session.refresh(turn)
        if turn.status != DiscoverTurnStatus.RUNNING:
            return
        await discover_service.finish_turn(session, idea, turn, DiscoverTurnStatus.FAILED, error=error)
        await session.commit()
        if broadcast:
            await self.broadcast_idea(idea.project_id, idea.id)

    async def handle_discover_finished(self, conn: RunnerConnection, msg: DiscoverFinished) -> None:
        conn.active_jobs.pop(msg.job_id, None)
        async with db.session() as session:
            turn = await session.scalar(select(DiscoverTurn).where(DiscoverTurn.job_id == msg.job_id))
            if turn is None or turn.id != msg.turn_id or turn.idea_id != msg.idea_id:
                logger.info("Ignoring DISCOVER_FINISHED of unknown job %s", msg.job_id)
                return
            idea = await discover_service.lock_idea(session, turn.idea_id)
            if idea.project_id != conn.project_id:
                return
            await session.refresh(turn)
            if turn.status != DiscoverTurnStatus.RUNNING:
                logger.info("Ignoring stale DISCOVER_FINISHED for idea %s", idea.id)
                return
            status = {
                "success": DiscoverTurnStatus.SUCCEEDED,
                "failed": DiscoverTurnStatus.FAILED,
                "cancelled": DiscoverTurnStatus.CANCELLED,
            }[msg.status]
            await discover_service.finish_turn(
                session,
                idea,
                turn,
                status,
                output=msg.output,
                error=msg.error,
                session_id=msg.session_id,
                session_reset=msg.session_reset,
            )
            await usage_service.record_usage_safely(
                session, turn=turn, project_id=idea.project_id, run_status=msg.status, usage=msg.usage
            )
            await session.commit()
        await self.broadcast_idea(idea.project_id, idea.id)

    async def _relay_discover_log(self, conn: RunnerConnection, msg: LogStreamMsg) -> None:
        """Turn activity goes to browsers only (DISCOVER_LOG); it is not stored."""
        assert msg.idea_id is not None
        async with db.session() as session:
            idea = await session.get(DiscoverIdea, msg.idea_id)
            if idea is None or idea.project_id != conn.project_id:
                return
            turn_id = idea.active_turn_id
            if msg.job_id is not None:
                turn_id = await session.scalar(
                    select(DiscoverTurn.id).where(DiscoverTurn.job_id == msg.job_id, DiscoverTurn.idea_id == idea.id)
                )
        await self.connections.broadcast(
            conn.project_id, DiscoverLogEvent(idea_id=msg.idea_id, turn_id=turn_id, chunk=msg.chunk)
        )


async def get_card(session: AsyncSession, card_id: uuid.UUID) -> TaskCard:
    card = await session.get(TaskCard, card_id)
    if card is None:
        raise NotFoundError("Card not found")
    return card


orchestrator = Orchestrator(manager)
