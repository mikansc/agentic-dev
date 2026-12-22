"""Reverse-connection hub.

/ws/runners — Local Runners connect OUTBOUND here, one session per machine (protocol v9, D5); the first
              message must be RUNNER_REGISTER with the owner's runner-scoped personal access token (D3).
              Any later message (HEARTBEAT included) refreshes liveness.
/ws/clients — signed-in browsers subscribe to one project's real-time events, or to their own runner status.
"""

import asyncio
import json
import logging
import uuid

from fastapi import APIRouter, WebSocket, WebSocketDisconnect, status
from pydantic import ValidationError
from sqlalchemy import select
from starlette.websockets import WebSocketDisconnected

from app.core.config import get_settings
from app.core.current_user import CurrentUser
from app.core.database import db
from app.models import CloneRequest, CloneStatus, ProjectRepository
from app.models.enums import ACTIVE_CLONE_STATUSES
from app.schemas.ws_messages import (
    MIN_RUNNER_PROTOCOL_VERSION,
    AgentRunFinished,
    AgentRunStarted,
    CloneDeleteResult,
    CloneMissing,
    CloneProgress,
    CloneResult,
    DiscoverFinished,
    EpicFinished,
    ErrorMsg,
    Heartbeat,
    JobFinished,
    JobStarted,
    LogStreamMsg,
    RunnerDraining,
    RunnerRegister,
    RunnerRegistered,
    RunnerRepos,
    RepoStats,
    runner_message_adapter,
)
from app.services import clones as clone_service
from app.services import personal_tokens
from app.services import projects as project_service
from app.services import runners as runner_service
from app.services.connection_manager import JOB_CLAIM_PROTOCOL_VERSION, RunnerConnection, manager
from app.services.orchestrator import orchestrator

logger = logging.getLogger(__name__)
router = APIRouter()

REGISTER_TIMEOUT_SECONDS = 10.0
# Close code for runners whose protocol is too old (mirrors HTTP 426 Upgrade Required).
WS_RUNNER_OUTDATED = 4426
# v8 runners would ignore CLONE_REQUEST (epic 3a00a718, D5); v7 ones still hold a project token (D3).
RUNNER_OUTDATED_DETAIL = (
    f"Runner desatualizado: o servidor exige o protocolo {MIN_RUNNER_PROTOCOL_VERSION}. Atualize o agentic-runner "
    "e execute `agentic-runner setup` para configurá-lo com um token de usuário"
)
async def _refuse(websocket: WebSocket, detail: str, code: int = status.WS_1008_POLICY_VIOLATION) -> None:
    await websocket.send_json(ErrorMsg(detail=detail).model_dump(mode="json"))
    await websocket.close(code=code)


async def _authenticate(websocket: WebSocket) -> tuple[RunnerConnection, int] | None:
    """Validates RUNNER_REGISTER; returns the connection and the machine's `max_parallel`.

    Only runner-scoped tokens connect (D3). The protocol is checked first, before any row changes, so a v7
    runner (still holding a project token) gets the upgrade hint rather than a token error (D5)."""
    try:
        raw = await asyncio.wait_for(websocket.receive_text(), REGISTER_TIMEOUT_SECONDS)
        msg = runner_message_adapter.validate_json(raw)
    except (TimeoutError, ValidationError):
        msg = None
    if not isinstance(msg, RunnerRegister):
        await _refuse(websocket, "First message must be RUNNER_REGISTER")
        return None
    if msg.protocol_version < MIN_RUNNER_PROTOCOL_VERSION:
        logger.info("Refusing runner %s on protocol %d", msg.runner_name, msg.protocol_version)
        await _refuse(websocket, RUNNER_OUTDATED_DETAIL, WS_RUNNER_OUTDATED)
        return None

    async with db.session() as session:
        auth = await runner_service.authenticate(session, msg.token)
        if auth is None:
            await _refuse(websocket, "Invalid runner token")
            return None
        repositories, projects = await runner_service.served_repositories(session, msg.repos)
        harnesses = runner_service.normalize_harnesses(msg.harnesses, protocol_version=msg.protocol_version)
        runner = await runner_service.register(session, auth, msg, projects, harnesses)
        # A machine that reconnects with the clone in place clears a warning left by an older session (D6).
        await clone_service.clear_external_removals(session, runner.id, repositories)
        conn = RunnerConnection(
            socket=websocket,
            runner_id=runner.id,
            owner_id=runner.owner_id,
            token_id=runner.token_id,
            name=runner.name,
            projects=projects,
            repositories=repositories,
            harnesses=frozenset(harnesses),
            protocol_version=msg.protocol_version,
            max_parallel=runner.max_parallel,
            session_id=msg.session_id,
            # v15 (runner disconnections): card jobs the runner still has in flight; adopted below so a
            # short disconnect or a backend restart does not fail the card. A v14 runner's `active_jobs`
            # is ignored: only v15 defines the claim handshake, so an older client cannot adopt jobs.
            claimed_jobs=list(msg.active_jobs) if msg.protocol_version >= JOB_CLAIM_PROTOCOL_VERSION else [],
        )
        return conn, runner.max_parallel


