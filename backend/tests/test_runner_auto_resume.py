"""v15 automatic resume: cards left `runner_disconnected` come back when their machine reconnects.

The grace keeps a job alive across a short disconnect; when it was too long (a redeploy, a sleeping
machine), the reconnection requeues the owner's recent cards instead of waiting for a manual retry. A
per-card limit inside the recency window stops a crash loop from replaying forever. A Play keeps its
isolated mark across the loss and resumes only its step, without re-running the chain or advancing.
"""

import asyncio
import uuid
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from app.core.config import get_settings
from app.models import AgentRun, CardStatus, Epic, TaskCard
from app.models.enums import JobKind
from app.models.mixins import utcnow
from app.services.connection_manager import ActiveJob, RunnerConnection
from app.services.orchestrator import orchestrator
from tests.conftest import (
    add_card_run,
    chain_card,
    get_user,
    make_agent,
    make_chain,
    make_epic,
    make_epic_cards,
    make_project,
    run_db,
    run_in_app,
    runner_online,
    set_card,
    set_column_pipelines,
    sync_runner,
)
from tests.test_websocket_protocol import wait_for


class _NullSocket:
    async def send_json(self, data: Any) -> None:
        pass

    async def close(self, code: int = 1000, reason: str | None = None) -> None:
        pass


def _connection(
    owner: uuid.UUID,
    project: dict[str, Any] | None = None,
    *,
    runner_id: uuid.UUID | None = None,
) -> RunnerConnection:
    return RunnerConnection(
        socket=_NullSocket(),  # type: ignore[arg-type]
        runner_id=runner_id or uuid.uuid4(),
        owner_id=owner,
        token_id=uuid.uuid4(),
        name="mika-local-macbook",
        projects=frozenset({uuid.UUID(project["id"])}) if project is not None else frozenset(),
        protocol_version=15,
    )


def _disconnected_card(
    client: TestClient,
    project: dict[str, Any],
    owner: uuid.UUID,
    **values: Any,
) -> dict[str, Any]:
    card = chain_card(client, project["id"], status="runner_disconnected")
    values.setdefault("runner_disconnected_at", utcnow())
    set_card(card["id"], requested_by_id=owner, **values)
    return card


def _card_state(client: TestClient, card: dict[str, Any]) -> TaskCard:
    async def work(session: Any) -> TaskCard:
        found = await session.get(TaskCard, uuid.UUID(card["id"]))
        assert found is not None
        return found

    return run_db(work)


def _runs(client: TestClient, card: dict[str, Any]) -> list[dict[str, Any]]:
    return client.get(f"/api/v1/cards/{card['id']}/runs").json()


def _retry_of(job_id: str) -> dict[int, uuid.UUID | None]:
    from sqlalchemy import select

    async def work(session: Any) -> dict[int, uuid.UUID | None]:
        rows = await session.scalars(select(AgentRun).where(AgentRun.job_id == uuid.UUID(job_id)))
        return {r.step_index: r.retry_of_run_id for r in rows}

    return run_db(work)


def _play_ready(client: TestClient) -> tuple[dict[str, Any], list[dict[str, Any]], dict[str, Any]]:
    """Planner succeeded in Doing; Coder is runnable on its own and Reviewer is the last step."""
    project = make_project(client)
    agents = make_chain(client, project["id"])
    card = chain_card(client, project["id"], "failed")
    add_card_run(card, 0, agents[0]["id"], "success", output="the plan")
    return project, agents, card


def _disconnect_play(
    card: dict[str, Any],
    agents: list[dict[str, Any]],
    owner: uuid.UUID,
    **values: Any,
) -> None:
    """Leaves the card as a Play interrupted by the loss of its runner, its isolated mark still set."""
    values.setdefault("runner_disconnected_at", utcnow())
    set_card(
        card["id"],
        status="runner_disconnected",
        requested_by_id=owner,
        isolated_step_index=1,
        isolated_agent_id=uuid.UUID(agents[1]["id"]),
        **values,
    )


def test_recent_cards_are_requeued_and_count_the_attempt(client: TestClient) -> None:
    project = make_project(client)
    owner = get_user().id
    card = _disconnected_card(client, project, owner)
    conn = _connection(owner, project)

    assert run_in_app(client, lambda _session: orchestrator.auto_resume_cards(conn)) == 1

    state = _card_state(client, card)
    assert (state.status, state.auto_resume_attempts) == (CardStatus.QUEUED, 1)
    assert state.auto_resume_window_started_at is not None
    assert state.queued_at is not None


