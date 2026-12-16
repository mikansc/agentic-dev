"""Agent verdict on card dispatches (feature 039: US1 stop-by-verdict, US2 outcome/reason).

Mirrors `test_handoff_dispatch.py`'s socket helpers. The runner reports `AGENT_RUN_FINISHED`
(`status=failed`, `error=reason`, `outcome="error"`, `outcome_reason=reason`) and then a failed
`JOB_FINISHED`; the cloud runs the existing failure path and records the outcome.
"""

import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AgentRun, AgentRunStatus
from app.schemas.ws_messages import AgentRunFinished
from app.services.orchestrator import _derive_run_outcome
from tests.conftest import (
    make_agent,
    make_project,
    run_db,
    runner_online,
    set_column_pipelines,
    sync_runner,
)

REASON = "teste de trava"


def _setup(client: TestClient, *, auto_advance: tuple[str, ...] = ()) -> tuple[dict[str, Any], dict[str, Any]]:
    project = make_project(client)
    first = make_agent(client, project["id"], name="First")
    second = make_agent(client, project["id"], name="Second")
    steps = [{"agent_id": first["id"]}, {"agent_id": second["id"]}]
    set_column_pipelines(client, project["id"], {"doing": (steps, "doing" in auto_advance)})
    card = client.post(f"/api/v1/projects/{project['id']}/cards", json={"title": "Login"}).json()
    return project, card


def _move(client: TestClient, runner: Any, card: dict[str, Any], column: str) -> dict[str, Any] | None:
    assert client.post(f"/api/v1/cards/{card['id']}/move", json={"column": column}).status_code == 200
    sent = [m for m in sync_runner(runner) if m["type"] == "JOB_DISPATCH"]
    return sent[0] if sent else None


def _step(runner: Any, dispatch: dict[str, Any], index: int, **extra: Any) -> None:
    runner.send_json(
        {
            "type": "AGENT_RUN_FINISHED",
            "job_id": dispatch["job_id"],
            "step_index": index,
            "status": "success",
            "output": "ok",
            **extra,
        }
    )


def _finish_job(
    runner: Any, card: dict[str, Any], dispatch: dict[str, Any], *, status: str, error: str | None = None
) -> list[dict[str, Any]]:
    message: dict[str, Any] = {
        "type": "JOB_FINISHED",
        "task_id": card["id"],
        "job_id": dispatch["job_id"],
        "status": status,
    }
    if error is not None:
        message["error"] = error
    runner.send_json(message)
    return sync_runner(runner)


# ---------- US1: the error verdict stops the chain and fails the card ----------


def test_error_verdict_fails_card_skips_pending_and_blocks_auto_advance(client: TestClient) -> None:
    project, card = _setup(client, auto_advance=("doing",))
    with runner_online(client, project) as runner:
        dispatch = _move(client, runner, card, "doing")
        assert dispatch is not None
        # Step 0 declared an error verdict: the runner reports it failed and skips the rest.
        _step(runner, dispatch, 0, status="failed", error=REASON, outcome="error", outcome_reason=REASON)
        sent = _finish_job(runner, card, dispatch, status="failed", error=REASON)

    stored = client.get(f"/api/v1/cards/{card['id']}").json()
    assert (stored["column"], stored["status"], stored["last_error"]) == ("doing", "failed", REASON)
    # auto_advance is on, but a failed job never advances (FR-008).
    assert [m for m in sent if m["type"] == "JOB_DISPATCH"] == []

    runs = client.get(f"/api/v1/cards/{card['id']}/runs").json()
    by_index = {r["step_index"]: r for r in runs}
    assert (by_index[0]["status"], by_index[0]["outcome"], by_index[0]["outcome_reason"]) == ("failed", "error", REASON)
    assert (by_index[1]["status"], by_index[1]["outcome"], by_index[1]["outcome_reason"]) == ("skipped", None, None)

    # A failed card is retryable as usual (FR-008).
    assert client.post(f"/api/v1/cards/{card['id']}/retry").status_code == 200