async def disconnect_runner(conn: RunnerConnection) -> None:
    if not await manager.remove_runner(conn):
        return
    async with db.session() as session:
        await runner_service.mark_offline(session, conn.runner_id)
    await orchestrator.on_runner_lost(conn)


async def update_repos(conn: RunnerConnection, msg: RunnerRepos) -> None:
    """RUNNER_REPOS (D17): a clone appeared or went away under the root folder (and/or harnesses on rescan)."""
    normalized_harnesses: list[str] | None = None
    if msg.harnesses is not None:
        normalized_harnesses = runner_service.normalize_harnesses(
            msg.harnesses, protocol_version=conn.protocol_version
        )
    async with db.session() as session:
        repositories, projects = await runner_service.served_repositories(session, msg.repos)
        added, removed = projects - conn.projects, conn.projects - projects
        added_repos, removed_repos = repositories - conn.repositories, conn.repositories - repositories
        await runner_service.set_repos(
            session,
            conn.runner_id,
            msg.repos,
            projects,
            harnesses=normalized_harnesses,
            repositories=repositories,
        )
        # A repository that vanished from the root folder without a manual deletion is an external removal (D6).
        externally_removed: list[tuple[uuid.UUID, uuid.UUID]] = []
        for repo_id in sorted(removed_repos):
            stat = await clone_service.mark_removed_externally(
                session, conn.runner_id, repo_id, "missing", overwrite_reason=False
            )
            if stat is not None:
                link = await session.get(ProjectRepository, repo_id)
                if link is not None:
                    externally_removed.append((link.project_id, repo_id))
        # A clone that reappeared (new clone, a clone made by hand, rescan) clears its warning (D6).
        await clone_service.clear_external_removals(session, conn.runner_id, added_repos)
        # Items wait for a specific repository (R1): a new clone of a project the machine already served
        # can still be the one they wait for.
        projects_with_new_clones = (
            frozenset(
                await session.scalars(
                    select(ProjectRepository.project_id).where(ProjectRepository.id.in_(added_repos))
                )
            )
            if added_repos
            else frozenset()
        )
    conn.projects = projects
    conn.repositories = repositories
    harnesses_changed = False
    if normalized_harnesses is not None:
        new_harnesses = frozenset(normalized_harnesses)
        harnesses_changed = new_harnesses != conn.harnesses
        conn.harnesses = new_harnesses
    for project_id, repo_id in externally_removed:
        await clone_service.notify_state(conn.owner_id, project_id, conn.runner_id, repository_id=repo_id)
    await orchestrator.send_worktree_sync(conn, added)
    if added or removed or harnesses_changed:
        await orchestrator.notify_runner_status(conn.owner_id, added | removed)
    if added_repos or harnesses_changed:
        for repo_id in sorted(added_repos):
            await settle_found_clone(conn, repo_id)
        for project_id in sorted(added | projects_with_new_clones):
            await orchestrator.requeue_waiting_clone(conn.owner_id, project_id)
            await orchestrator.resume_waiting_discover_turns(conn.owner_id, project_id)
        await orchestrator.drain_queue(conn.owner_id)


async def settle_found_clone(conn: RunnerConnection, repository_id: uuid.UUID) -> None:
    """A clone the machine reported while the owner's request waited for the confirmation, e.g. made by hand."""
    async with db.session() as session:
        settled = await clone_service.settle_found(session, conn.owner_id, repository_id, conn.runner_id)
        if settled is None:
            return
        request, preselected = settled
        batch_still_waiting = False
        if request.batch_id is not None:
            pending = await session.scalar(
                select(CloneRequest.id).where(
                    CloneRequest.batch_id == request.batch_id,
                    CloneRequest.status.in_(ACTIVE_CLONE_STATUSES),
                )
            )
            batch_still_waiting = pending is not None
    await clone_service.notify_request(conn.owner_id, request.id)
    await clone_service.notify_state(conn.owner_id, request.project_id, conn.runner_id, repository_id=repository_id)
    if preselected != conn.runner_id:
        await clone_service.notify_state(conn.owner_id, request.project_id, preselected, repository_id=repository_id)
    if not batch_still_waiting:
        await orchestrator.resume_waiting_clone(conn.owner_id, request.project_id)


