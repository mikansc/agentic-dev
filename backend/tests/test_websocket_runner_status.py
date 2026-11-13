"""AD-140: the browser socket knows its user, and RUNNER_STATUS only reaches the machine's owner (D7, D8)."""

import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.services.connection_manager import ConnectionManager, RunnerConnection
from tests.conftest import make_project, runner_online

STATUS_OFFLINE = {"type": "RUNNER_STATUS", "project_id": None, "online": False, "runners": []}


def _pong(ws: Any) -> None:
    """Round-trips a ping: anything sent to the socket before the PONG would be received first."""
    ws.send_text("ping")
    assert ws.receive_json() == {"type": "PONG"}


def test_a_socket_without_a_session_is_refused(anonymous_client: TestClient) -> None:
    with pytest.raises(WebSocketDisconnect) as refused:
        with anonymous_client.websocket_connect("/ws/clients"):
            pass
    assert refused.value.code == 1008


def test_without_a_project_the_socket_follows_the_users_machines(client: TestClient) -> None:
    project = make_project(client)
    with client.websocket_connect("/ws/clients") as browser:
        assert browser.receive_json() == STATUS_OFFLINE
        with runner_online(client, project, "laptop"):
            assert browser.receive_json() == {
                "type": "RUNNER_STATUS",
                "project_id": None,
                "online": True,
                "runners": ["laptop"],
            }
        assert browser.receive_json() == STATUS_OFFLINE


def test_an_unknown_project_is_refused(client: TestClient) -> None:
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(f"/ws/clients?project_id={uuid.uuid4()}") as ws:
            ws.receive_json()


def test_another_user_never_hears_of_the_machine(client: TestClient, login_as: Any) -> None:
    project = make_project(client)
    other, _ = login_as()
    with (
        other.websocket_connect("/ws/clients") as mine_only,
        other.websocket_connect(f"/ws/clients?project_id={project['id']}") as same_project,
        client.websocket_connect("/ws/clients") as owner,
    ):
        assert mine_only.receive_json() == STATUS_OFFLINE
        assert same_project.receive_json()["online"] is False
        assert owner.receive_json() == STATUS_OFFLINE
        with runner_online(client, project, "laptop"):
            assert owner.receive_json()["runners"] == ["laptop"]
            _pong(mine_only)
            _pong(same_project)
            # Even connecting while it is online, the other user sees no machine on the shared project.
            with other.websocket_connect(f"/ws/clients?project_id={project['id']}") as late:
                assert late.receive_json() == {
                    "type": "RUNNER_STATUS",
                    "project_id": project["id"],
                    "online": False,
                    "runners": [],
                }
        assert owner.receive_json()["online"] is False
        _pong(mine_only)
        _pong(same_project)


def test_changing_the_limit_notifies_the_owners_sockets(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as ws, client.websocket_connect("/ws/clients") as browser:
        assert browser.receive_json()["online"] is True
        [runner] = client.get("/api/v1/runners/me").json()["runners"]
        assert client.patch(f"/api/v1/runners/{runner['id']}", json={"max_parallel": 3}).status_code == 200
        assert browser.receive_json()["type"] == "RUNNER_STATUS"
        ws.send_json({"type": "HEARTBEAT"})


class _Socket:
    def __init__(self) -> None:
        self.sent: list[Any] = []

    async def send_json(self, data: Any) -> None:
        self.sent.append(data)

    async def close(self, code: int = 1000, reason: str | None = None) -> None:
        pass


async def test_the_manager_sends_runner_status_to_the_owners_sockets_only() -> None:
    manager = ConnectionManager()
    owner, colleague, project = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    owner_board, owner_page, colleague_board = _Socket(), _Socket(), _Socket()
    await manager.add_client(owner, project, owner_board)
    await manager.add_client(owner, None, owner_page)
    await manager.add_client(colleague, project, colleague_board)
    await manager.add_runner(
        RunnerConnection(
            socket=_Socket(), runner_id=uuid.uuid4(), owner_id=owner, token_id=uuid.uuid4(), name="pc", projects=frozenset()
        )
    )

    # A change that touches no project only reaches the owner's socket without a project.
    await manager.send_runner_status(owner)
    assert owner_board.sent == [] and len(owner_page.sent) == 1
    owner_page.sent.clear()

    await manager.send_runner_status(owner, [project])

    # The machine does not serve the project: the board sees it offline, the /runner page online.
    assert [(m["project_id"], m["online"], m["runners"]) for m in owner_board.sent] == [(str(project), False, [])]
    assert [(m["project_id"], m["online"], m["runners"]) for m in owner_page.sent] == [(None, True, ["pc"])]
    assert colleague_board.sent == []

    await manager.remove_client(owner_board)
    await manager.remove_client(owner_page)
    await manager.send_runner_status(owner, [project])
    assert len(owner_board.sent) == len(owner_page.sent) == 1
    # Project broadcasts still reach the remaining socket.
    await manager.broadcast(project, {"type": "PONG"})
    assert colleague_board.sent == [{"type": "PONG"}]