# ---------- US2: the derivation table (data-model.md) ----------


def _finished(**kwargs: Any) -> AgentRunFinished:
    base: dict[str, Any] = {
        "type": "AGENT_RUN_FINISHED",
        "job_id": uuid.uuid4(),
        "step_index": 0,
        "status": "success",
    }
    return AgentRunFinished.model_validate({**base, **kwargs})


@pytest.mark.parametrize(
    ("status", "extra", "expected"),
    [
        ("failed", {"outcome": "error", "outcome_reason": "boom", "error": "boom"}, ("error", "boom")),
        ("failed", {"outcome": "error", "error": "boom"}, ("error", "Agent declared error without a reason")),
        ("success", {"outcome": "success", "outcome_reason": "all green"}, ("success", "all green")),
        ("success", {"outcome": "success"}, ("success", None)),
        ("success", {}, ("success", None)),
        ("failed", {"error": "technical failure"}, ("error", "technical failure")),
        ("cancelled", {}, (None, None)),
    ],
)
def test_derivation_table(status: str, extra: dict[str, Any], expected: tuple[str | None, str | None]) -> None:
    outcome, reason = _derive_run_outcome(AgentRunStatus(status), _finished(status=status, **extra))
    assert ((outcome.value if outcome else None), reason) == expected


def test_status_wins_over_a_declared_success_on_a_failed_run() -> None:
    msg = _finished(status="failed", outcome="success", outcome_reason="ignored", error="technical failure")
    outcome, reason = _derive_run_outcome(AgentRunStatus.FAILED, msg)
    assert outcome is not None and outcome.value == "error"
    assert reason == "technical failure"


def test_reason_is_truncated_to_500() -> None:
    outcome, reason = _derive_run_outcome(
        AgentRunStatus.FAILED, _finished(status="failed", outcome="error", outcome_reason="x" * 800)
    )
    assert outcome is not None and outcome.value == "error"
    assert reason is not None and len(reason) == 500


# ---------- US2: REST and chain expose the fields, legacy rows serialize ----------


def test_runs_and_chain_expose_outcome_and_reason(client: TestClient) -> None:
    project, card = _setup(client)
    with runner_online(client, project) as runner:
        dispatch = _move(client, runner, card, "doing")
        assert dispatch is not None
        _step(runner, dispatch, 0, outcome="success")
        _step(runner, dispatch, 1, outcome="success", outcome_reason="done clean")
        _finish_job(runner, card, dispatch, status="success")

    runs = client.get(f"/api/v1/cards/{card['id']}/runs").json()
    by_index = {r["step_index"]: r for r in runs}
    assert (by_index[0]["outcome"], by_index[0]["outcome_reason"]) == ("success", None)
    assert (by_index[1]["outcome"], by_index[1]["outcome_reason"]) == ("success", "done clean")

    chain = client.get(f"/api/v1/cards/{card['id']}/chain").json()
    latest = chain["steps"][1]["latest_run"]
    assert (latest["outcome"], latest["outcome_reason"]) == ("success", "done clean")


def test_pre_0039_rows_with_null_outcome_serialize_without_error(client: TestClient) -> None:
    project, card = _setup(client)
    with runner_online(client, project) as runner:
        dispatch = _move(client, runner, card, "doing")
        assert dispatch is not None
        _step(runner, dispatch, 0, outcome="success")
        _finish_job(runner, card, dispatch, status="success")

    # Simulate a row created before the migration: both columns NULL (FR-011).
    async def null_outcome(session: AsyncSession) -> None:
        run = await session.scalar(
            select(AgentRun).where(AgentRun.job_id == uuid.UUID(str(dispatch["job_id"])), AgentRun.step_index == 0)
        )
        assert run is not None
        run.outcome = None
        run.outcome_reason = None
        await session.commit()

    run_db(null_outcome)
    runs = client.get(f"/api/v1/cards/{card['id']}/runs").json()
    row = next(r for r in runs if r["step_index"] == 0)
    assert row["outcome"] is None and row["outcome_reason"] is None