async def clone_progress(conn: RunnerConnection, msg: CloneProgress) -> None:
    """CLONE_PROGRESS (RF-14): written at most once per second per request, plus each phase change."""
    async with db.session() as session:
        request = await clone_service.record_progress(session, msg.request_id, conn.runner_id, msg.phase, msg.percent)
    if request is not None:
        logger.info(
            "Clone %s of repository %s on runner %s: %s %s%%",
            msg.request_id, msg.resolved_repository_id, conn.name, msg.phase, msg.percent,
        )
        # Only what was written goes to the browsers: the same rate limit (D11).
        await clone_service.notify_state(
            conn.owner_id, request.project_id, conn.runner_id, repository_id=request.repository_id
        )


async def clone_result(conn: RunnerConnection, msg: CloneResult) -> None:
    """CLONE_RESULT: ends the request; resumes waiting items when single or when entire batch succeeded."""
    async with db.session() as session:
        request = await clone_service.finish(
            session,
            msg.request_id,
            conn.runner_id,
            succeeded=msg.status == "success",
            category=msg.category,
            message=msg.message,
        )
        batch_still_waiting = False
        repo_label: str | None = None
        if request is not None:
            link = await session.get(ProjectRepository, request.repository_id)
            repo_label = link.label if link is not None else None
            if request.status == CloneStatus.SUCCEEDED and request.batch_id is not None:
                pending = await session.scalar(
                    select(CloneRequest.id).where(
                        CloneRequest.batch_id == request.batch_id,
                        CloneRequest.status.in_(ACTIVE_CLONE_STATUSES),
                    )
                )
                batch_still_waiting = pending is not None
    logger.info(
        "Clone %s of repository %s on runner %s: %s%s%s",
        msg.request_id,
        request.repository_id if request is not None else msg.resolved_repository_id,
        conn.name,
        msg.status,
        "" if msg.cloned or msg.status != "success" else " (already cloned)",
        "" if request is not None else " (unknown or already ended)",
    )
    if request is None:
        return
    await clone_service.notify_state(
        conn.owner_id, request.project_id, conn.runner_id, repository_id=request.repository_id
    )
    await clone_service.notify_request(conn.owner_id, request.id)
    if request.status == CloneStatus.SUCCEEDED:
        if not batch_still_waiting:
            await orchestrator.resume_waiting_clone(conn.owner_id, request.project_id)
    else:
        await orchestrator.fail_waiting_clone(
            conn.owner_id,
            request.project_id,
            clone_service.failure_error(request, repo_label),
            repository_ids=[request.repository_id],
            batch=request.batch_id is not None,
        )


async def clone_missing(conn: RunnerConnection, msg: CloneMissing) -> None:
    """CLONE_MISSING (v11/v16, D1, D6): the clone is gone or unusable, with the reason the RUNNER_REPOS sent first
    could not carry. Persists the warning, drops the repository from this session's served set."""
    repo_id = msg.resolved_repository_id
    async with db.session() as session:
        stat = await clone_service.mark_removed_externally(session, conn.runner_id, repo_id, msg.reason)
        link = await session.get(ProjectRepository, repo_id) if stat is not None else None
        remaining = (
            await session.scalar(
                select(ProjectRepository.id).where(
                    ProjectRepository.project_id == link.project_id,
                    ProjectRepository.id.in_(conn.repositories - {repo_id}),
                    ProjectRepository.unlinked_at.is_(None),
                )
            )
            if link is not None and (conn.repositories - {repo_id})
            else None
        )
    conn.repositories = conn.repositories - {repo_id}
    if link is not None and remaining is None:
        conn.projects = conn.projects - {link.project_id}
    if stat is None or link is None:
        return
    await clone_service.notify_state(conn.owner_id, link.project_id, conn.runner_id, repository_id=repo_id)
    await orchestrator.notify_runner_status(conn.owner_id, {link.project_id})


