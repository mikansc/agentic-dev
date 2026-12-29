"""Protocol v23 (epic 04edd5a0, D5): context per step, with a round trip per step inside one job."""

import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import undefer

from app.models import AgentRun, AgentRunContext, AgentRunStatus, CardHandoff
from app.schemas.agents import StepSpec
from app.schemas.ws_messages import (
    CARD_CONTEXT_PROTOCOL_VERSION,
    MIN_RUNNER_PROTOCOL_VERSION,
    RUNNER_PROTOCOL_VERSION,
    AgentRunFinished,
    JobCancel,
    JobDispatch,
    StepContext,
    runner_message_adapter,
)
from app.services.orchestrator import OUTDATED_RUNNER_FOR_CARD
from tests.conftest import (
    make_agent,
    make_project,
    receive_until,
    run_db,
    runner_online,
    sync_runner,
)
from tests.test_websocket_protocol import register
from tests.test_handoff_dispatch import CONTENT, _contexts, _finish, _job_runs, _move, _setup, _versions


def test_versions() -> None:
    assert RUNNER_PROTOCOL_VERSION == 23
    assert CARD_CONTEXT_PROTOCOL_VERSION == 23
    assert MIN_RUNNER_PROTOCOL_VERSION == 19  # only card jobs need 23


def test_step_spec_drops_the_chain_and_carries_the_run_and_the_manifest() -> None:
    spec = StepSpec(step_index=0, agent_id=uuid.uuid4(), version=1, name="A", prompt="p", produces=True)
    data = spec.model_dump(mode="json")
    assert "chain_previous" not in data
    assert data["agent_run_id"] is None and data["context_manifest"] is None and data["produces"] is True


def test_step_context_message_shape() -> None:
    task, job, run = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    data = StepContext(task_id=task, job_id=job, step_index=1, agent_run_id=run, context_text="x").model_dump(mode="json")
    assert data == {
        "type": "STEP_CONTEXT",
        "task_id": str(task),
        "job_id": str(job),
        "step_index": 1,
        "agent_run_id": str(run),
        "context_text": "x",
        "platform_notices": [],
    }


def test_job_cancel_carries_the_reason_only_when_set() -> None:
    task, job = uuid.uuid4(), uuid.uuid4()
    assert set(JobCancel(task_id=task, job_id=job).model_dump(mode="json")) == {"type", "task_id", "job_id"}
    data = JobCancel(task_id=task, job_id=job, reason="HANDOFF_INVALID", error="x").model_dump(mode="json")
    assert (data["reason"], data["error"]) == ("HANDOFF_INVALID", "x")


def test_agent_run_finished_carries_the_run_id_and_ignores_the_removed_fields() -> None:
    run = uuid.uuid4()
    msg = runner_message_adapter.validate_python(
        {
            "type": "AGENT_RUN_FINISHED",
            "job_id": str(uuid.uuid4()),
            "step_index": 0,
            "status": "success",
            "agent_run_id": str(run),
            "chained_input": "old",
            "handoff_chars": 5,
        }
    )
    assert isinstance(msg, AgentRunFinished) and msg.agent_run_id == run
    assert not hasattr(msg, "chained_input") and not hasattr(msg, "handoff_chars")


def test_job_dispatch_has_no_legacy_fields() -> None:
    assert not {"previous_output", "produce_handoff", "handoff"} & JobDispatch.model_fields.keys()


def _finish_step(runner: Any, dispatch: dict[str, Any], index: int, **extra: Any) -> None:
    step = dispatch["steps"][index]
    runner.send_json(
        {
            "type": "AGENT_RUN_FINISHED",
            "job_id": dispatch["job_id"],
            "step_index": step["step_index"],
            "agent_run_id": step["agent_run_id"],
            "status": "success",
            "output": "ok",
            **extra,
        }
    )


