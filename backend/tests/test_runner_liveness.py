"""AD-135: a machine's liveness (heartbeat) and the end of its session when its token stops being valid."""

import time
import uuid
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.websockets import WebSocketDisconnect

from app.core.config import get_settings
from app.core.security import hash_token
from app.models import PersonalAccessToken, Runner
from app.models.mixins import utcnow
from app.schemas.ws_messages import RUNNER_PROTOCOL_VERSION
from app.services.connection_manager import manager
from tests.conftest import issue_token, make_project, register_runner, run_db
from tests.test_websocket_protocol import wait_for


def _online(runner_id: str) -> bool:
    async def work(session: AsyncSession) -> bool:
        runner = await session.get(Runner, uuid.UUID(runner_id))
        assert runner is not None
        return runner.online

    return run_db(work)


def test_silent_runner_goes_offline_and_comes_back_online(client: TestClient) -> None:
    get_settings().heartbeat_timeout_seconds = 0.5
    project = make_project(client)
    with client.websocket_connect(f"/ws/clients?project_id={project['id']}") as browser:
        assert browser.receive_json()["online"] is False
        with client.websocket_connect("/ws/runners") as ws:
            runner_id = register_runner(ws, project["runner_token"])["runner_id"]
            assert browser.receive_json()["online"] is True
            assert _online(runner_id) is True
            # No message for longer than the timeout: the cloud closes the session.
            with pytest.raises(WebSocketDisconnect) as closed:
                ws.receive_json()
            assert closed.value.code == 1001
            status = browser.receive_json()
            assert (status["type"], status["online"], status["runners"]) == ("RUNNER_STATUS", False, [])
            assert _online(runner_id) is False
            assert manager.get_runner(uuid.UUID(runner_id)) is None

        get_settings().heartbeat_timeout_seconds = 30.0
        with client.websocket_connect("/ws/runners") as ws:
            assert register_runner(ws, project["runner_token"])["runner_id"] == runner_id
            assert browser.receive_json()["online"] is True
            assert _online(runner_id) is True


def test_heartbeats_keep_the_runner_online(client: TestClient) -> None:
    project = make_project(client)
    with client.websocket_connect("/ws/runners") as ws:
        runner_id = register_runner(ws, project["runner_token"])["runner_id"]
        conn = manager.get_runner(uuid.UUID(runner_id))
        assert conn is not None
        for _ in range(3):
            # The assertion is on the liveness the heartbeat refreshes, not on the monitor's tick: under
            # load the tick can run between two messages and drop a session even when the protocol is right.
            # The session stays well inside the fixture's 30 s timeout, so the monitor never sees it stale.
            before = conn.last_seen
            time.sleep(0.02)
            ws.send_json({"type": "HEARTBEAT"})
            assert ws.receive_json() == {"type": "HEARTBEAT_ACK"}
            assert conn.last_seen > before
        assert _online(runner_id) is True
    wait_for(lambda: _online(runner_id) is False)


def _token_id(token: str) -> uuid.UUID:
    async def work(session: AsyncSession) -> uuid.UUID:
        found = await session.scalar(
            select(PersonalAccessToken.id).where(PersonalAccessToken.token_hash == hash_token(token))
        )
        assert found is not None
        return found

    return run_db(work)


def _refused(client: TestClient, token: str) -> None:
    with client.websocket_connect("/ws/runners") as ws:
        ws.send_json({"type": "RUNNER_REGISTER", "token": token, "runner_name": "laptop", "protocol_version": RUNNER_PROTOCOL_VERSION})
        assert ws.receive_json() == {"type": "ERROR", "detail": "Invalid runner token"}
        with pytest.raises(WebSocketDisconnect) as closed:
            ws.receive_json()
        assert closed.value.code == 1008


def test_revoking_the_token_closes_the_live_session(client: TestClient) -> None:
    project = make_project(client)
    token = project["runner_token"]
    with client.websocket_connect("/ws/runners") as ws:
        runner_id = register_runner(ws, token)["runner_id"]
        assert client.delete(f"/api/v1/tokens/{_token_id(token)}").status_code == 204
        with pytest.raises(WebSocketDisconnect) as closed:
            ws.receive_json()
        assert (closed.value.code, closed.value.reason) == (1008, "Token revogado")
    wait_for(lambda: _online(runner_id) is False)
    assert manager.get_runner(uuid.UUID(runner_id)) is None
    # The runner's next attempt with the same token is refused (and it stops its reconnect loop).
    _refused(client, token)


def test_revoking_another_token_keeps_the_session(client: TestClient) -> None:
    project = make_project(client)
    other = issue_token(client, scope="write")
    with client.websocket_connect("/ws/runners") as ws:
        register_runner(ws, project["runner_token"])
        assert client.delete(f"/api/v1/tokens/{other['id']}").status_code == 204
        ws.send_json({"type": "HEARTBEAT"})
        assert ws.receive_json() == {"type": "HEARTBEAT_ACK"}


def test_expired_token_closes_the_live_session(client: TestClient) -> None:
    project = make_project(client)
    token = project["runner_token"]
    with client.websocket_connect("/ws/runners") as ws:
        runner_id = register_runner(ws, token)["runner_id"]
        token_id = _token_id(token)

        async def expire(session: AsyncSession) -> None:
            row = await session.get(PersonalAccessToken, token_id)
            assert row is not None
            row.expires_at = utcnow() - timedelta(seconds=1)
            await session.commit()

        run_db(expire)
        # The heartbeat monitor checks the live tokens on every tick (0.2 s in tests).
        with pytest.raises(WebSocketDisconnect) as closed:
            ws.receive_json()
        assert (closed.value.code, closed.value.reason) == (1008, "Token revogado")
    wait_for(lambda: _online(runner_id) is False)
    _refused(client, token)