def test_the_attempt_limit_stops_the_automatic_resume(client: TestClient) -> None:
    project = make_project(client)
    owner = get_user().id
    card = _disconnected_card(client, project, owner, auto_resume_attempts=3, auto_resume_window_started_at=utcnow())
    conn = _connection(owner, project)

    assert run_in_app(client, lambda _session: orchestrator.auto_resume_cards(conn)) == 0
    assert _card_state(client, card).status == CardStatus.RUNNER_DISCONNECTED


def test_an_old_disconnect_is_not_replayed(client: TestClient) -> None:
    project = make_project(client)
    owner = get_user().id
    old = utcnow() - timedelta(hours=25)
    card = _disconnected_card(client, project, owner, runner_disconnected_at=old)
    conn = _connection(owner, project)

    assert run_in_app(client, lambda _session: orchestrator.auto_resume_cards(conn)) == 0
    assert _card_state(client, card).status == CardStatus.RUNNER_DISCONNECTED


def test_an_expired_window_gives_the_card_a_new_round_of_attempts(client: TestClient) -> None:
    project = make_project(client)
    owner = get_user().id
    card = _disconnected_card(
        client,
        project,
        owner,
        auto_resume_attempts=3,
        auto_resume_window_started_at=utcnow() - timedelta(hours=25),
    )
    conn = _connection(owner, project)

    assert run_in_app(client, lambda _session: orchestrator.auto_resume_cards(conn)) == 1

    state = _card_state(client, card)
    # The counter restarts for the new window instead of staying stuck above the limit.
    assert (state.status, state.auto_resume_attempts) == (CardStatus.QUEUED, 1)


def test_cards_of_another_owner_or_project_and_without_the_agentic_flag_are_left_alone(
    client: TestClient,
) -> None:
    project = make_project(client)
    other_project = make_project(client, name="Other", repo_url="https://github.com/acme/other")
    owner = get_user().id
    mine = _disconnected_card(client, project, owner)
    other_owner = _disconnected_card(client, project, uuid.uuid4())
    other_project_card = _disconnected_card(client, other_project, owner)
    agentic_off = _disconnected_card(client, project, owner, agentic_execution=False)
    conn = _connection(owner, project)

    assert run_in_app(client, lambda _session: orchestrator.auto_resume_cards(conn)) == 1

    assert _card_state(client, mine).status == CardStatus.QUEUED
    for card in (other_owner, other_project_card, agentic_off):
        assert _card_state(client, card).status == CardStatus.RUNNER_DISCONNECTED


def test_a_card_of_an_archived_epic_is_not_requeued(client: TestClient) -> None:
    project = make_project(client)
    owner = get_user().id
    epic = make_epic(client, project["id"])
    [card] = make_epic_cards(client, project["id"], epic["id"], ["Task in archived epic"])
    set_card(
        card["id"],
        status="runner_disconnected",
        requested_by_id=owner,
        runner_disconnected_at=utcnow(),
    )

    async def archive(session: Any) -> None:
        found = await session.get(Epic, uuid.UUID(epic["id"]))
        assert found is not None
        found.archived_at = utcnow()
        found.archived_by = "admin"
        found.archive_reason = "test"

    run_db(archive)
    conn = _connection(owner, project)

    # The drain filters cards of archived epics: requeuing this one would leave it stuck in QUEUED.
    assert run_in_app(client, lambda _session: orchestrator.auto_resume_cards(conn)) == 0
    state = _card_state(client, card)
    assert (state.status, state.auto_resume_attempts) == (CardStatus.RUNNER_DISCONNECTED, 0)


