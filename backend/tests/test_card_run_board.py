"""Histórico de execuções guarda o quadro em que cada uma aconteceu (D8, RF-09/RF-20)."""

import uuid
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AgentRun, AgentRunStatus, KanbanBoard, PipelineScope
from tests.conftest import (
    chain_card,
    default_board,
    make_agent,
    make_project,
    run_db,
    set_column_pipelines,
)
from tests.test_websocket_protocol import receive_until, register

API = "/api/v1"


def _board(client: TestClient, project_id: str, name: str = "Speckit", prefix: str = "SPEC") -> dict[str, Any]:
    response = client.post(f"{API}/projects/{project_id}/boards", json={"name": name, "prefix": prefix})
    assert response.status_code == 201, response.text
    return response.json()


def _add_run(
    card: dict[str, Any], agent_id: str, board_id: str, *, status: str = "success", job_id: uuid.UUID | None = None
) -> uuid.UUID:
    """A column run of the card, recorded on `board_id` exactly as a dispatch does."""
    job = job_id or uuid.uuid4()

    async def work(session: AsyncSession) -> None:
        session.add(
            AgentRun(
                project_id=uuid.UUID(card["project_id"]),
                job_id=job,
                card_id=uuid.UUID(card["id"]),
                board_id=uuid.UUID(board_id),
                scope=PipelineScope.COLUMN,
                target="doing",
                step_index=0,
                agent_id=uuid.UUID(agent_id),
                agent_snapshot={"name": "Implementer", "version": 1},
                output="",
                status=AgentRunStatus(status),
            )
        )

    run_db(work)
    return job


def _runs(client: TestClient, card_id: str) -> dict[str, dict[str, Any]]:
    return {run["job_id"]: run for run in client.get(f"{API}/cards/{card_id}/runs").json()}


def _moved_scenario(client: TestClient) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any], str, uuid.UUID, uuid.UUID]:
    """A card that ran on the origin board and, after moving boards, ran again on the destination."""
    project = make_project(client)
    origin = default_board(client, project["id"])
    destination = _board(client, project["id"])
    card = chain_card(client, project["id"], status="success")
    agent = make_agent(client, project["id"], name="Implementer", skills=[])
    old_job = _add_run(card, agent["id"], origin["id"])

    async def move(session: AsyncSession) -> None:
        from app.models import TaskCard

        stored = await session.get(TaskCard, uuid.UUID(card["id"]))
        assert stored is not None
        stored.board_id = uuid.UUID(destination["id"])

    run_db(move)
    new_job = _add_run(card, agent["id"], destination["id"])
    set_column_pipelines(
        client, project["id"], {"doing": ([{"agent_id": agent["id"]}], False)}, board_id=destination["id"]
    )
    return project, origin, destination, card, agent["id"], old_job, new_job


def test_runs_show_the_board_of_origin_and_the_destination_after_a_move(client: TestClient) -> None:
    _, origin, destination, card, _, old_job, new_job = _moved_scenario(client)

    runs = _runs(client, card["id"])
    old, new = runs[str(old_job)], runs[str(new_job)]
    assert (old["board_id"], old["board_prefix"], old["board_name"]) == (
        origin["id"], origin["prefix"], origin["name"],
    )
    assert (new["board_id"], new["board_prefix"], new["board_name"]) == (
        destination["id"], destination["prefix"], destination["name"],
    )


def test_chain_latest_run_shows_the_board_where_it_ran(client: TestClient) -> None:
    _, _, destination, card, _, _, new_job = _moved_scenario(client)

    chain = client.get(f"{API}/cards/{card['id']}/chain").json()
    latest = chain["steps"][0]["latest_run"]
    assert latest["job_id"] == str(new_job)
    assert (latest["board_prefix"], latest["board_name"]) == (destination["prefix"], destination["name"])


def test_run_of_a_removed_board_has_null_fields_and_does_not_break_the_listing(client: TestClient) -> None:
    _, origin, destination, card, _, old_job, new_job = _moved_scenario(client)

    async def remove_origin(session: AsyncSession) -> None:
        run = await session.scalar(select(AgentRun).where(AgentRun.job_id == old_job))
        assert run is not None
        # Postgres applies the SET NULL of the FK; SQLite tests do not enforce it, so mirror it (D15).
        run.board_id = None
        board = await session.get(KanbanBoard, uuid.UUID(origin["id"]))
        assert board is not None
        await session.delete(board)

    run_db(remove_origin)

    runs = _runs(client, card["id"])
    assert (runs[str(old_job)]["board_id"], runs[str(old_job)]["board_prefix"], runs[str(old_job)]["board_name"]) == (
        None, None, None,
    )
    assert runs[str(new_job)]["board_prefix"] == destination["prefix"]


def test_initial_pending_broadcast_already_carries_the_board(client: TestClient) -> None:
    project = make_project(client)
    board = default_board(client, project["id"])
    agent = make_agent(client, project["id"], name="Implementer", skills=[])
    set_column_pipelines(client, project["id"], {"doing": ([{"agent_id": agent["id"]}], False)})
    card = client.post(f"{API}/projects/{project['id']}/cards", json={"title": "Fix login"}).json()

    with (
        client.websocket_connect(f"/ws/clients?project_id={project['id']}") as browser,
        client.websocket_connect("/ws/runners") as runner,
    ):
        register(runner, project["runner_token"])
        client.post(f"{API}/cards/{card['id']}/move", json={"column": "doing"})
        pending = receive_until(
            browser,
            lambda msg: msg["type"] == "AGENT_RUN_UPDATED"
            and msg["run"]["step_index"] == 0
            and msg["run"]["status"] == "pending",
        )["run"]

    assert (pending["board_id"], pending["board_prefix"], pending["board_name"]) == (
        board["id"], board["prefix"], board["name"],
    )
