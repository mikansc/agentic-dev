"""The platform warns when a pre-v12 runner cannot honor a step's effort (epic f075e931, D10/D14).

O aviso é gerado no despacho pela versão de protocolo já registrada na conexão, não bloqueia a
execução e sobrevive ao AGENT_RUN_FINISHED, que passa a somar os warnings do runner aos da plataforma.
"""

import contextlib
import uuid
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AgentRun, Epic
from app.schemas.ws_messages import RUNNER_PROTOCOL_VERSION
from app.services.connection_manager import manager
from app.services.orchestrator import EFFORT_IGNORED_MESSAGE, orchestrator
from tests.conftest import (
    RUNNER_REPOS,
    get_user,
    make_agent,
    make_idea,
    make_project,
    run_db,
    run_in_app,
    set_column_pipelines,
    sync_runner,
)
from tests.test_models_api import make_model
from tests.test_websocket_protocol import receive_until

EFFORT_WARNING = {"code": "effort_ignored", "detail": ""}


def register_old_runner(ws: Any, token: str, protocol_version: int, name: str = "old-laptop") -> dict[str, Any]:
    """A fake Local Runner the platform records as an older protocol, which does not know `effort`.

    The minimum is 14 now, so the older protocol is simulated on the live connection after a normal
    registration; the dispatch warning follows the connection's `supports_effort`."""
    ws.send_json(
        {
            "type": "RUNNER_REGISTER",
            "token": token,
            "runner_name": name,
            "system_info": {"os": "darwin", "root_dir": "/home/dev/code"},
            "repos": RUNNER_REPOS.get(token, []),
            "protocol_version": RUNNER_PROTOCOL_VERSION,
        }
    )
    reply = ws.receive_json()
    assert reply["type"] == "RUNNER_REGISTERED", reply
    assert ws.receive_json()["type"] == "WORKTREE_SYNC"
    conn = manager.get_runner(uuid.UUID(str(reply["runner_id"])))
    assert conn is not None
    conn.protocol_version = protocol_version
    return reply


@contextlib.contextmanager
def old_runner_online(
    client: TestClient, project: dict[str, Any], protocol_version: int = 11
) -> Iterator[Any]:
    with client.websocket_connect("/ws/runners") as ws:
        register_old_runner(ws, project["runner_token"], protocol_version)
        yield ws


def setup_card(client: TestClient, *, effort: str | None = "high") -> tuple[dict[str, Any], dict[str, Any]]:
    """A project whose Doing column runs one agent with `effort`, and a card in Backlog."""
    project = make_project(client)
    model = make_model(client, "Effortful", "effortful", available_efforts=["low", "high"])
    agent = make_agent(
        client,
        project["id"],
        name="Effortful developer",
        model_id=model["id"],
        effort=effort,
        skills=[],
    )
    set_column_pipelines(
        client, project["id"], {"doing": ([{"agent_id": agent["id"], "chain_previous": False}], False)}
    )
    epic = client.post(f"/api/v1/projects/{project['id']}/epics", json={"title": "Delivery"}).json()
    card = client.post(f"/api/v1/epics/{epic['id']}/cards", json={"title": "Setup auth"}).json()
    return project, card


def runs(client: TestClient, card: dict[str, Any]) -> list[dict[str, Any]]:
    response = client.get(f"/api/v1/cards/{card['id']}/runs")
    assert response.status_code == 200, response.text
    return response.json()


def logs(client: TestClient, card: dict[str, Any]) -> list[dict[str, Any]]:
    response = client.get(f"/api/v1/cards/{card['id']}/logs")
    assert response.status_code == 200, response.text
    return response.json()


@pytest.mark.usefixtures("card_jobs_to_any_runner")
def test_card_step_with_effort_on_old_runner_gets_warning_and_system_log(client: TestClient) -> None:
    project, card = setup_card(client, effort="high")
    with old_runner_online(client, project, protocol_version=11) as runner:
        moved = client.post(f"/api/v1/cards/{card['id']}/move", json={"column": "doing"})
        assert moved.status_code == 200, moved.text
        [dispatch] = sync_runner(runner)
        # The effort still travels: the old runner ignores the key and must not be blocked (RF-16).
        assert dispatch["type"] == "JOB_DISPATCH"
        assert [s["effort"] for s in dispatch["steps"]] == ["high"]

        [pending] = runs(client, card)
        assert pending["status"] == "pending"
        assert pending["warnings"] == [EFFORT_WARNING]

        [line] = logs(client, card)
        assert line["stream"] == "system"
        assert line["chunk"] == f"{EFFORT_IGNORED_MESSAGE}\n"

        # A runner pre-v12 cannot report effort_ignored itself: the platform's warning is already there.
        runner.send_json(
            {
                "type": "AGENT_RUN_FINISHED",
                "job_id": dispatch["job_id"],
                "step_index": 0,
                "status": "success",
                "output": "Done",
                "warnings": [{"code": "write_attempt", "detail": "Reverted: notes.md"}],
            }
        )
        sync_runner(runner)

    [finished] = runs(client, card)
    # The platform's warning comes first and survives the runner's own (D16).
    assert finished["warnings"] == [
        EFFORT_WARNING,
        {"code": "write_attempt", "detail": "Reverted: notes.md"},
    ]


