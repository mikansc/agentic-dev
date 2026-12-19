"""Canonical state of the manual dispatch transitions (guardrail, issue #399).

Every manual path that starts a new execution of the card (run, retry, step restart) must leave
the card in the same reset state: no old error, the resume step of the mode, and a fresh
automatic-resume budget. The card waits in `queued` with no runner online, or in `waiting_clone` /
`waiting_slot` when a machine is online without the clone / without a free slot, so nothing else
clears those fields after the transition.
"""

import contextlib
import uuid
from typing import Any, Iterator

from fastapi.testclient import TestClient

from app.models import CardStatus, TaskCard
from app.models.mixins import utcnow
from tests.conftest import (
    add_card_run,
    chain_card,
    make_chain,
    make_project,
    machine_online,
    run_db,
    runner_online,
    set_machine_limit,
    sync_runner,
)
from tests.test_waiting_clone import no_clone_machine

API = "/api/v1"


def _card_state(card_id: str) -> TaskCard:
    async def work(session: Any) -> TaskCard:
        found = await session.get(TaskCard, uuid.UUID(card_id))
        assert found is not None
        return found

    return run_db(work)


def _assert_canonical_waiting_state(
    card_id: str,
    *,
    status: CardStatus = CardStatus.QUEUED,
    resume_step_index: int | None,
) -> None:
    state = _card_state(card_id)
    assert state.status == status
    assert state.last_error is None
    assert state.resume_step_index == resume_step_index
    assert state.auto_resume_attempts == 0
    assert state.auto_resume_window_started_at is None
    assert state.auto_resume_pending is False
    assert state.current_job_id is None
    assert state.current_runner_id is None
    assert state.current_runner_protocol_version is None
    assert state.queued_at is not None


def test_manual_run_while_queued_applies_the_canonical_reset_state(client: TestClient) -> None:
    """Reference path: run_card already resets the error and the auto-resume budget."""
    project = make_project(client)
    make_chain(client, project["id"], ("Coder",), column="doing")
    card = chain_card(
        client,
        project["id"],
        "runner_disconnected",
        last_error="runner lost",
        auto_resume_attempts=3,
        auto_resume_window_started_at=utcnow(),
    )

    response = client.post(f"{API}/cards/{card['id']}/run")
    assert response.status_code == 200, response.text
    _assert_canonical_waiting_state(card["id"], resume_step_index=None)


def test_manual_retry_while_queued_applies_the_canonical_reset_state(client: TestClient) -> None:
    """Retry must also clear the previous error while the card waits for a runner."""
    project = make_project(client)
    make_chain(client, project["id"], ("Coder",), column="doing")
    card = chain_card(
        client,
        project["id"],
        "failed",
        last_error="exit 1",
        auto_resume_attempts=3,
        auto_resume_window_started_at=utcnow(),
        resume_step_index=1,
    )

    response = client.post(f"{API}/cards/{card['id']}/retry")
    assert response.status_code == 200, response.text
    _assert_canonical_waiting_state(card["id"], resume_step_index=None)


def test_manual_restart_while_queued_applies_the_canonical_reset_state(client: TestClient) -> None:
    """Restart is a manual decision too: it must reset the auto-resume budget and keep its step."""
    project = make_project(client)
    agents = make_chain(client, project["id"], ("Planner", "Coder"), column="doing")
    card = chain_card(
        client,
        project["id"],
        "failed",
        last_error="exit 1",
        auto_resume_attempts=3,
        auto_resume_window_started_at=utcnow(),
    )
    job = add_card_run(card, 0, agents[0]["id"], "success", output="the plan")
    add_card_run(card, 1, agents[1]["id"], "failed", job_id=job)

    response = client.post(
        f"{API}/cards/{card['id']}/steps/1/restart", json={"agent_id": agents[1]["id"]}
    )
    assert response.status_code == 200, response.text
    _assert_canonical_waiting_state(card["id"], resume_step_index=1)


# ---------- waiting states (waiting_clone / waiting_slot) ----------


def _seed_stale_card(
    client: TestClient,
    project_id: str,
    agents: list[dict[str, Any]] | None = None,
    *,
    resume_step_index: int | None = 1,
) -> dict[str, Any]:
    """A card with stale execution state, eligible for every manual transition."""
    card = chain_card(
        client,
        project_id,
        "failed",
        last_error="exit 1",
        auto_resume_attempts=3,
        auto_resume_window_started_at=utcnow(),
        auto_resume_pending=True,
        resume_step_index=resume_step_index,
        current_job_id=uuid.uuid4(),
        current_runner_id=uuid.uuid4(),
        current_runner_protocol_version=15,
    )
    if agents is not None:
        job = add_card_run(card, 0, agents[0]["id"], "success", output="the plan")
        add_card_run(card, 1, agents[1]["id"], "failed", job_id=job)
    return card


