import time
import uuid
from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient
from starlette.testclient import WebSocketTestSession
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.websockets import WebSocketDisconnect

from app.core.config import get_settings
from app.services.sessions import SESSION_COOKIE
from app.main import create_app
from app.models import TaskCard
from app.schemas.agents import StepSpec
from app.schemas.ws_messages import (
    RUNNER_PROTOCOL_VERSION,
    DiscoverFinished,
    JobCancel,
    JobDispatch,
    LogStreamMsg,
    runner_message_adapter,
)
from app.services.connection_manager import manager
from tests.conftest import AGENT, make_project, put_inline_pipeline, run_db, sign_in


def register(ws: WebSocketTestSession, token: str, name: str = "dev-laptop") -> dict[str, Any]:
    ws.send_json(
        {
            "type": "RUNNER_REGISTER",
            "token": token,
            "runner_name": name,
            "system_info": {"os": "darwin"},
            "protocol_version": 6,
        }
    )
    reply = ws.receive_json()
    assert reply["type"] == "RUNNER_REGISTERED", reply
    assert ws.receive_json()["type"] == "WORKTREE_SYNC"
    return reply


def receive_until(ws: WebSocketTestSession, predicate: Callable[[dict[str, Any]], bool], limit: int = 20) -> dict[str, Any]:
    for _ in range(limit):
        msg = ws.receive_json()
        if predicate(msg):
            return msg
    raise AssertionError("expected message not received")


def card_event(status: str, column: str | None = None) -> Callable[[dict[str, Any]], bool]:
    def check(msg: dict[str, Any]) -> bool:
        return (
            msg["type"] == "CARD_UPDATED"
            and msg["card"]["status"] == status
            and (column is None or msg["card"]["column"] == column)
        )

    return check