def test_a_runner_below_23_keeps_the_card_queued_with_a_notice(client: TestClient) -> None:
    project, card = _setup(client, {})
    with client.websocket_connect("/ws/runners") as runner:
        register(runner, project["runner_token"], protocol_version=22)
        assert client.post(f"/api/v1/cards/{card['id']}/move", json={"column": "doing"}).status_code == 200
        assert [m for m in sync_runner(runner) if m["type"] == "JOB_DISPATCH"] == []
    stored = client.get(f"/api/v1/cards/{card['id']}").json()
    assert stored["status"] == "queued"
    assert stored["last_error"] == OUTDATED_RUNNER_FOR_CARD and "protocolo 23" in stored["last_error"]


def test_the_chain_runs_in_one_job_and_each_step_gets_the_latest_context(client: TestClient) -> None:
    project, card = _setup(client, {"doing": {"handoff_produces": True, "handoff_consumes": True}}, agents=("doing",))
    with runner_online(client, project) as runner:
        doing = _move(client, runner, card, "doing")
        assert doing is not None and doing["context_text"] is None
        assert [s["step_index"] for s in doing["steps"]] == [0, 1]
        assert [s["produces"] for s in doing["steps"]] == [False, True]
        _finish_step(runner, doing, 0)
        first = receive_until(runner, "STEP_CONTEXT")
        # The first agent delivered nothing: the second receives no context, but still its answer and registry row.
        assert (first["step_index"], first["agent_run_id"], first["context_text"]) == (
            1, doing["steps"][1]["agent_run_id"], None
        )
        _finish_step(runner, doing, 1, handoff=CONTENT)
        runner.send_json({"type": "JOB_FINISHED", "task_id": card["id"], "job_id": doing["job_id"], "status": "success"})
        sync_runner(runner)
    assert _versions(card["id"]) == [("doing", 1, "agent")]
    assert len({r.job_id for r in _job_runs(doing["job_id"])}) == 1


def test_a_producer_in_the_middle_saves_its_version_and_the_next_step_receives_it(client: TestClient) -> None:
    project, card = _setup(client, {"doing": {"handoff_produces": True, "handoff_consumes": True}}, agents=("doing",))
    # Without the column default, the first agent produces when its manifest says so.
    agents = client.get(f"/api/v1/projects/{project['id']}/agents").json()
    first = next(a for a in agents if a["name"] == "doing-first")
    manifest = {**first["context_manifest"], "produce": {"default_fields": ["summary", "decisions", "pending", "risks"]}}
    assert client.patch(f"/api/v1/projects/{project['id']}/agents/{first['id']}", json={"context_manifest": manifest}).status_code == 200
    with runner_online(client, project) as runner:
        doing = _move(client, runner, card, "doing")
        assert doing is not None and [s["produces"] for s in doing["steps"]] == [True, True]
        _finish_step(runner, doing, 0, handoff=CONTENT)
        reply = receive_until(runner, "STEP_CONTEXT")
        assert "Built the login" in reply["context_text"]
        assert _versions(card["id"]) == [("doing", 1, "agent")]
        saved = run_db(_latest_handoff(card["id"]))
        assert saved.agent_name == "doing-first" and saved.step_index == 0


def _latest_handoff(card_id: str) -> Any:
    async def work(session: AsyncSession) -> CardHandoff:
        row = await session.scalar(
            select(CardHandoff).where(CardHandoff.card_id == uuid.UUID(card_id)).order_by(CardHandoff.seq.desc())
        )
        assert row is not None
        return row

    return work