@contextlib.contextmanager
def _no_clone_runner(client: TestClient) -> Iterator[None]:
    """The requester's machine online without the project's clone: dispatches wait for `waiting_clone`."""
    with machine_online(client, no_clone_machine(client), "laptop", sync=False):
        yield


@contextlib.contextmanager
def _busy_slot_runner(client: TestClient, project: dict[str, Any]) -> Iterator[None]:
    """A one-slot machine busy with another card: dispatches wait for `waiting_slot`."""
    set_machine_limit(1)
    with runner_online(client, project) as runner:
        blocker = client.post(f"{API}/projects/{project['id']}/cards", json={"title": "Blocker"}).json()
        moved = client.post(f"{API}/cards/{blocker['id']}/move", json={"column": "doing"})
        assert moved.status_code == 200, moved.text
        [dispatch] = [message for message in sync_runner(runner) if message["type"] == "JOB_DISPATCH"]
        assert dispatch["task_id"] == blocker["id"]
        yield


def test_manual_run_waiting_for_clone_applies_the_canonical_reset_state(client: TestClient) -> None:
    project = make_project(client)
    make_chain(client, project["id"], ("Coder",), column="doing")
    card = _seed_stale_card(client, project["id"])

    with _no_clone_runner(client):
        response = client.post(f"{API}/cards/{card['id']}/run")
        assert response.status_code == 200, response.text
        _assert_canonical_waiting_state(
            card["id"], status=CardStatus.WAITING_CLONE, resume_step_index=None
        )


def test_manual_retry_waiting_for_clone_applies_the_canonical_reset_state(client: TestClient) -> None:
    project = make_project(client)
    make_chain(client, project["id"], ("Coder",), column="doing")
    card = _seed_stale_card(client, project["id"])

    with _no_clone_runner(client):
        response = client.post(f"{API}/cards/{card['id']}/retry")
        assert response.status_code == 200, response.text
        _assert_canonical_waiting_state(
            card["id"], status=CardStatus.WAITING_CLONE, resume_step_index=None
        )


def test_manual_restart_waiting_for_clone_applies_the_canonical_reset_state(client: TestClient) -> None:
    project = make_project(client)
    agents = make_chain(client, project["id"], ("Planner", "Coder"), column="doing")
    card = _seed_stale_card(client, project["id"], agents, resume_step_index=None)

    with _no_clone_runner(client):
        response = client.post(
            f"{API}/cards/{card['id']}/steps/1/restart", json={"agent_id": agents[1]["id"]}
        )
        assert response.status_code == 200, response.text
        _assert_canonical_waiting_state(
            card["id"], status=CardStatus.WAITING_CLONE, resume_step_index=1
        )


def test_manual_run_waiting_for_slot_applies_the_canonical_reset_state(client: TestClient) -> None:
    project = make_project(client)
    make_chain(client, project["id"], ("Coder",), column="doing")
    card = _seed_stale_card(client, project["id"])

    with _busy_slot_runner(client, project):
        response = client.post(f"{API}/cards/{card['id']}/run")
        assert response.status_code == 200, response.text
        _assert_canonical_waiting_state(
            card["id"], status=CardStatus.WAITING_SLOT, resume_step_index=None
        )


def test_manual_retry_waiting_for_slot_applies_the_canonical_reset_state(client: TestClient) -> None:
    project = make_project(client)
    make_chain(client, project["id"], ("Coder",), column="doing")
    card = _seed_stale_card(client, project["id"])

    with _busy_slot_runner(client, project):
        response = client.post(f"{API}/cards/{card['id']}/retry")
        assert response.status_code == 200, response.text
        _assert_canonical_waiting_state(
            card["id"], status=CardStatus.WAITING_SLOT, resume_step_index=None
        )


def test_manual_restart_waiting_for_slot_applies_the_canonical_reset_state(client: TestClient) -> None:
    project = make_project(client)
    agents = make_chain(client, project["id"], ("Planner", "Coder"), column="doing")
    card = _seed_stale_card(client, project["id"], agents, resume_step_index=None)

    with _busy_slot_runner(client, project):
        response = client.post(
            f"{API}/cards/{card['id']}/steps/1/restart", json={"agent_id": agents[1]["id"]}
        )
        assert response.status_code == 200, response.text
        _assert_canonical_waiting_state(
            card["id"], status=CardStatus.WAITING_SLOT, resume_step_index=1
        )
