"""Canonical state of the manual dispatch transitions (guardrail, issue #399).

Every manual path that starts a new execution of the card (run, retry, step restart) must leave
the card in the same reset state: no old error, the resume step of the mode, and a fresh
automatic-resume budget. The card waits in `queued` here (no runner online), so nothing else
clears those fields after the transition.
"""

import uuid
from typing import Any

from fastapi.testclient import TestClient

from app.models import CardStatus, TaskCard
from app.models.mixins import utcnow
from tests.conftest import add_card_run, chain_card, make_chain, make_project, run_db

API = "/api/v1"


def _card_state(card_id: str) -> TaskCard:
    async def work(session: Any) -> TaskCard:
        found = await session.get(TaskCard, uuid.UUID(card_id))
        assert found is not None
        return found

    return run_db(work)


def _assert_canonical_queued_state(card_id: str, *, resume_step_index: int | None) -> None:
    state = _card_state(card_id)
    assert state.status == CardStatus.QUEUED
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
    _assert_canonical_queued_state(card["id"], resume_step_index=None)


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
    _assert_canonical_queued_state(card["id"], resume_step_index=None)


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
    _assert_canonical_queued_state(card["id"], resume_step_index=1)