async def repo_stats(conn: RunnerConnection, msg: RepoStats) -> None:
    """REPO_STATS (D13): the machine's last measured size of the repository's clone, its worktrees and its
    checkout (RF-29)."""
    repo_id = msg.resolved_repository_id
    async with db.session() as session:
        stat = await clone_service.record_stats(
            session,
            conn.runner_id,
            repo_id,
            msg.size_bytes,
            msg.measured_at,
            msg.dirty,
            msg.branch,
            msg.worktrees_size_bytes,
            msg.path,
        )
        link = await session.get(ProjectRepository, repo_id) if stat is not None else None
    if stat is not None and link is not None:
        await clone_service.notify_state(conn.owner_id, link.project_id, conn.runner_id, repository_id=repo_id)


@router.websocket("/ws/runners")
async def runners_endpoint(websocket: WebSocket) -> None:
    await websocket.accept()
    registered = await _authenticate(websocket)
    if registered is None:
        return
    conn, max_parallel = registered
    settings = get_settings()
    replaced = await manager.add_runner(conn)
    # From here on the session is indexed: any exit (even a cancel mid-registration) marks it offline.
    try:
        # RUNNER_REGISTERED goes first: the runner reads exactly one frame to accept the registration, so a
        # JOB_CANCEL sent by `adopt_jobs` before it would look like an authentication failure (R10). The
        # adoption and expiration still finish before `on_runner_online` drains the queue.
        await websocket.send_json(
            RunnerRegistered(
                runner_id=conn.runner_id,
                heartbeat_interval_seconds=max(1.0, settings.heartbeat_timeout_seconds / 3),
                max_parallel=max_parallel,
            ).model_dump(mode="json")
        )
        if replaced is not None:
            # The same machine reconnected before its old socket was seen dead: its claimed jobs (v15) move
            # to the new session; the rest of that session's jobs are lost.
            # The queue waits for `on_runner_online` below before it is drained (D24).
            await orchestrator.adopt_jobs(conn, replaced)
            await orchestrator.on_runner_lost(replaced, release_queue=False)
            await _close_quietly(replaced, status.WS_1001_GOING_AWAY)
        else:
            # v15: a session's jobs that were waiting for the reconnect grace come back to this session.
            await orchestrator.adopt_jobs(conn)
        # This machine is online and did not claim these jobs: no need to wait for the rest of the grace.
        await orchestrator.expire_lost_jobs(conn.runner_id, owner_id=conn.owner_id)
        logger.info("Runner %s online serving %d project(s)", conn.name, len(conn.projects))
        # Worktrees of cards and epics gone while the runner was offline (research R2), then the queues.
        await orchestrator.send_worktree_sync(conn)
        await orchestrator.on_runner_online(conn)
        while True:
            raw = await websocket.receive_text()
            conn.touch()
            try:
                msg = runner_message_adapter.validate_json(raw)
            except ValidationError as exc:
                await websocket.send_json(ErrorMsg(detail=f"Invalid message: {exc.errors()[:1]}").model_dump(mode="json"))
                continue
            match msg:
                case Heartbeat():
                    await websocket.send_json({"type": "HEARTBEAT_ACK"})
                case LogStreamMsg():
                    # Card logs, epic job logs, or discover activity (`idea_id`) relayed as DISCOVER_LOG.
                    await orchestrator.handle_log(conn, msg)
                case JobFinished():
                    # Shielded: a job that finished frees a slot, and the queue drain that follows must
                    # not be cut short by the runner closing the connection (feature 028).
                    await asyncio.shield(orchestrator.handle_job_finished(conn, msg))
                case EpicFinished():
                    await asyncio.shield(orchestrator.handle_epic_finished(conn, msg))
                case DiscoverFinished():
                    await orchestrator.handle_discover_finished(conn, msg)
                case AgentRunStarted():
                    await orchestrator.handle_agent_run_started(conn, msg)
                case AgentRunFinished():
                    await orchestrator.handle_agent_run_finished(conn, msg)
                case JobStarted():
                    pass
                case RunnerRepos():
                    await update_repos(conn, msg)
                case CloneProgress():
                    await clone_progress(conn, msg)
                case CloneResult():
                    await clone_result(conn, msg)
                case RepoStats():
                    await repo_stats(conn, msg)
                case CloneDeleteResult():
                    # v11 (epic 2866c246, D1): the correlated answer to a CLONE_DELETE. A result nobody waits
                    # for (already timed out, unknown id, from another machine, or a project_id diverging
                    # from the reservation) is dropped without failing the session.
                    if not manager.resolve_clone_delete(conn, msg):
                        logger.warning(
                            "Discarding CLONE_DELETE_RESULT %s for repository %s: unknown/timed-out request, "
                            "another machine, or repository diverging from the reservation",
                            msg.request_id,
                            msg.resolved_repository_id,
                        )
                case CloneMissing():
                    # v11 (D1, D6): RUNNER_REPOS already left the project out of the served set; this refines
                    # the reason and leaves the warning the project settings show.
                    await clone_missing(conn, msg)
                case RunnerDraining():
                    # `agentic-runner stop` waits for the running jobs: new ones go elsewhere or stay queued (D9).
                    conn.draining = True
                    logger.info("Runner %s draining: %d job(s) still running", conn.name, len(conn.active_jobs))
                case RunnerRegister():
                    await websocket.send_json(ErrorMsg(detail="Already registered").model_dump(mode="json"))
    except (WebSocketDisconnect, WebSocketDisconnected) as exc:
        # WebSocketDisconnected: the cloud closed this socket itself (session replaced, token revoked).
        # The close code is the first clue of the cause: 1000/1001 right after a deploy is a restart, 1006
        # after a long silence is an asleep machine or a lost network (see the runner disconnections runbook).
        logger.warning(
            "Runner %s disconnected: code=%s reason=%r active_jobs=%d %s",
            conn.name,
            getattr(exc, "code", None),
            getattr(exc, "reason", None),
            len(conn.active_jobs),
            ", ".join(str(job_id) for job_id in conn.active_jobs) or "none",
        )
    finally:
        # Shielded so a cancelled handler (server shutdown, abrupt close) still releases the jobs.
        await asyncio.shield(disconnect_runner(conn))


