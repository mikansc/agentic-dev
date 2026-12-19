"""Chain view of a card and the restart / stop rules (feature 016, data-model.md "Regras")."""

import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import TaskCard
from app.services import card_chain
from app.services.errors import DomainError
from tests.conftest import (
    add_card_run,
    chain_card,
    make_chain,
    make_project,
    run_db,
    set_card,
    set_column_pipelines,
)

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
        assert step["can_run"] is False
        assert step["run_blocked_reason"] == "epic_card_agent_forbidden"


def _run_summary(chain: dict[str, Any]) -> list[tuple[str, bool, str | None]]:
    return [(s["status"], s["can_run"], s["run_blocked_reason"]) for s in chain["steps"]]


@pytest.mark.parametrize("step_status", [None, "skipped", "cancelled"])
def test_idle_card_can_run_unrun_steps(client: TestClient, step_status: str | None) -> None:
    project_id = make_project(client)["id"]
    agents = make_chain(client, project_id, ("Solo",))
    card = chain_card(client, project_id, "idle")
    if step_status is not None:
        add_card_run(card, 0, agents[0]["id"], step_status)
    step = _chain(client, card["id"])["steps"][0]
    assert (step["status"], step["can_run"], step["run_blocked_reason"]) == (
        step_status or "not_run",
        True,
        None,
    )
    # RNF-03: the restart rule is untouched (idle cards still cannot restart).
    assert (step["can_restart"], step["restart_blocked_reason"]) == (False, "card_not_restartable")


@pytest.mark.parametrize("step_status", ["pending", "running", "success", "failed"])
def test_step_that_already_ran_cannot_run_again(client: TestClient, step_status: str) -> None:
    project_id = make_project(client)["id"]
    agents = make_chain(client, project_id, ("Solo",))
    card = chain_card(client, project_id, "idle")
    add_card_run(card, 0, agents[0]["id"], step_status)
    assert _run_summary(_chain(client, card["id"])) == [(step_status, False, "step_not_runnable")]


@pytest.mark.parametrize("card_status", ["running", "queued", "waiting_slot", "waiting_clone"])
def test_active_card_reports_card_busy_for_run(client: TestClient, card_status: str) -> None:
    project_id = make_project(client)["id"]
    agents = make_chain(client, project_id, ("Solo",))
    card = chain_card(client, project_id, card_status)
    # The card blocker precedes the step blocker.
    add_card_run(card, 0, agents[0]["id"], "success")
    step = _chain(client, card["id"])["steps"][0]
    assert (step["can_run"], step["run_blocked_reason"]) == (False, "card_busy")


def test_archived_card_cannot_run(client: TestClient) -> None:
    project_id = make_project(client)["id"]
    make_chain(client, project_id, ("Solo",))
    card = chain_card(client, project_id, "idle", is_archived=True)
    step = _chain(client, card["id"])["steps"][0]
    assert (step["can_run"], step["run_blocked_reason"]) == (False, "card_not_restartable")
    assert (step["can_restart"], step["restart_blocked_reason"]) == (False, "card_not_restartable")


def test_run_ignores_the_previous_steps(client: TestClient) -> None:
    project_id = make_project(client)["id"]
    agents = make_chain(client, project_id, NAMES[3])
    card = chain_card(client, project_id, "idle")
    add_card_run(card, 0, agents[0]["id"], "failed")
    add_card_run(card, 2, agents[2]["id"], "cancelled")
    assert _run_summary(_chain(client, card["id"])) == [
        ("failed", False, "step_not_runnable"),
        ("not_run", True, None),
        ("cancelled", True, None),
    ]


def _validate_run(card_id: str, step_index: int, agent_id: str) -> str:
    async def work(session: AsyncSession) -> str:
        card = await session.get(TaskCard, uuid.UUID(card_id))
        assert card is not None
        try:
            step = await card_chain.validate_run_step(session, card, step_index, uuid.UUID(agent_id))
        except DomainError as exc:
            return exc.code
        return str(step.agent_id)

    return run_db(work)


@pytest.mark.parametrize(
    ("card_status", "card_type", "is_archived", "expected"),
    [
        ("failed", "epic", True, "epic_card_agent_forbidden"),
        ("failed", "task", True, "card_not_restartable"),
        ("running", "task", False, "card_busy"),
        ("queued", "task", False, "card_busy"),
        ("waiting_slot", "task", False, "card_busy"),
        ("waiting_clone", "task", False, "card_busy"),
    ],
)
def test_validate_run_step_card_blockers_come_before_the_step(
    client: TestClient, card_status: str, card_type: str, is_archived: bool, expected: str
) -> None:
    project_id = make_project(client)["id"]
    make_chain(client, project_id, ("Solo",))
    card = chain_card(client, project_id, card_status, is_archived=is_archived)
    if card_type == "epic":
        set_card(card["id"], type="epic")
    # Out-of-range step and wrong agent: the card blocker must still win.
    assert _validate_run(card["id"], 99, str(uuid.uuid4())) == expected


def test_validate_run_step_checks_the_chain_before_the_step(client: TestClient) -> None:
    project_id = make_project(client)["id"]
    agents = make_chain(client, project_id, ("Planner", "Coder"))
    card = chain_card(client, project_id, "idle")
    add_card_run(card, 0, agents[0]["id"], "success")
    assert _validate_run(card["id"], 99, agents[0]["id"]) == "chain_changed"
    assert _validate_run(card["id"], 0, agents[1]["id"]) == "chain_changed"
    # The expected agent is at the step, so the step blocker applies.
    assert _validate_run(card["id"], 0, agents[0]["id"]) == "step_not_runnable"
    # A runnable step returns the resolved step.
    assert _validate_run(card["id"], 1, agents[1]["id"]) == agents[1]["id"]


def _validate_isolated(card_id: str, step_index: int, agent_id: uuid.UUID | None) -> str:
    async def work(session: AsyncSession) -> str:
        card = await session.get(TaskCard, uuid.UUID(card_id))
        assert card is not None
        steps, latest = await card_chain.load_chain(session, card)
        try:
            card_chain.validate_isolated_resume(steps, latest, step_index, agent_id)
        except DomainError as exc:
            return exc.code
        return "ok"

    return run_db(work)


def test_validate_isolated_resume_checks_step_and_agent(client: TestClient) -> None:
    project_id = make_project(client)["id"]
    agents = make_chain(client, project_id, ("Planner", "Coder"))
    card = chain_card(client, project_id, "idle")
    assert _validate_isolated(card["id"], 1, uuid.UUID(agents[1]["id"])) == "ok"
    assert _validate_isolated(card["id"], 0, uuid.UUID(agents[0]["id"])) == "ok"
    assert _validate_isolated(card["id"], 2, uuid.UUID(agents[1]["id"])) == "chain_changed"
    assert _validate_isolated(card["id"], 1, uuid.UUID(agents[0]["id"])) == "chain_changed"
    assert _validate_isolated(card["id"], 1, None) == "chain_changed"
