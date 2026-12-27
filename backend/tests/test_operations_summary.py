"""GET /api/v1/operations/summary (feature 037): job counts, tokens today and recent activity."""

import uuid

from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import TaskCard
from app.models.enums import CardStatus
from tests.conftest import default_board, make_project, run_db


async def _repository_id(session: AsyncSession, project_id: str) -> uuid.UUID:
    from app.services import project_repositories

    return (await project_repositories.first_active(session, uuid.UUID(project_id))).id


def add_card(project_id: str, board_id: str, number: int, status: str, *, title: str = "Card") -> str:
    card_id = uuid.uuid4()

    async def work(session: AsyncSession) -> None:
        session.add(
            TaskCard(
                id=card_id,
                project_id=uuid.UUID(project_id),
                board_id=uuid.UUID(board_id),
                repository_id=await _repository_id(session, project_id),
                number=number,
                title=title,
                column="doing",
                status=CardStatus(status),
            )
        )

    run_db(work)
    return str(card_id)


def summary(client: TestClient, **params: str) -> dict:
    response = client.get("/api/v1/operations/summary", params=params)
    assert response.status_code == 200, response.text
    return response.json()


def test_empty_instance_reports_zeros(client: TestClient) -> None:
    body = summary(client)
    assert body["counts"] == {"running": 0, "queued": 0, "failed": 0}
    assert body["recent"] == []
    assert body["projects"] == []
    assert body["tokens_today"] == {"total": 0, "cost_usd": 0.0}


def test_requires_auth(anonymous_client: TestClient) -> None:
    assert anonymous_client.get("/api/v1/operations/summary").status_code == 401


def test_card_statuses_are_counted(client: TestClient) -> None:
    project = make_project(client)
    board = default_board(client, project["id"])
    add_card(project["id"], board["id"], 1, "running")
    add_card(project["id"], board["id"], 2, "queued")
    add_card(project["id"], board["id"], 3, "waiting_slot")
    add_card(project["id"], board["id"], 4, "waiting_clone")
    add_card(project["id"], board["id"], 5, "failed")
    add_card(project["id"], board["id"], 6, "runner_disconnected")
    add_card(project["id"], board["id"], 7, "idle")

    assert summary(client)["counts"] == {"running": 1, "queued": 3, "failed": 2}


def test_recent_maps_state_and_excludes_idle(client: TestClient) -> None:
    project = make_project(client)
    board = default_board(client, project["id"])
    running = add_card(project["id"], board["id"], 1, "running", title="Add login endpoint")
    idle = add_card(project["id"], board["id"], 2, "idle")
    failed = add_card(project["id"], board["id"], 3, "failed")

    body = summary(client)
    by_id = {item["id"]: item for item in body["recent"]}
    assert by_id[running]["state"] == "running"
    assert by_id[running]["kind"] == "card"
    assert by_id[running]["title"] == "Add login endpoint"
    assert by_id[running]["project_name"] == project["name"]
    assert by_id[failed]["state"] == "failed"
    assert idle not in by_id


def test_project_scoping(client: TestClient) -> None:
    first = make_project(client, name="First", repo_url="https://github.com/acme/first")
    second = make_project(client, name="Second", repo_url="https://github.com/acme/second")
    add_card(first["id"], default_board(client, first["id"])["id"], 1, "running")
    add_card(second["id"], default_board(client, second["id"])["id"], 1, "failed")

    assert summary(client)["counts"] == {"running": 1, "queued": 0, "failed": 1}
    assert summary(client, project_id=first["id"])["counts"] == {"running": 1, "queued": 0, "failed": 0}
    scoped = summary(client, project_id=second["id"])
    assert scoped["counts"] == {"running": 0, "queued": 0, "failed": 1}
    assert {item["project_id"] for item in scoped["recent"]} == {second["id"]}


def test_unknown_project_is_not_found(client: TestClient) -> None:
    response = client.get("/api/v1/operations/summary", params={"project_id": str(uuid.uuid4())})
    assert response.status_code == 404


def test_invalid_project_id_is_rejected(client: TestClient) -> None:
    assert client.get("/api/v1/operations/summary", params={"project_id": "not-a-uuid"}).status_code == 422


def test_projects_breakdown_and_sum_invariant(client: TestClient) -> None:
    first = make_project(client, name="First", repo_url="https://github.com/acme/first")
    second = make_project(client, name="Second", repo_url="https://github.com/acme/second")
    add_card(first["id"], default_board(client, first["id"])["id"], 1, "running")
    add_card(second["id"], default_board(client, second["id"])["id"], 1, "failed")
    add_card(second["id"], default_board(client, second["id"])["id"], 2, "queued")

    body = summary(client)
    by_project = {entry["project_id"]: entry for entry in body["projects"]}
    assert set(by_project) == {first["id"], second["id"]}
    assert by_project[first["id"]] == {"project_id": first["id"], "running": 1, "queued": 0, "failed": 0}
    assert by_project[second["id"]]["running"] == 0
    assert by_project[second["id"]]["queued"] == 1
    assert by_project[second["id"]]["failed"] == 1
    # The instance counts are the sum of the per-project counts (feature 038).
    assert sum(p["running"] for p in body["projects"]) == body["counts"]["running"]
    assert sum(p["queued"] for p in body["projects"]) == body["counts"]["queued"]
    assert sum(p["failed"] for p in body["projects"]) == body["counts"]["failed"]


def test_projects_include_a_zero_activity_entry(client: TestClient) -> None:
    project = make_project(client)
    body = summary(client)
    assert body["projects"] == [{"project_id": project["id"], "running": 0, "queued": 0, "failed": 0}]


def test_projects_are_narrowed_by_project_id(client: TestClient) -> None:
    first = make_project(client, name="First", repo_url="https://github.com/acme/first")
    make_project(client, name="Second", repo_url="https://github.com/acme/second")
    add_card(first["id"], default_board(client, first["id"])["id"], 1, "running")

    body = summary(client, project_id=first["id"])
    assert body["projects"] == [{"project_id": first["id"], "running": 1, "queued": 0, "failed": 0}]


def test_member_sees_the_instance_projects(client: TestClient, login_as) -> None:
    project = make_project(client)
    member, _ = login_as()
    body = summary(member)
    assert {entry["project_id"] for entry in body["projects"]} == {project["id"]}
