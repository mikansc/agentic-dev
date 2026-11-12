"""Reverse-connection hub.

/ws/runners — Local Runners connect OUTBOUND here; the first message must be RUNNER_REGISTER
              with a runner-scoped personal access token (AD-134). Any later message
              (HEARTBEAT included) refreshes liveness.
/ws/clients — browsers subscribe to one project's real-time events.
"""

import asyncio
import json
import logging
import uuid
from dataclasses import dataclass

from fastapi import APIRouter, WebSocket, WebSocketDisconnect, status
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.database import db
from app.models import Runner
from app.models.mixins import utcnow
from app.schemas.ws_messages import (
    RUNNER_PROTOCOL_VERSION,
    AgentRunFinished,
    AgentRunStarted,
    DiscoverFinished,
    EpicFinished,
    ErrorMsg,
    Heartbeat,
    JobFinished,
    JobStarted,
    LogStreamMsg,
    RunnerRegister,
    RunnerRegistered,
    runner_message_adapter,
)
from app.services import projects as project_service
from app.services.connection_manager import RunnerConnection, manager
from app.services.orchestrator import orchestrator

logger = logging.getLogger(__name__)
router = APIRouter()

REGISTER_TIMEOUT_SECONDS = 10.0
# Close code for runners whose protocol is too old (mirrors HTTP 426 Upgrade Required).
WS_RUNNER_OUTDATED = 4426
# v7 runners authenticate with a project token, which no longer exists (D3, D5).
RUNNER_OUTDATED_DETAIL = (
    "Runner desatualizado: atualize o agentic-runner e execute `agentic-runner setup` "
    "para configurá-lo com um token de usuário"
)
# Tests resolve tokens with this prefix through a seam; production never accepts them.
TEST_RUNNER_TOKEN_PREFIX = "test-"


@dataclass(frozen=True)
class RunnerAuth:
    """Who a runner token belongs to, plus the project it serves during the v7 transition (AD-135)."""

    project_id: uuid.UUID
    owner_id: uuid.UUID
    token_id: uuid.UUID


async def authenticate_runner_token(session: AsyncSession, raw: str) -> RunnerAuth | None:
    """Authenticates a runner-scoped personal access token.

    The real flow (AD-135) is out of scope for this card, so production fails closed here. Tests
    replace this function through the `runner_auth_seam` fixture.
    """
    return None


async def _authenticate(websocket: WebSocket) -> tuple[RunnerConnection, int] | None:
    """Validates RUNNER_REGISTER; returns the connection and the runner's `max_parallel`."""
    try:
        raw = await asyncio.wait_for(websocket.receive_text(), REGISTER_TIMEOUT_SECONDS)
        msg = runner_message_adapter.validate_json(raw)
    except (TimeoutError, ValidationError):
        msg = None
    if not isinstance(msg, RunnerRegister):
        await websocket.send_json(ErrorMsg(detail="First message must be RUNNER_REGISTER").model_dump(mode="json"))
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return None
    if msg.protocol_version < RUNNER_PROTOCOL_VERSION:
        await websocket.send_json(ErrorMsg(detail=RUNNER_OUTDATED_DETAIL).model_dump(mode="json"))
        await websocket.close(code=WS_RUNNER_OUTDATED)
        return None

    async with db.session() as session:
        auth = await authenticate_runner_token(session, msg.token)
        if auth is None:
            await websocket.send_json(ErrorMsg(detail="Invalid runner token").model_dump(mode="json"))
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
            return None
        runner = await session.scalar(select(Runner).where(Runner.token_id == auth.token_id))
        if runner is None:
            runner = Runner(owner_id=auth.owner_id, token_id=auth.token_id, name=msg.runner_name)
            session.add(runner)
        runner.name = msg.runner_name
        runner.system_info = msg.system_info
        runner.online = True
        runner.last_seen_at = utcnow()
        await session.commit()
        conn = RunnerConnection(
            socket=websocket,
            runner_id=runner.id,
            owner_id=runner.owner_id,
            token_id=runner.token_id,
            name=runner.name,
            projects=frozenset({auth.project_id}),
        )
        return conn, runner.max_parallel


async def disconnect_runner(conn: RunnerConnection) -> None:
    if not await manager.remove_runner(conn):
        return
    async with db.session() as session:
        runner = await session.get(Runner, conn.runner_id)
        if runner is not None:
            runner.online = False
            runner.last_seen_at = utcnow()
            await session.commit()
    await orchestrator.on_runner_lost(conn)


@router.websocket("/ws/runners")
async def runners_endpoint(websocket: WebSocket) -> None:
    await websocket.accept()
    registered = await _authenticate(websocket)
    if registered is None:
        return
    conn, max_parallel = registered
    settings = get_settings()
    replaced = await manager.add_runner(conn)
    if replaced is not None:
        # The same machine reconnected before its old socket was seen dead: that session's jobs are lost.
        await orchestrator.on_runner_lost(replaced)
        await _close_quietly(replaced, status.WS_1001_GOING_AWAY)
    await websocket.send_json(
        RunnerRegistered(
            runner_id=conn.runner_id,
            heartbeat_interval_seconds=max(1.0, settings.heartbeat_timeout_seconds / 3),
            max_parallel=max_parallel,
        ).model_dump(mode="json")
    )
    logger.info("Runner %s online serving %d project(s)", conn.name, len(conn.projects))
    # Worktrees of cards and epics gone while the runner was offline (research R2), then the queues.
    await orchestrator.send_worktree_sync(conn)
    for project_id in sorted(conn.projects):
        await orchestrator.on_runner_online(project_id)
    try:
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
                case RunnerRegister():
                    await websocket.send_json(ErrorMsg(detail="Already registered").model_dump(mode="json"))
    except WebSocketDisconnect:
        pass
    finally:
        # Shielded so a cancelled handler (server shutdown, abrupt close) still releases the jobs.
        await asyncio.shield(disconnect_runner(conn))


async def heartbeat_monitor() -> None:
    """Drops runners silent for longer than the heartbeat timeout (default 30s)."""
    settings = get_settings()
    while True:
        await asyncio.sleep(settings.heartbeat_check_interval_seconds)
        for conn in manager.stale_runners(settings.heartbeat_timeout_seconds):
            logger.warning("Runner %s missed heartbeats; marking disconnected", conn.name)
            await disconnect_runner(conn)
            await _close_quietly(conn, status.WS_1001_GOING_AWAY)


async def _close_quietly(conn: RunnerConnection, code: int, reason: str | None = None) -> None:
    try:
        await conn.socket.close(code=code, reason=reason)
    except Exception:  # noqa: BLE001 - the socket may already be gone
        pass


@router.websocket("/ws/clients")
async def clients_endpoint(websocket: WebSocket, project_id: uuid.UUID) -> None:
    await websocket.accept()
    async with db.session() as session:
        try:
            await project_service.get_project(session, project_id)
        except Exception:  # noqa: BLE001
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
            return
    await manager.add_client(project_id, websocket)
    runners = manager.runners_for(project_id)
    await websocket.send_json(
        {"type": "RUNNER_STATUS", "project_id": str(project_id), "online": bool(runners), "runners": [r.name for r in runners]}
    )
    try:
        while True:
            # Clients only listen; incoming text is treated as keepalive pings.
            text = await websocket.receive_text()
            if text == "ping" or json.loads(text or "{}").get("type") == "PING":
                await websocket.send_json({"type": "PONG"})
    except (WebSocketDisconnect, json.JSONDecodeError, AttributeError):
        pass
    finally:
        await manager.remove_client(project_id, websocket)