def test_disabling_the_automatic_resume_keeps_the_manual_flow(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = make_project(client)
    owner = get_user().id
    card = _disconnected_card(client, project, owner)
    monkeypatch.setattr(get_settings(), "runner_auto_resume_max_attempts", 0)

    assert run_in_app(client, lambda _session: orchestrator.auto_resume_cards(_connection(owner, project))) == 0
    assert _card_state(client, card).status == CardStatus.RUNNER_DISCONNECTED


def test_a_reconnecting_machine_dispatches_the_resumed_card(client: TestClient) -> None:
    project = make_project(client)
    dev = make_agent(client, project["id"], name="Dev", skills=[])
    set_column_pipelines(client, project["id"], {"doing": ([{"agent_id": dev["id"]}], False)})
    card = _disconnected_card(client, project, get_user().id)

    with runner_online(client, project) as runner:
        [dispatch] = [m for m in sync_runner(runner) if m["type"] == "JOB_DISPATCH"]

    assert dispatch["task_id"] == card["id"]
    assert _card_state(client, card).status == CardStatus.RUNNING


def test_the_automatic_resume_links_the_new_run_to_the_interrupted_one(client: TestClient) -> None:
    from sqlalchemy import select

    project = make_project(client)
    dev = make_agent(client, project["id"], name="Dev", skills=[])
    set_column_pipelines(client, project["id"], {"doing": ([{"agent_id": dev["id"]}], False)})
    card = chain_card(client, project["id"], "runner_disconnected")
    old_job = add_card_run(card, 0, dev["id"], "failed")
    set_card(card["id"], requested_by_id=get_user().id, runner_disconnected_at=utcnow())

    def run_ids(job_id: uuid.UUID) -> dict[int, uuid.UUID]:
        async def work(session: Any) -> dict[int, uuid.UUID]:
            rows = await session.scalars(select(AgentRun).where(AgentRun.job_id == job_id))
            return {r.step_index: r.id for r in rows}

        return run_db(work)

    def retry_of(job_id: str) -> dict[int, uuid.UUID | None]:
        async def work(session: Any) -> dict[int, uuid.UUID | None]:
            rows = await session.scalars(select(AgentRun).where(AgentRun.job_id == uuid.UUID(job_id)))
            return {r.step_index: r.retry_of_run_id for r in rows}

        return run_db(work)

    old = run_ids(old_job)
    with runner_online(client, project) as runner:
        [dispatch] = [m for m in sync_runner(runner) if m["type"] == "JOB_DISPATCH"]
    # The resumed card runs "as a retry": its run points to the interrupted one of the same step.
    assert dispatch["task_id"] == card["id"]
    assert retry_of(dispatch["job_id"]) == {0: old[0]}


def test_a_manual_retry_frees_the_card_from_the_automatic_limit(client: TestClient) -> None:
    project = make_project(client)
    card = _disconnected_card(
        client,
        project,
        get_user().id,
        auto_resume_attempts=3,
        auto_resume_window_started_at=utcnow(),
    )

    response = client.post(f"/api/v1/cards/{card['id']}/retry")
    assert response.status_code == 200, response.text

    state = _card_state(client, card)
    assert (state.auto_resume_attempts, state.auto_resume_window_started_at) == (0, None)


def test_concurrent_reconnections_resume_the_card_once(client: TestClient) -> None:
    project = make_project(client)
    owner = get_user().id
    card = _disconnected_card(client, project, owner)
    first = _connection(owner, project)
    second = _connection(owner, project)

    async def resume_both() -> list[int]:
        return list(
            await asyncio.gather(
                orchestrator.auto_resume_cards(first),
                orchestrator.auto_resume_cards(second),
            )
        )

    assert client.portal is not None
    assert sorted(client.portal.call(resume_both)) == [0, 1]
    state = _card_state(client, card)
    assert (state.status, state.auto_resume_attempts) == (CardStatus.QUEUED, 1)


# ---------- interrupted Play ----------


def test_an_interrupted_play_resumes_only_its_step_after_the_runner_returns(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    project, agents, card = _play_ready(client)
    monkeypatch.setattr(get_settings(), "runner_reconnect_grace_seconds", 0)
    with runner_online(client, project) as runner:
        played = client.post(
            f"/api/v1/cards/{card['id']}/steps/1/run", json={"agent_id": agents[1]["id"]}
        )
        assert played.status_code == 200, played.text
        assert played.json()["status"] == "running"
        assert runner.receive_json()["type"] == "JOB_DISPATCH"
        sync_runner(runner)

    wait_for(lambda: client.get(f"/api/v1/cards/{card['id']}").json()["status"] == "runner_disconnected")
    lost = _card_state(client, card)
    assert lost.status == CardStatus.RUNNER_DISCONNECTED
    assert (lost.isolated_step_index, lost.isolated_agent_id) == (1, uuid.UUID(agents[1]["id"]))
    assert lost.resume_step_index is None

    with runner_online(client, project) as runner:
        dispatches = [m for m in sync_runner(runner) if m["type"] == "JOB_DISPATCH"]
        assert len(dispatches) == 1
        dispatch = dispatches[0]
        assert dispatch["task_id"] == card["id"]
        assert [(s["step_index"], s["agent_id"]) for s in dispatch["steps"]] == [(1, agents[1]["id"])]
        assert dispatch["previous_output"] == "the plan"
        runs = [r for r in _runs(client, card) if r["job_id"] == dispatch["job_id"]]
        assert [(r["step_index"], r["isolated"]) for r in runs] == [(1, True)]
        assert _retry_of(dispatch["job_id"]) == {1: None}
        state = _card_state(client, card)
        assert (state.status, state.resume_step_index, state.isolated_step_index) == (
            CardStatus.RUNNING,
            None,
            1,
        )
        assert state.auto_resume_attempts == 1


def test_automatic_resume_requeues_a_play_keeping_the_isolated_mark(client: TestClient) -> None:
    project, agents, card = _play_ready(client)
    owner = get_user().id
    _disconnect_play(card, agents, owner)

    assert run_in_app(client, lambda _session: orchestrator.auto_resume_cards(_connection(owner, project))) == 1

    state = _card_state(client, card)
    assert (state.status, state.resume_step_index) == (CardStatus.QUEUED, None)
    assert (state.isolated_step_index, state.isolated_agent_id) == (1, uuid.UUID(agents[1]["id"]))
    assert state.auto_resume_attempts == 1


def test_a_backend_restart_keeps_the_play_mark_while_the_card_is_disconnected(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    project, agents, card = _play_ready(client)
    owner = get_user().id
    monkeypatch.setattr(get_settings(), "runner_reconnect_grace_seconds", 0)
    set_card(
        card["id"],
        status="running",
        requested_by_id=owner,
        current_job_id=uuid.uuid4(),
        current_runner_id=uuid.uuid4(),
        current_runner_protocol_version=15,
        isolated_step_index=1,
        isolated_agent_id=uuid.UUID(agents[1]["id"]),
    )

    run_in_app(client, lambda _session: orchestrator.recover_after_restart())

    state = _card_state(client, card)
    assert state.status == CardStatus.RUNNER_DISCONNECTED
    assert state.last_error == "Server restarted during the job"
    assert (state.isolated_step_index, state.isolated_agent_id) == (1, uuid.UUID(agents[1]["id"]))


def test_expiring_a_lost_play_job_keeps_the_isolated_mark(client: TestClient) -> None:
    project, agents, card = _play_ready(client)
    owner = get_user().id
    runner_id = uuid.uuid4()
    job_id = uuid.uuid4()
    set_card(
        card["id"],
        status="running",
        requested_by_id=owner,
        current_job_id=job_id,
        current_runner_id=runner_id,
        current_runner_protocol_version=15,
        isolated_step_index=1,
        isolated_agent_id=uuid.UUID(agents[1]["id"]),
    )
    lost = _connection(owner, project, runner_id=runner_id)
    lost.active_jobs[job_id] = ActiveJob(
        JobKind.CARD, uuid.UUID(card["id"]), project_id=uuid.UUID(project["id"])
    )
    run_in_app(client, lambda _session: orchestrator.on_runner_lost(lost))
    assert _card_state(client, card).status == CardStatus.RUNNING

    reconnected = _connection(owner, project, runner_id=runner_id)
    assert run_in_app(client, lambda _session: orchestrator.adopt_jobs(reconnected)) == 0
    assert (
        run_in_app(
            client, lambda _session: orchestrator.expire_lost_jobs(runner_id, owner_id=owner)
        )
        == 1
    )
    state = _card_state(client, card)
    assert state.status == CardStatus.RUNNER_DISCONNECTED
    assert (state.isolated_step_index, state.isolated_agent_id) == (1, uuid.UUID(agents[1]["id"]))


def test_a_resumed_play_fails_with_chain_changed_without_advancing(
    client: TestClient,
) -> None:
    project, agents, card = _play_ready(client)
    _disconnect_play(card, agents, get_user().id)
    set_column_pipelines(
        client,
        project["id"],
        {"doing": ([{"agent_id": agents[0]["id"]}, {"agent_id": agents[2]["id"], "chain_previous": True}], False)},
    )

    with runner_online(client, project) as runner:
        assert [m for m in sync_runner(runner) if m["type"] == "JOB_DISPATCH"] == []

    state = _card_state(client, card)
    assert (state.status, state.column) == (CardStatus.FAILED, "doing")
    assert state.last_error is not None
    assert state.last_error.startswith("Não foi possível retomar a partir do agente 2: ")
    assert "A cadeia da coluna mudou" in state.last_error
    assert "Tentar novamente" in state.last_error
    assert (state.isolated_step_index, state.isolated_agent_id, state.resume_step_index) == (None, None, None)


# ---------- Play limit, manual retry and agentic flag ----------


def test_a_play_action_resets_the_auto_resume_limit(client: TestClient) -> None:
    project, agents, card = _play_ready(client)
    owner = get_user().id
    _disconnect_play(
        card,
        agents,
        owner,
        auto_resume_attempts=3,
        auto_resume_window_started_at=utcnow(),
    )

    response = client.post(
        f"/api/v1/cards/{card['id']}/steps/1/run", json={"agent_id": agents[1]["id"]}
    )
    assert response.status_code == 200, response.text

    state = _card_state(client, card)
    assert (state.status, state.isolated_step_index, state.isolated_agent_id) == (
        CardStatus.QUEUED,
        1,
        uuid.UUID(agents[1]["id"]),
    )
    assert state.resume_step_index is None
    assert (state.auto_resume_attempts, state.auto_resume_window_started_at) == (0, None)


def test_the_attempt_limit_stops_the_automatic_resume_of_a_play(client: TestClient) -> None:
    project, agents, card = _play_ready(client)
    owner = get_user().id
    _disconnect_play(
        card,
        agents,
        owner,
        auto_resume_attempts=3,
        auto_resume_window_started_at=utcnow(),
    )

    assert run_in_app(client, lambda _session: orchestrator.auto_resume_cards(_connection(owner, project))) == 0

    state = _card_state(client, card)
    assert (state.status, state.auto_resume_attempts) == (CardStatus.RUNNER_DISCONNECTED, 3)
    assert (state.isolated_step_index, state.isolated_agent_id) == (1, uuid.UUID(agents[1]["id"]))


def test_a_manual_retry_after_the_disconnect_clears_the_play_mark_and_runs_the_chain(
    client: TestClient,
) -> None:
    project, agents, card = _play_ready(client)
    _disconnect_play(
        card,
        agents,
        get_user().id,
        auto_resume_attempts=3,
        auto_resume_window_started_at=utcnow(),
    )

    response = client.post(f"/api/v1/cards/{card['id']}/retry")
    assert response.status_code == 200, response.text

    state = _card_state(client, card)
    assert (state.status, state.isolated_step_index, state.isolated_agent_id) == (CardStatus.QUEUED, None, None)
    assert state.resume_step_index is None
    assert (state.auto_resume_attempts, state.auto_resume_window_started_at) == (0, None)

    with runner_online(client, project) as runner:
        dispatches = [m for m in sync_runner(runner) if m["type"] == "JOB_DISPATCH"]
        assert len(dispatches) == 1
        dispatch = dispatches[0]
        assert [(s["step_index"], s["name"]) for s in dispatch["steps"]] == [
            (0, "Planner"),
            (1, "Coder"),
            (2, "Reviewer"),
        ]
        assert dispatch["previous_output"] is None
        runs = [r for r in _runs(client, card) if r["job_id"] == dispatch["job_id"]]
        assert [(r["step_index"], r["isolated"]) for r in runs] == [(0, False), (1, False), (2, False)]


def test_a_play_with_the_agentic_flag_off_is_not_resumed_automatically(client: TestClient) -> None:
    project, agents, card = _play_ready(client)
    owner = get_user().id
    _disconnect_play(card, agents, owner, agentic_execution=False)

    assert run_in_app(client, lambda _session: orchestrator.auto_resume_cards(_connection(owner, project))) == 0

    state = _card_state(client, card)
    assert (state.status, state.auto_resume_attempts) == (CardStatus.RUNNER_DISCONNECTED, 0)
    assert (state.isolated_step_index, state.isolated_agent_id) == (1, uuid.UUID(agents[1]["id"]))


def test_the_automatic_resume_restarts_the_chain_from_the_primary_model(client: TestClient) -> None:
    """Epic f80aaa16, D4: a machine lost past the grace during a fallback leaves no fallback state behind; the
    resumed card starts again from step 0 with the primary model and only the fallback spec (RF-10)."""
    project = make_project(client)
    model = client.post(
        "/api/v1/models", json={"title": "Gemini 4 Neon", "identifier": "gemini-4-neon", "harness": "agy"}
    ).json()
    dev = make_agent(client, project["id"], name="Dev", skills=[], fallback_model_id=model["id"])
    set_column_pipelines(client, project["id"], {"doing": ([{"agent_id": dev["id"]}], False)})
    card = _disconnected_card(client, project, get_user().id)

    with runner_online(client, project) as runner:
        [dispatch] = [m for m in sync_runner(runner) if m["type"] == "JOB_DISPATCH"]

    assert dispatch["task_id"] == card["id"]
    assert dispatch.get("previous_output") is None
    [step] = dispatch["steps"]
    assert (step["step_index"], step["harness"]) == (0, "claude")
    assert step["fallback"]["model"] == "gemini-4-neon"
