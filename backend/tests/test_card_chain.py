"""Chain view of a card and the restart / stop rules (feature 016, data-model.md "Regras")."""

import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import TaskCard
from app.services import card_chain
from tests.conftest import add_card_run, chain_card, make_chain, make_project, run_db, set_column_pipelines

API = "/api/v1"


def _chain(client: TestClient, card_id: str) -> dict[str, Any]:
    response = client.get(f"{API}/cards/{card_id}/chain")
    assert response.status_code == 200, response.text
    return response.json()


def _summary(chain: dict[str, Any]) -> list[tuple[str, bool, bool, str | None]]:
    return [(s["status"], s["can_restart"], s["can_stop"], s["restart_blocked_reason"]) for s in chain["steps"]]


NAMES = {1: ("Solo",), 3: ("Planner", "Coder", "Reviewer"), 4: ("Planner", "Coder", "Reviewer", "Tester")}

# (chain length, statuses of the latest run of each step or None, expected (status, can_restart) per step)
CASES = [
    (1, ["failed"], [("failed", True)]),
    (1, ["success"], [("success", True)]),
    (3, ["success", "failed", "skipped"], [("success", True), ("failed", True), ("skipped", False)]),
    (3, ["success", "success", "success"], [("success", True), ("success", True), ("success", True)]),
    (3, ["failed", "skipped", "skipped"], [("failed", True), ("skipped", False), ("skipped", False)]),
    (3, ["success", "cancelled", "skipped"], [("success", True), ("cancelled", True), ("skipped", False)]),
    (3, ["success", None, None], [("success", True), ("not_run", True), ("not_run", False)]),
    (
        4,
        ["success", "success", "failed", "skipped"],
        [("success", True), ("success", True), ("failed", True), ("skipped", False)],
    ),
]


@pytest.mark.parametrize(("size", "statuses", "expected"), CASES)
def test_restart_rules_by_step(
    client: TestClient, size: int, statuses: list[str | None], expected: list[tuple[str, bool]]
) -> None:
    project_id = make_project(client)["id"]
    agents = make_chain(client, project_id, NAMES[size])
    card = chain_card(client, project_id, "failed")
    job = uuid.uuid4()
    for i, status in enumerate(statuses):
        if status is not None:
            add_card_run(card, i, agents[i]["id"], status, job_id=job)
    chain = _chain(client, card["id"])
    assert [(s["status"], s["can_restart"]) for s in chain["steps"]] == expected
    for step, (_, allowed) in zip(chain["steps"], expected, strict=True):
        assert step["can_stop"] is False
        assert step["restart_blocked_reason"] == (None if allowed else "previous_step_not_done")


def test_idle_card_cannot_restart(client: TestClient) -> None:
    project_id = make_project(client)["id"]
    make_chain(client, project_id)
    card = chain_card(client, project_id, "idle")
    assert _summary(_chain(client, card["id"])) == [("not_run", False, False, "card_not_restartable")] * 3


def test_archived_card_has_no_actions(client: TestClient) -> None:
    project_id = make_project(client)["id"]
    agents = make_chain(client, project_id, ("Solo",))
    card = chain_card(client, project_id, "failed", is_archived=True)
    add_card_run(card, 0, agents[0]["id"], "failed")
    assert _summary(_chain(client, card["id"])) == [("failed", False, False, "card_not_restartable")]


def test_running_card_can_only_stop_the_running_step(client: TestClient) -> None:
    project_id = make_project(client)["id"]
    agents = make_chain(client, project_id)
    job = uuid.uuid4()
    card = chain_card(client, project_id, "running", current_job_id=job)
    add_card_run(card, 0, agents[0]["id"], "success", job_id=job)
    add_card_run(card, 1, agents[1]["id"], "running", job_id=job)
    add_card_run(card, 2, agents[2]["id"], "pending", job_id=job)
    chain = _chain(client, card["id"])
    assert _summary(chain) == [
        ("success", False, False, "card_busy"),
        ("running", False, True, "card_busy"),
        ("pending", False, False, "card_busy"),
    ]
    assert chain["card_status"] == "running" and chain["current_job_id"] == str(job)