def test_a_producer_without_a_usable_handoff_fails_the_run_and_the_card_and_cancels_the_job(client: TestClient) -> None:
    project, card = _setup(client, {"doing": {"handoff_produces": True}}, agents=("doing",))
    with runner_online(client, project) as runner:
        doing = _move(client, runner, card, "doing")
        assert doing is not None
        _finish_step(runner, doing, 0)
        receive_until(runner, "STEP_CONTEXT")
        _finish_step(runner, doing, 1, handoff=None, output="")
        cancel = receive_until(runner, "JOB_CANCEL")
        # Whatever the runner reports next about the cancelled job does not change the card.
        runner.send_json({"type": "JOB_FINISHED", "task_id": card["id"], "job_id": doing["job_id"], "status": "cancelled"})
        sync_runner(runner)
    assert cancel["reason"] == "HANDOFF_INVALID" and cancel["job_id"] == doing["job_id"]
    stored = client.get(f"/api/v1/cards/{card['id']}").json()
    assert stored["status"] == "failed" and "não entregou um handoff válido" in stored["last_error"]
    assert cancel["error"] == stored["last_error"]
    last = _job_runs(doing["job_id"])[-1]
    assert last.status == AgentRunStatus.FAILED and (last.error or "").startswith("Invalid handoff:")
    assert _versions(card["id"]) == []


def test_a_resent_agent_run_finished_gets_the_recorded_context_again(client: TestClient) -> None:
    project, card = _setup(client, {"doing": {"handoff_produces": True, "handoff_consumes": True}}, agents=("doing",))
    with runner_online(client, project) as runner:
        doing = _move(client, runner, card, "doing")
        assert doing is not None
        _finish_step(runner, doing, 0)
        first = receive_until(runner, "STEP_CONTEXT")
        _finish_step(runner, doing, 0)  # the runner reconnected and resends it (D10)
        again = receive_until(runner, "STEP_CONTEXT")
        sync_runner(runner)
    assert again == first
    runs = _job_runs(doing["job_id"])
    assert [r.status for r in runs] == [AgentRunStatus.SUCCESS, AgentRunStatus.PENDING]
    assert len(_contexts([r.id for r in runs])) == 2  # one registry row per run, never two


def test_the_handoff_stays_when_the_next_step_fails(client: TestClient) -> None:
    project, card = _setup(client, {"doing": {"handoff_produces": True}}, agents=("doing",))
    agents = client.get(f"/api/v1/projects/{project['id']}/agents").json()
    first = next(a for a in agents if a["name"] == "doing-first")
    manifest = {**first["context_manifest"], "produce": {"default_fields": ["summary", "decisions", "pending", "risks"]}}
    assert client.patch(f"/api/v1/projects/{project['id']}/agents/{first['id']}", json={"context_manifest": manifest}).status_code == 200
    with runner_online(client, project) as runner:
        doing = _move(client, runner, card, "doing")
        assert doing is not None
        _finish_step(runner, doing, 0, handoff=CONTENT)
        receive_until(runner, "STEP_CONTEXT")
        runner.send_json(
            {
                "type": "AGENT_RUN_FINISHED",
                "job_id": doing["job_id"],
                "step_index": 1,
                "agent_run_id": doing["steps"][1]["agent_run_id"],
                "status": "failed",
                "error": "boom",
            }
        )
        runner.send_json({"type": "JOB_FINISHED", "task_id": card["id"], "job_id": doing["job_id"], "status": "failed", "error": "boom"})
        sync_runner(runner)
    assert _versions(card["id"]) == [("doing", 1, "agent")]
    assert client.get(f"/api/v1/cards/{card['id']}").json()["status"] == "failed"


@pytest.mark.parametrize("step", [0, 1])
def test_every_run_has_exactly_one_immutable_registry_row(client: TestClient, step: int) -> None:
    project, card = _setup(client, {"doing": {"handoff_produces": True, "handoff_consumes": True}}, agents=("doing",))
    with runner_online(client, project) as runner:
        doing = _move(client, runner, card, "doing")
        assert doing is not None
        sent = _finish(runner, card, doing, handoff=CONTENT)
    del sent
    runs = _job_runs(doing["job_id"])
    contexts = _contexts([r.id for r in runs])
    assert set(contexts) == {r.id for r in runs}
    assert contexts[runs[step].id].chars == len(contexts[runs[step].id].text or "")
