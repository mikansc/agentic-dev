"""AD-135: a machine's liveness (heartbeat) and the end of its session when its token stops being valid."""

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.websockets import WebSocketDisconnect

from app.core.config import get_settings
from app.models import Runner
from app.services.connection_manager import manager
from tests.conftest import make_project, register_runner, run_db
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
    import time

    get_settings().heartbeat_timeout_seconds = 0.6
    project = make_project(client)
    with client.websocket_connect("/ws/runners") as ws:
        runner_id = register_runner(ws, project["runner_token"])["runner_id"]
        deadline = time.monotonic() + 1.5
        while time.monotonic() < deadline:
            ws.send_json({"type": "HEARTBEAT"})
            assert ws.receive_json() == {"type": "HEARTBEAT_ACK"}
            time.sleep(0.1)
        assert _online(runner_id) is True
    wait_for(lambda: _online(runner_id) is False)