def test_running_step_of_an_old_job_cannot_stop(client: TestClient) -> None:
    project_id = make_project(client)["id"]
    agents = make_chain(client, project_id, ("Solo",))
    card = chain_card(client, project_id, "running", current_job_id=uuid.uuid4())
    add_card_run(card, 0, agents[0]["id"], "running")
    assert _chain(client, card["id"])["steps"][0]["can_stop"] is False


def test_run_of_another_agent_counts_as_not_run(client: TestClient) -> None:
    """The chain changed: the latest run at step 1 is from an agent no longer there."""
    project_id = make_project(client)["id"]
    agents = make_chain(client, project_id)
    card = chain_card(client, project_id, "failed")
    job = uuid.uuid4()
    add_card_run(card, 0, agents[0]["id"], "success", job_id=job)
    add_card_run(card, 1, agents[2]["id"], "success", job_id=job)
    add_card_run(card, 2, agents[1]["id"], "failed", job_id=job)
    chain = _chain(client, card["id"])
    assert chain["steps"][1]["latest_run"] is None
    assert _summary(chain) == [
        ("success", True, False, None),
        ("not_run", True, False, None),
        ("not_run", False, False, "previous_step_not_done"),
    ]


def test_latest_run_is_the_newest_of_this_column(client: TestClient) -> None:
    project_id = make_project(client)["id"]
    agents = make_chain(client, project_id, ("Solo",))
    card = chain_card(client, project_id, "success")
    add_card_run(card, 0, agents[0]["id"], "failed", output="old")
    newest = add_card_run(card, 0, agents[0]["id"], "success", output="new")
    add_card_run(card, 0, agents[0]["id"], "failed", output="todo", column="todo")
    step = _chain(client, card["id"])["steps"][0]
    assert (step["status"], step["latest_run"]["job_id"], step["latest_run"]["output"]) == (
        "success",
        str(newest),
        "new",
    )


def test_column_without_agents_has_no_steps(client: TestClient) -> None:
    project_id = make_project(client)["id"]
    make_chain(client, project_id, column="review")
    card = chain_card(client, project_id)
    assert _chain(client, card["id"])["steps"] == []


def test_previous_output_for(client: TestClient) -> None:
    project_id = make_project(client)["id"]
    agents = make_chain(client, project_id)
    steps = [
        {"agent_id": agents[0]["id"]},
        {"agent_id": agents[1]["id"], "chain_previous": True},
        {"agent_id": agents[2]["id"], "chain_previous": False},
    ]
    set_column_pipelines(client, project_id, {"doing": (steps, False)})
    card = chain_card(client, project_id)
    job = uuid.uuid4()
    add_card_run(card, 0, agents[0]["id"], "success", output="plan", job_id=job)
    add_card_run(card, 1, agents[1]["id"], "success", output="code", job_id=job)

    async def work(session: AsyncSession) -> list[str | None]:
        stored = await session.get(TaskCard, uuid.UUID(card["id"]))
        assert stored is not None
        steps, latest = await card_chain.load_chain(session, stored)
        return [card_chain.previous_output_for(steps, latest, n) for n in range(3)]

    assert run_db(work) == [None, "plan", None]


def test_epic_card_chain_exposes_can_restart_false(client: TestClient) -> None:
    project_id = make_project(client)["id"]
    agents = make_chain(client, project_id, ("Planner", "Coder"))
    card = chain_card(client, project_id, "failed")
    add_card_run(card, 0, agents[0]["id"], "success")

    async def make_epic(session: AsyncSession) -> None:
        stored = await session.get(TaskCard, uuid.UUID(card["id"]))
        assert stored is not None
        stored.type = "epic"

    run_db(make_epic)
    chain = _chain(client, card["id"])
    assert len(chain["steps"]) == 2
    for step in chain["steps"]:
        assert step["can_restart"] is False
        assert step["restart_blocked_reason"] == "epic_card_agent_forbidden"