def wait_for(check: Callable[[], bool], timeout: float = 5.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if check():
            return
        time.sleep(0.05)
    raise AssertionError("condition not met in time")


def setup_board(client: TestClient, columns: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """Project with the given column pipelines and one card in Backlog."""
    project = make_project(client)
    put_inline_pipeline(client, project["id"], columns=columns)
    delivery = client.post(f"/api/v1/projects/{project['id']}/deliveries", json={"title": "D"}).json()
    card = client.post(f"/api/v1/deliveries/{delivery['id']}/cards", json={"title": "Setup auth"}).json()
    return project, card


def test_invalid_token_is_rejected(client: TestClient) -> None:
    make_project(client)
    with client.websocket_connect("/ws/runners") as ws:
        ws.send_json({"type": "RUNNER_REGISTER", "token": "proj_tok_wrong", "runner_name": "x", "protocol_version": 6})
        assert ws.receive_json() == {"type": "ERROR", "detail": "Invalid runner token"}
        with pytest.raises(WebSocketDisconnect):
            ws.receive_json()


def test_outdated_runner_protocol_is_refused(client: TestClient) -> None:
    project = make_project(client)
    with client.websocket_connect("/ws/runners") as ws:
        # Protocol 1 runners do not send `protocol_version` and would ignore the `steps` of a dispatch.
        ws.send_json({"type": "RUNNER_REGISTER", "token": project["runner_token"], "runner_name": "old"})
        assert ws.receive_json() == {
            "type": "ERROR",
            "detail": "Runner outdated: upgrade agentic-runner (protocol 6 required)",
        }
        with pytest.raises(WebSocketDisconnect) as closed:
            ws.receive_json()
        assert closed.value.code == 4426
    assert client.get(f"/api/v1/projects/{project['id']}").json()["runner_online"] is False


def test_protocol_2_runner_is_refused(client: TestClient) -> None:
    """v2 runners would ignore `previous_output` and run a restarted chained step without its input."""
    project = make_project(client)
    with client.websocket_connect("/ws/runners") as ws:
        ws.send_json(
            {"type": "RUNNER_REGISTER", "token": project["runner_token"], "runner_name": "old", "protocol_version": 2}
        )
        assert ws.receive_json()["detail"] == "Runner outdated: upgrade agentic-runner (protocol 6 required)"
        with pytest.raises(WebSocketDisconnect) as closed:
            ws.receive_json()
        assert closed.value.code == 4426


def test_protocol_4_runner_is_refused(client: TestClient) -> None:
    """v4 runners would ignore the column handoff: producing columns would always fail (feature 027)."""
    project = make_project(client)
    with client.websocket_connect("/ws/runners") as ws:
        ws.send_json(
            {"type": "RUNNER_REGISTER", "token": project["runner_token"], "runner_name": "old", "protocol_version": 4}
        )
        assert ws.receive_json()["detail"] == "Runner outdated: upgrade agentic-runner (protocol 6 required)"
        with pytest.raises(WebSocketDisconnect) as closed:
            ws.receive_json()
        assert closed.value.code == 4426


def test_protocol_3_runner_is_refused(client: TestClient) -> None:
    """v3 runners would take a DISCOVER_DISPATCH for a stage job (feature 019, R2)."""
    project = make_project(client)
    with client.websocket_connect("/ws/runners") as ws:
        ws.send_json(
            {"type": "RUNNER_REGISTER", "token": project["runner_token"], "runner_name": "old", "protocol_version": 3}
        )
        assert ws.receive_json()["detail"] == "Runner outdated: upgrade agentic-runner (protocol 6 required)"
        with pytest.raises(WebSocketDisconnect) as closed:
            ws.receive_json()
        assert closed.value.code == 4426


def test_protocol_6_runner_is_accepted(client: TestClient) -> None:
    project = make_project(client)
    with client.websocket_connect("/ws/runners") as ws:
        assert register(ws, project["runner_token"])["project_id"] == project["id"]
    assert RUNNER_PROTOCOL_VERSION == 6


def test_discover_finished_is_parsed_by_the_runner_union() -> None:
    job, idea, turn = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    msg = runner_message_adapter.validate_python(
        {
            "type": "DISCOVER_FINISHED",
            "job_id": str(job),
            "idea_id": str(idea),
            "turn_id": str(turn),
            "status": "success",
            "output": '{"type":"text","text":"Oi"}',
            "session_id": "abc",
        }
    )
    assert isinstance(msg, DiscoverFinished)
    assert (msg.job_id, msg.idea_id, msg.turn_id, msg.session_id) == (job, idea, turn, "abc")
    assert (msg.error, msg.session_reset) == (None, False)


def test_job_cancel_without_task_id() -> None:
    job = uuid.uuid4()
    assert JobCancel(task_id=None, job_id=job).model_dump(mode="json") == {
        "type": "JOB_CANCEL",
        "task_id": None,
        "job_id": str(job),
    }


def test_log_stream_accepts_idea_id() -> None:
    idea, job = uuid.uuid4(), uuid.uuid4()
    msg = runner_message_adapter.validate_python(
        {"type": "LOG_STREAM", "job_id": str(job), "idea_id": str(idea), "stream": "system", "chunk": "fetch failed"}
    )
    assert isinstance(msg, LogStreamMsg)
    assert (msg.idea_id, msg.job_id, msg.task_id, msg.delivery_id) == (idea, job, None, None)


def test_job_dispatch_carries_previous_output_and_partial_steps() -> None:
    step = StepSpec(step_index=1, agent_id=uuid.uuid4(), version=2, name="Coder", prompt="Code", chain_previous=True)
    base = {
        "task_id": uuid.uuid4(),
        "job_id": uuid.uuid4(),
        "column": "doing",
        "branch_name": "feature/x",
        "base_branch": "main",
        "title": "T",
        "description": "",
        "steps": [step],
    }
    assert JobDispatch(**base).model_dump(mode="json")["previous_output"] is None
    dumped = JobDispatch(**base, previous_output="plan").model_dump(mode="json")
    assert dumped["previous_output"] == "plan"
    assert [s["step_index"] for s in dumped["steps"]] == [1]


def test_first_message_must_be_register(client: TestClient) -> None:
    with client.websocket_connect("/ws/runners") as ws:
        ws.send_json({"type": "HEARTBEAT"})
        assert ws.receive_json()["type"] == "ERROR"


def test_revoked_token_is_rejected(client: TestClient) -> None:
    project = make_project(client)
    client.post(f"/api/v1/projects/{project['id']}/runner-token")
    with client.websocket_connect("/ws/runners") as ws:
        ws.send_json(
            {"type": "RUNNER_REGISTER", "token": project["runner_token"], "runner_name": "x", "protocol_version": 6}
        )
        assert ws.receive_json()["detail"] == "Invalid runner token"


def test_runner_registration_notifies_clients(client: TestClient) -> None:
    project = make_project(client)
    with client.websocket_connect(f"/ws/clients?project_id={project['id']}") as browser:
        assert browser.receive_json() == {
            "type": "RUNNER_STATUS",
            "project_id": project["id"],
            "online": False,
            "runners": [],
        }
        with client.websocket_connect("/ws/runners") as runner:
            reply = register(runner, project["runner_token"])
            assert reply["project_id"] == project["id"]
            status = browser.receive_json()
            assert status["type"] == "RUNNER_STATUS" and status["online"] is True
            assert status["runners"] == ["dev-laptop"]
            assert client.get(f"/api/v1/projects/{project['id']}").json()["runner_online"] is True
            runner.send_json({"type": "HEARTBEAT"})
            assert runner.receive_json() == {"type": "HEARTBEAT_ACK"}
        assert browser.receive_json()["online"] is False


def test_move_to_doing_dispatches_job_streams_logs_and_auto_advances(client: TestClient) -> None:
    project, card = setup_board(
        client,
        {"doing": {"agents": [AGENT], "auto_advance": True}, "review": {"agents": [{"name": "Reviewer"}]}},
    )
    with (
        client.websocket_connect(f"/ws/clients?project_id={project['id']}") as browser,
        client.websocket_connect("/ws/runners") as runner,
    ):
        register(runner, project["runner_token"])
        moved = client.post(f"/api/v1/cards/{card['id']}/move", json={"column": "doing"}).json()
        assert moved["status"] == "running"
        assert moved["branch_name"].startswith("feature/")

        dispatch = runner.receive_json()
        assert dispatch["type"] == "JOB_DISPATCH"
        assert dispatch["task_id"] == card["id"]
        assert dispatch["column"] == "doing"
        assert dispatch["base_branch"] == "main"
        assert [s["name"] for s in dispatch["steps"]] == ["Backend Senior Developer"]
        job_id = dispatch["job_id"]

        runner.send_json(
            {"type": "LOG_STREAM", "task_id": card["id"], "job_id": job_id, "stream": "stdout", "chunk": "pytest ok\n"}
        )
        log = receive_until(browser, lambda m: m["type"] == "LOG_STREAM")
        assert log["chunk"] == "pytest ok\n" and log["task_id"] == card["id"]

        runner.send_json(
            {"type": "JOB_FINISHED", "task_id": card["id"], "job_id": job_id, "status": "success", "commit_hash": "a1b2c3d4"}
        )
        # Auto-advance moves the card to Review, whose agents dispatch with the PR action.
        review_dispatch = runner.receive_json()
        assert review_dispatch["type"] == "JOB_DISPATCH"
        assert review_dispatch["column"] == "review"
        assert review_dispatch["actions"] == ["ensure_pull_request"]
        assert review_dispatch["branch_name"] == moved["branch_name"]
        receive_until(browser, card_event("running", "review"))

    stored = client.get(f"/api/v1/cards/{card['id']}").json()
    assert stored["column"] == "review"
    assert stored["commit_hash"] == "a1b2c3d4"
    logs = client.get(f"/api/v1/cards/{card['id']}/logs").json()
    assert [entry["chunk"] for entry in logs] == ["pytest ok\n"]


def test_success_without_auto_advance_stays_ready_for_review(client: TestClient) -> None:
    project, card = setup_board(client, {"doing": {"agents": [AGENT], "auto_advance": False}})
    with client.websocket_connect("/ws/runners") as runner:
        register(runner, project["runner_token"])
        client.post(f"/api/v1/cards/{card['id']}/move", json={"column": "doing"})
        job = runner.receive_json()
        runner.send_json({"type": "JOB_FINISHED", "task_id": card["id"], "job_id": job["job_id"], "status": "success"})
        runner.send_json({"type": "HEARTBEAT"})
        runner.receive_json()
    stored = client.get(f"/api/v1/cards/{card['id']}").json()
    assert (stored["column"], stored["status"]) == ("doing", "ready_for_review")


def test_failed_job_does_not_advance(client: TestClient) -> None:
    project, card = setup_board(client, {"doing": {"agents": [AGENT], "auto_advance": True}})
    with client.websocket_connect("/ws/runners") as runner:
        register(runner, project["runner_token"])
        client.post(f"/api/v1/cards/{card['id']}/move", json={"column": "doing"})
        job = runner.receive_json()
        runner.send_json(
            {
                "type": "JOB_FINISHED",
                "task_id": card["id"],
                "job_id": job["job_id"],
                "status": "failed",
                "error": "3 tests failed",
            }
        )
        runner.send_json({"type": "HEARTBEAT"})
        runner.receive_json()
        stored = client.get(f"/api/v1/cards/{card['id']}").json()
        assert (stored["column"], stored["status"], stored["last_error"]) == ("doing", "failed", "3 tests failed")

        # Retry re-dispatches in the same column.
        assert client.post(f"/api/v1/cards/{card['id']}/retry").json()["status"] == "running"
        assert runner.receive_json()["type"] == "JOB_DISPATCH"


def test_card_is_queued_until_runner_connects(client: TestClient) -> None:
    project, card = setup_board(client, {"doing": {"agents": [AGENT]}})
    assert client.post(f"/api/v1/cards/{card['id']}/move", json={"column": "doing"}).json()["status"] == "queued"
    with client.websocket_connect("/ws/runners") as runner:
        register(runner, project["runner_token"])
        dispatch = runner.receive_json()
        assert dispatch["type"] == "JOB_DISPATCH" and dispatch["task_id"] == card["id"]


def test_moving_running_card_requires_confirmation(client: TestClient) -> None:
    project, card = setup_board(client, {"doing": {"agents": [AGENT]}})
    with client.websocket_connect("/ws/runners") as runner:
        register(runner, project["runner_token"])
        client.post(f"/api/v1/cards/{card['id']}/move", json={"column": "doing"})
        job = runner.receive_json()

        conflict = client.post(f"/api/v1/cards/{card['id']}/move", json={"column": "review"})
        assert conflict.status_code == 409 and conflict.json()["code"] == "job_running"

        forced = client.post(f"/api/v1/cards/{card['id']}/move", json={"column": "review", "force": True}).json()
        assert forced["column"] == "review"
        cancel = runner.receive_json()
        assert cancel == {"type": "JOB_CANCEL", "task_id": card["id"], "job_id": job["job_id"]}

        # A late result of the cancelled job must not affect the card.
        runner.send_json({"type": "JOB_FINISHED", "task_id": card["id"], "job_id": job["job_id"], "status": "success"})
        runner.send_json({"type": "HEARTBEAT"})
        runner.receive_json()
    assert client.get(f"/api/v1/cards/{card['id']}").json()["column"] == "review"


def test_runner_disconnect_marks_running_card(client: TestClient) -> None:
    project, card = setup_board(client, {"doing": {"agents": [AGENT]}})
    with client.websocket_connect("/ws/runners") as runner:
        register(runner, project["runner_token"])
        client.post(f"/api/v1/cards/{card['id']}/move", json={"column": "doing"})
        runner.receive_json()
    wait_for(lambda: client.get(f"/api/v1/cards/{card['id']}").json()["status"] == "runner_disconnected")

    with client.websocket_connect("/ws/runners") as runner:
        register(runner, project["runner_token"])
        assert client.post(f"/api/v1/cards/{card['id']}/retry").json()["status"] == "running"
        assert runner.receive_json()["type"] == "JOB_DISPATCH"


def test_heartbeat_timeout_marks_runner_disconnected(client: TestClient) -> None:
    get_settings().heartbeat_timeout_seconds = 0.5
    project, card = setup_board(client, {"doing": {"agents": [AGENT]}})
    with client.websocket_connect("/ws/runners") as runner:
        register(runner, project["runner_token"])
        client.post(f"/api/v1/cards/{card['id']}/move", json={"column": "doing"})
        runner.receive_json()
        wait_for(lambda: client.get(f"/api/v1/cards/{card['id']}").json()["status"] == "runner_disconnected")
        assert client.get(f"/api/v1/projects/{project['id']}").json()["runner_online"] is False


def test_production_archives_card(client: TestClient) -> None:
    project, card = setup_board(client, {})
    for column in ("todo", "doing", "review", "staging"):
        assert client.post(f"/api/v1/cards/{card['id']}/move", json={"column": column}).status_code == 200
    archived = client.post(f"/api/v1/cards/{card['id']}/move", json={"column": "production"}).json()
    assert archived["is_archived"] is True and archived["archived_at"] is not None

    assert client.get(f"/api/v1/projects/{project['id']}/board").json() == []
    history = client.get(f"/api/v1/deliveries/{card['delivery_id']}/cards").json()
    assert [c["id"] for c in history] == [card["id"]]
    assert client.post(f"/api/v1/cards/{card['id']}/move", json={"column": "doing"}).status_code == 409


def test_production_with_deploy_agent_archives_on_success(client: TestClient) -> None:
    project, card = setup_board(client, {"production": {"agents": [{"name": "Deployer", "command": "make deploy"}]}})
    with client.websocket_connect("/ws/runners") as runner:
        register(runner, project["runner_token"])
        moved = client.post(f"/api/v1/cards/{card['id']}/move", json={"column": "production"}).json()
        assert moved["is_archived"] is False
        job = runner.receive_json()
        runner.send_json({"type": "JOB_FINISHED", "task_id": card["id"], "job_id": job["job_id"], "status": "success"})
        runner.send_json({"type": "HEARTBEAT"})
        runner.receive_json()
    assert client.get(f"/api/v1/cards/{card['id']}").json()["is_archived"] is True


def test_stage_pipeline_runs_on_runner_and_saves_draft(client: TestClient) -> None:
    project = make_project(client)
    put_inline_pipeline(client, project["id"], phases={"discovery": [{"name": "Analyst", "prompt": "List requirements"}]})
    delivery = client.post(
        f"/api/v1/projects/{project['id']}/deliveries", json={"title": "Auth", "objective": "Login"}
    ).json()
    base = f"/api/v1/projects/{project['id']}/deliveries/{delivery['id']}"
    with client.websocket_connect("/ws/runners") as runner:
        register(runner, project["runner_token"])
        response = client.post(f"{base}/stages/discovery/run")
        assert response.status_code == 202 and response.json()["status"] == "running"
        dispatch = runner.receive_json()
        assert dispatch["type"] == "STAGE_DISPATCH"
        assert dispatch["phase"] == "discovery" and dispatch["objective"] == "Login"
        runner.send_json(
            {
                "type": "STAGE_FINISHED",
                "job_id": dispatch["job_id"],
                "delivery_id": delivery["id"],
                "phase": "discovery",
                "status": "success",
                "output": "## Requirements\n- Login",
            }
        )
        runner.send_json({"type": "HEARTBEAT"})
        runner.receive_json()
    stage = client.get(base).json()["stages"][0]
    assert (stage["status"], stage["content"]) == ("draft", "## Requirements\n- Login")


def test_runner_disconnect_fails_running_stage(client: TestClient) -> None:
    project = make_project(client)
    put_inline_pipeline(client, project["id"], phases={"discovery": [{"name": "Analyst"}]})
    delivery = client.post(f"/api/v1/projects/{project['id']}/deliveries", json={"title": "D"}).json()
    base = f"/api/v1/projects/{project['id']}/deliveries/{delivery['id']}"
    with client.websocket_connect("/ws/runners") as runner:
        register(runner, project["runner_token"])
        assert client.post(f"{base}/stages/discovery/run").status_code == 202
        assert runner.receive_json()["type"] == "STAGE_DISPATCH"

    def stage() -> dict[str, Any]:
        return client.get(base).json()["stages"][0]

    wait_for(lambda: stage()["status"] == "failed")
    assert stage()["artifacts"]["error"] == "Runner disconnected"


def test_restart_releases_jobs_left_running(client: TestClient) -> None:
    project, card = setup_board(client, {"doing": {"agents": [AGENT]}})
    put_inline_pipeline(client, project["id"], phases={"discovery": [{"name": "Analyst"}]})
    delivery = client.post(f"/api/v1/projects/{project['id']}/deliveries", json={"title": "D2"}).json()
    base = f"/api/v1/projects/{project['id']}/deliveries/{delivery['id']}"
    with client.websocket_connect("/ws/runners") as runner:
        register(runner, project["runner_token"])
        client.post(f"/api/v1/cards/{card['id']}/move", json={"column": "doing"})
        client.post(f"{base}/stages/discovery/run")
        # Simulate the process dying without running any disconnect cleanup.
        manager._runners.clear()

    # A fresh app on the same database is a restarted server.
    with TestClient(create_app()) as restarted:
        sign_in(restarted, client.cookies[SESSION_COOKIE])
        stored = restarted.get(f"/api/v1/cards/{card['id']}").json()
        assert (stored["status"], stored["last_error"]) == ("runner_disconnected", "Server restarted during the job")
        stage = restarted.get(base).json()["stages"][0]
        assert stage["status"] == "failed"
        assert restarted.post(f"/api/v1/cards/{card['id']}/retry").json()["status"] == "queued"


def run_event(step: int, status: str | None = None) -> Callable[[dict[str, Any]], bool]:
    def check(msg: dict[str, Any]) -> bool:
        return (
            msg["type"] == "AGENT_RUN_UPDATED"
            and msg["run"]["step_index"] == step
            and (status is None or msg["run"]["status"] == status)
        )

    return check


def test_agent_runs_are_recorded_and_broadcast(client: TestClient) -> None:
    project, card = setup_board(
        client,
        {"doing": {"agents": [AGENT, {"name": "Reviewer", "prompt": "Review", "chain_previous": True}]}},
    )
    with (
        client.websocket_connect(f"/ws/clients?project_id={project['id']}") as browser,
        client.websocket_connect("/ws/runners") as runner,
    ):
        register(runner, project["runner_token"])
        client.post(f"/api/v1/cards/{card['id']}/move", json={"column": "doing"})
        dispatch = runner.receive_json()
        assert [(s["step_index"], s["name"], s["chain_previous"]) for s in dispatch["steps"]] == [
            (0, "Backend Senior Developer", False),
            (1, "Reviewer", True),
        ]
        assert dispatch["steps"][0]["version"] == 1 and dispatch["steps"][1]["prompt"] == "Review"
        job_id = dispatch["job_id"]
        # Both steps appear as pending as soon as the job is dispatched.
        assert receive_until(browser, run_event(0, "pending"))["run"]["agent_snapshot"]["name"] == AGENT["name"]
        receive_until(browser, run_event(1, "pending"))

        runner.send_json({"type": "AGENT_RUN_STARTED", "job_id": job_id, "step_index": 0})
        receive_until(browser, run_event(0, "running"))
        runner.send_json(
            {
                "type": "AGENT_RUN_FINISHED",
                "job_id": job_id,
                "step_index": 0,
                "status": "success",
                "output": "Implemented",
                "skills_called": ["git"],
            }
        )
        receive_until(browser, run_event(0, "success"))
        runner.send_json({"type": "AGENT_RUN_STARTED", "job_id": job_id, "step_index": 1})
        runner.send_json(
            {
                "type": "AGENT_RUN_FINISHED",
                "job_id": job_id,
                "step_index": 1,
                "status": "success",
                "output": "LGTM",
                "chained_input": "Implemented",
                "warnings": [{"code": "write_attempt", "detail": "Reverted: notes.md"}],
            }
        )
        done = receive_until(browser, run_event(1, "success"))["run"]
        assert done["warnings"] == [{"code": "write_attempt", "detail": "Reverted: notes.md"}]
        runner.send_json({"type": "JOB_FINISHED", "task_id": card["id"], "job_id": job_id, "status": "success"})
        receive_until(browser, card_event("ready_for_review"))

    runs = client.get(f"/api/v1/cards/{card['id']}/runs").json()
    assert [(r["step_index"], r["status"], r["output"]) for r in runs] == [(0, "success", "Implemented"), (1, "success", "LGTM")]
    assert runs[0]["skills_called"] == ["git"] and runs[1]["chained_input"] == "Implemented"
    assert runs[0]["started_at"] and runs[0]["finished_at"]


def test_failed_step_skips_the_remaining_ones(client: TestClient) -> None:
    project, card = setup_board(client, {"doing": {"agents": [AGENT, {"name": "Reviewer"}]}})
    with client.websocket_connect("/ws/runners") as runner:
        register(runner, project["runner_token"])
        client.post(f"/api/v1/cards/{card['id']}/move", json={"column": "doing"})
        job_id = runner.receive_json()["job_id"]
        runner.send_json({"type": "AGENT_RUN_STARTED", "job_id": job_id, "step_index": 0})
        runner.send_json(
            {"type": "AGENT_RUN_FINISHED", "job_id": job_id, "step_index": 0, "status": "failed", "error": "exit 1"}
        )
        runner.send_json(
            {"type": "JOB_FINISHED", "task_id": card["id"], "job_id": job_id, "status": "failed", "error": "exit 1"}
        )
        runner.send_json({"type": "HEARTBEAT"})
        runner.receive_json()
    runs = client.get(f"/api/v1/cards/{card['id']}/runs").json()
    assert [(r["status"], r["error"]) for r in runs] == [("failed", "exit 1"), ("skipped", None)]


def test_denied_write_step_keeps_answer_and_warning(client: TestClient) -> None:
    project, card = setup_board(client, {"doing": {"agents": [AGENT, {"name": "Reviewer"}]}})
    warning = {"code": "permission_denied", "detail": "Denied 1 action(s): Bash git push origin main"}
    error = f"Agent '{AGENT['name']}' was denied 1 action(s); see the permission_denied warning"
    with (
        client.websocket_connect(f"/ws/clients?project_id={project['id']}") as browser,
        client.websocket_connect("/ws/runners") as runner,
    ):
        register(runner, project["runner_token"])
        client.post(f"/api/v1/cards/{card['id']}/move", json={"column": "doing"})
        job_id = runner.receive_json()["job_id"]
        runner.send_json({"type": "AGENT_RUN_STARTED", "job_id": job_id, "step_index": 0})
        runner.send_json(
            {
                "type": "AGENT_RUN_FINISHED",
                "job_id": job_id,
                "step_index": 0,
                "status": "failed",
                "output": "could not push",
                "warnings": [warning],
                "error": error,
            }
        )
        failed = receive_until(browser, run_event(0, "failed"))["run"]
        assert (failed["output"], failed["warnings"]) == ("could not push", [warning])
        runner.send_json({"type": "JOB_FINISHED", "task_id": card["id"], "job_id": job_id, "status": "failed", "error": error})
        runner.send_json({"type": "HEARTBEAT"})
        runner.receive_json()
    runs = client.get(f"/api/v1/cards/{card['id']}/runs").json()
    assert [(r["status"], r["output"], r["warnings"]) for r in runs] == [
        ("failed", "could not push", [warning]),
        ("skipped", "", []),
    ]


def test_runner_disconnect_fails_the_running_step(client: TestClient) -> None:
    project, card = setup_board(client, {"doing": {"agents": [AGENT, {"name": "Reviewer"}]}})
    with client.websocket_connect("/ws/runners") as runner:
        register(runner, project["runner_token"])
        client.post(f"/api/v1/cards/{card['id']}/move", json={"column": "doing"})
        job_id = runner.receive_json()["job_id"]
        runner.send_json({"type": "AGENT_RUN_STARTED", "job_id": job_id, "step_index": 0})
        runner.send_json({"type": "HEARTBEAT"})
        runner.receive_json()

    def statuses() -> list[tuple[str, str | None]]:
        return [(r["status"], r["error"]) for r in client.get(f"/api/v1/cards/{card['id']}/runs").json()]

    wait_for(lambda: statuses() == [("failed", "runner_disconnected"), ("skipped", None)])


def test_cancelling_a_card_cancels_its_runs(client: TestClient) -> None:
    project, card = setup_board(client, {"doing": {"agents": [AGENT]}})
    with client.websocket_connect("/ws/runners") as runner:
        register(runner, project["runner_token"])
        client.post(f"/api/v1/cards/{card['id']}/move", json={"column": "doing"})
        job_id = runner.receive_json()["job_id"]
        runner.send_json({"type": "AGENT_RUN_STARTED", "job_id": job_id, "step_index": 0})
        runner.send_json({"type": "HEARTBEAT"})
        runner.receive_json()
        assert client.post(f"/api/v1/cards/{card['id']}/cancel").status_code == 200
    runs = client.get(f"/api/v1/cards/{card['id']}/runs").json()
    assert [(r["status"], r["error"]) for r in runs] == [("cancelled", "Job cancelled")]


def test_stage_runs_endpoint_lists_phase_runs(client: TestClient) -> None:
    project = make_project(client)
    put_inline_pipeline(client, project["id"], phases={"discovery": [{"name": "Analyst", "prompt": "List"}]})
    delivery = client.post(f"/api/v1/projects/{project['id']}/deliveries", json={"title": "D"}).json()
    base = f"/api/v1/projects/{project['id']}/deliveries/{delivery['id']}"
    with client.websocket_connect("/ws/runners") as runner:
        register(runner, project["runner_token"])
        client.post(f"{base}/stages/discovery/run")
        job_id = runner.receive_json()["job_id"]
        runner.send_json(
            {"type": "AGENT_RUN_FINISHED", "job_id": job_id, "step_index": 0, "status": "success", "output": "reqs"}
        )
        runner.send_json(
            {
                "type": "STAGE_FINISHED",
                "job_id": job_id,
                "delivery_id": delivery["id"],
                "phase": "discovery",
                "status": "success",
                "output": "reqs",
            }
        )
        runner.send_json({"type": "HEARTBEAT"})
        runner.receive_json()
    runs = client.get(f"{base}/stages/discovery/runs").json()
    assert [(r["scope"], r["target"], r["status"], r["output"]) for r in runs] == [("phase", "discovery", "success", "reqs")]
    assert runs[0]["delivery_id"] == delivery["id"] and runs[0]["card_id"] is None
    assert client.get(f"{base}/stages/technical_studies/runs").json() == []


def test_archive_broadcasts_delivery_updated_with_archived_flag(client: TestClient) -> None:
    project = make_project(client)
    delivery = client.post(f"/api/v1/projects/{project['id']}/deliveries", json={"title": "D"}).json()
    base = f"/api/v1/projects/{project['id']}/deliveries/{delivery['id']}"
    with client.websocket_connect(f"/ws/clients?project_id={project['id']}") as ws:
        client.put(f"{base}/stages/discovery", json={"content": "Scope"})
        updated = receive_until(ws, lambda m: m["type"] == "DELIVERY_UPDATED")
        assert updated["archived"] is False

        assert client.post(f"{base}/archive", json={"reason": "Done elsewhere"}).status_code == 200
        archived = receive_until(ws, lambda m: m["type"] == "DELIVERY_UPDATED")
        assert archived == {
            "type": "DELIVERY_UPDATED",
            "delivery_id": delivery["id"],
            "phase": "discovery",
            "archived": True,
        }


def test_delete_broadcasts_to_clients(client: TestClient) -> None:
    project = make_project(client)
    delivery = client.post(f"/api/v1/projects/{project['id']}/deliveries", json={"title": "D"}).json()
    base = f"/api/v1/projects/{project['id']}/deliveries/{delivery['id']}"
    client.post(f"{base}/archive", json={"reason": "Paused"})
    with client.websocket_connect(f"/ws/clients?project_id={project['id']}") as ws:
        assert client.request("DELETE", base, json={"confirm_title": "D"}).status_code == 204
        deleted = receive_until(ws, lambda m: m["type"] == "DELIVERY_DELETED")
        assert deleted == {"type": "DELIVERY_DELETED", "delivery_id": delivery["id"]}


def test_saving_phases_notifies_clients(client: TestClient) -> None:
    project = make_project(client)
    phases = client.get(f"/api/v1/projects/{project['id']}/phases").json()["phases"]
    with client.websocket_connect(f"/ws/clients?project_id={project['id']}") as browser:
        body = {"version": 0, "phases": [{"key": p["key"], "name": p["name"]} for p in phases]}
        assert client.put(f"/api/v1/projects/{project['id']}/phases", json=body).status_code == 200
        event = receive_until(browser, lambda m: m["type"] == "PHASES_UPDATED")
    assert event == {"type": "PHASES_UPDATED", "project_id": project["id"], "version": 1}


def test_stage_dispatch_carries_phase_names(client: TestClient) -> None:
    project = make_project(client)
    pid = project["id"]
    body = {
        "version": 0,
        "phases": [
            {"key": "discovery", "name": "Descoberta"},
            {"name": "Revisão de Segurança"},
            {"key": "task_breakdown", "name": "Lista de Tarefas"},
            {"key": "execution", "name": "Execução"},
        ],
    }
    review = client.put(f"/api/v1/projects/{pid}/phases", json=body).json()["phases"][1]["key"]
    put_inline_pipeline(client, pid, phases={review: [{"name": "Security"}]})
    delivery = client.post(f"/api/v1/projects/{pid}/deliveries", json={"title": "Auth"}).json()
    base = f"/api/v1/projects/{pid}/deliveries/{delivery['id']}"
    client.put(f"{base}/stages/discovery", json={"content": "Scope"})
    client.post(f"{base}/stages/discovery/approve")
    assert client.post(f"{base}/advance").json()["phase"] == review

    with client.websocket_connect("/ws/runners") as runner:
        register(runner, project["runner_token"])
        assert client.post(f"{base}/stages/{review}/run").status_code == 202
        dispatch = runner.receive_json()
    assert dispatch["type"] == "STAGE_DISPATCH"
    assert (dispatch["phase"], dispatch["phase_name"]) == (review, "Revisão de Segurança")
    assert dispatch["context"] == {"Descoberta": "Scope"}


def _make_standalone(card_id: str) -> None:
    """Detaches a card from its delivery straight in the database (standalone cards, feature 014)."""

    async def work(session: AsyncSession) -> None:
        card = await session.get(TaskCard, uuid.UUID(card_id))
        assert card is not None
        card.delivery_id = None

    run_db(work)


def test_standalone_card_dispatches_without_delivery(client: TestClient) -> None:
    project, card = setup_board(client, {"doing": {"agents": [AGENT]}})
    _make_standalone(card["id"])
    with client.websocket_connect("/ws/runners") as runner:
        register(runner, project["runner_token"])
        moved = client.post(f"/api/v1/cards/{card['id']}/move", json={"column": "doing"}).json()
        assert moved["status"] == "running" and moved["delivery_id"] is None
        dispatch = runner.receive_json()
        assert dispatch["type"] == "JOB_DISPATCH" and dispatch["task_id"] == card["id"]
        assert dispatch["delivery_id"] is None


def test_queued_standalone_card_runs_when_runner_connects(client: TestClient) -> None:
    project, card = setup_board(client, {"doing": {"agents": [AGENT]}})
    _make_standalone(card["id"])
    assert client.post(f"/api/v1/cards/{card['id']}/move", json={"column": "doing"}).json()["status"] == "queued"
    with client.websocket_connect("/ws/runners") as runner:
        register(runner, project["runner_token"])
        dispatch = runner.receive_json()
        assert dispatch["type"] == "JOB_DISPATCH" and dispatch["task_id"] == card["id"]


def test_card_edits_and_deletions_reach_clients(client: TestClient) -> None:
    project = make_project(client)
    card = client.post(f"/api/v1/projects/{project['id']}/cards", json={"title": "Fix typo"}).json()
    with client.websocket_connect(f"/ws/clients?project_id={project['id']}") as browser:
        assert client.patch(f"/api/v1/cards/{card['id']}", json={"title": "Renamed"}).status_code == 200
        updated = receive_until(browser, lambda m: m["type"] == "CARD_UPDATED")
        assert updated["card"]["title"] == "Renamed"

        assert client.delete(f"/api/v1/cards/{card['id']}").status_code == 204
        deleted = receive_until(browser, lambda m: m["type"] == "CARD_DELETED")
        assert deleted == {"type": "CARD_DELETED", "card_id": card["id"], "delivery_id": None}


def test_saving_the_pipeline_notifies_clients(client: TestClient) -> None:
    """Open cards refresh their chain view (feature 016) on AGENTS_CHANGED."""
    project = make_project(client)
    with client.websocket_connect(f"/ws/clients?project_id={project['id']}") as browser:
        put_inline_pipeline(client, project["id"], columns={"doing": {"agents": [AGENT]}})
        receive_until(browser, lambda m: m["type"] == "AGENTS_CHANGED" and m["project_id"] == project["id"])