@pytest.mark.usefixtures("card_jobs_to_any_runner")
def test_card_step_without_effort_gets_no_warning(client: TestClient) -> None:
    project, card = setup_card(client, effort=None)
    with old_runner_online(client, project, protocol_version=11) as runner:
        assert client.post(f"/api/v1/cards/{card['id']}/move", json={"column": "doing"}).status_code == 200
        [dispatch] = sync_runner(runner)
        assert [s["effort"] for s in dispatch["steps"]] == [None]

    assert [run["warnings"] for run in runs(client, card)] == [[]]
    assert logs(client, card) == []


@pytest.mark.usefixtures("card_jobs_to_any_runner")
def test_card_step_with_effort_on_protocol_12_gets_no_warning(client: TestClient) -> None:
    project, card = setup_card(client, effort="high")
    with old_runner_online(client, project, protocol_version=12) as runner:
        assert client.post(f"/api/v1/cards/{card['id']}/move", json={"column": "doing"}).status_code == 200
        [dispatch] = sync_runner(runner)
        assert [s["effort"] for s in dispatch["steps"]] == ["high"]

    assert [run["warnings"] for run in runs(client, card)] == [[]]
    assert logs(client, card) == []


def test_epic_card_generation_with_effort_on_old_runner_gets_warning_and_live_log(client: TestClient) -> None:
    project = make_project(client)
    model = make_model(client, "Effortful", "effortful", available_efforts=["low", "high"])
    generator = next(
        a for a in client.get(f"/api/v1/projects/{project['id']}/agents").json() if a["name"] == "Gerador de cards"
    )
    patched = client.patch(
        f"/api/v1/projects/{project['id']}/agents/{generator['id']}",
        json={"model_id": model["id"], "effort": "high"},
    )
    assert patched.status_code == 200, patched.text
    epic = client.post(f"/api/v1/projects/{project['id']}/epics", json={"title": "Delivery"}).json()

    requester = get_user().id

    async def queue(session: AsyncSession) -> None:
        row = await session.get(Epic, uuid.UUID(epic["id"]))
        assert row is not None
        row.job_action = "generate_cards"
        row.requested_by_id = requester
        await session.commit()

    run_db(queue)

    with (
        client.websocket_connect(f"/ws/clients?project_id={project['id']}") as browser,
        old_runner_online(client, project, protocol_version=11) as runner,
    ):

        async def dispatch(session: AsyncSession) -> None:
            row = await session.get(Epic, uuid.UUID(epic["id"]))
            assert row is not None
            await orchestrator.dispatch_epic_job(session, row)

        run_in_app(client, dispatch)
        line = receive_until(browser, lambda m: m["type"] == "EPIC_LOG")
        dispatch = runner.receive_json()

    assert dispatch["type"] == "EPIC_DISPATCH"
    assert [s["effort"] for s in dispatch["steps"]] == ["high"]
    # Epic logs are live only: the system line is not persisted (D13).
    assert line == {
        "type": "EPIC_LOG",
        "epic_id": epic["id"],
        "stream": "system",
        "chunk": f"{EFFORT_IGNORED_MESSAGE}\n",
    }

    async def warnings(session: AsyncSession) -> list[list[dict[str, str]]]:
        rows = (
            await session.scalars(select(AgentRun).where(AgentRun.epic_id == uuid.UUID(epic["id"])))
        ).all()
        return [list(run.warnings) for run in rows]

    assert run_db(warnings) == [[EFFORT_WARNING]]


def test_discover_turn_with_effort_on_old_runner_gets_a_live_system_line(client: TestClient) -> None:
    project = make_project(client)
    model = make_model(client, "Effortful", "effortful", available_efforts=["low", "high"])
    discover_agent = next(
        a for a in client.get(f"/api/v1/projects/{project['id']}/agents").json() if a["name"] == "Discover"
    )
    patched = client.patch(
        f"/api/v1/projects/{project['id']}/agents/{discover_agent['id']}",
        json={"model_id": model["id"], "effort": "high"},
    )
    assert patched.status_code == 200, patched.text

    with (
        client.websocket_connect(f"/ws/clients?project_id={project['id']}") as browser,
        old_runner_online(client, project, protocol_version=10) as runner,
    ):
        idea = make_idea(client, project["id"])
        dispatch = runner.receive_json()
        line = receive_until(browser, lambda m: m["type"] == "DISCOVER_LOG")

    assert dispatch["type"] == "DISCOVER_DISPATCH"
    assert dispatch["step"]["effort"] == "high"
    # Discover has no AgentRun, so the turn gets only the live log line (D18).
    assert line == {
        "type": "DISCOVER_LOG",
        "idea_id": idea["id"],
        "turn_id": dispatch["turn_id"],
        "chunk": f"{EFFORT_IGNORED_MESSAGE}\n",
    }