async def heartbeat_monitor() -> None:
    """Drops machines silent for longer than the heartbeat timeout (default 30s): the `runners` row goes
    offline and the browsers of the projects it served get RUNNER_STATUS. Registering again marks it online.
    Each tick also closes the sessions whose token expired (D3)."""
    settings = get_settings()
    while True:
        await asyncio.sleep(settings.heartbeat_check_interval_seconds)
        for conn in manager.stale_runners(settings.heartbeat_timeout_seconds):
            logger.warning(
                "Runner %s missed heartbeats; marking disconnected (active_jobs=%d %s)",
                conn.name,
                len(conn.active_jobs),
                ", ".join(str(job_id) for job_id in conn.active_jobs) or "none",
            )
            try:
                await disconnect_runner(conn)
            except Exception:  # noqa: BLE001 - one failing machine must not stop the monitor
                logger.exception("Failed to mark runner %s offline", conn.name)
            await _close_quietly(conn, status.WS_1001_GOING_AWAY)
        try:
            async with db.session() as session:
                await personal_tokens.disconnect_invalid_runner_tokens(session)
        except Exception:  # noqa: BLE001 - retried on the next tick
            logger.exception("Failed to check the tokens of connected runners")
        try:
            # Card jobs whose reconnect grace ended without a claim fail as runner_disconnected (v15).
            await orchestrator.expire_lost_jobs()
        except Exception:  # noqa: BLE001 - retried on the next tick
            logger.exception("Failed to expire card jobs past the reconnect grace")


async def _close_quietly(conn: RunnerConnection, code: int, reason: str | None = None) -> None:
    try:
        await conn.socket.close(code=code, reason=reason)
    except Exception:  # noqa: BLE001 - the socket may already be gone
        pass


@router.websocket("/ws/clients")
async def clients_endpoint(websocket: WebSocket, project_id: uuid.UUID | None = None) -> None:
    """A signed-in browser: one project's events, or, without `project_id`, only the user's own (the
    /runner page, D12). RUNNER_STATUS only ever reports the user's own machines (D8)."""
    # AuthMiddleware already refuses a socket without a session; this guards against a route left open.
    user = getattr(websocket.state, "user", None)
    if not isinstance(user, CurrentUser):
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return
    await websocket.accept()
    if project_id is not None:
        async with db.session() as session:
            try:
                await project_service.get_project(session, project_id)
            except Exception:  # noqa: BLE001
                await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
                return
    await manager.add_client(user.id, project_id, websocket)
    try:
        await websocket.send_json(manager.runner_status(user.id, project_id).model_dump(mode="json"))
        while True:
            # Clients only listen; incoming text is treated as keepalive pings.
            text = await websocket.receive_text()
            if text == "ping" or json.loads(text or "{}").get("type") == "PING":
                await websocket.send_json({"type": "PONG"})
    except (WebSocketDisconnect, json.JSONDecodeError, AttributeError):
        pass
    finally:
        await manager.remove_client(websocket)
