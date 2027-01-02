import time
import uuid
from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient
from starlette.testclient import WebSocketTestSession
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.websockets import WebSocketDisconnect

from app.api.websocket import RUNNER_OUTDATED_DETAIL
from app.core.config import get_settings
from app.services.sessions import SESSION_COOKIE
from app.main import create_app
from app.models import TaskCard
from app.schemas.agents import StepSpec
from app.schemas.ws_messages import (
    MIN_RUNNER_PROTOCOL_VERSION,
    RUNNER_PROTOCOL_VERSION,
    DiscoverFinished,
    JobCancel,
    JobDispatch,
    LogStreamMsg,
    runner_message_adapter,
    valid_github_pr_url,
)
from app.services.connection_manager import manager
from tests.conftest import (
    simulate_protocol,
    RUNNER_REPOS,
    AGENT,
    default_board,
    edit_columns,
    make_agent,
    make_project,
    put_inline_pipeline,
    run_db,
    set_card,
    sign_in,
)
from tests.test_models_api import make_model


def register(
    ws: WebSocketTestSession,
    token: str,
    name: str = "dev-laptop",
    *,
    protocol_version: int = RUNNER_PROTOCOL_VERSION,
) -> dict[str, Any]:
    ws.send_json(
        {
            "type": "RUNNER_REGISTER",
            "token": token,
            "runner_name": name,
            "system_info": {"os": "darwin", "root_dir": "/home/dev/code"},
            "repos": RUNNER_REPOS.get(token, []),
            # Below the minimum the socket refuses the runner: an older protocol is simulated after registering.
            "protocol_version": max(protocol_version, MIN_RUNNER_PROTOCOL_VERSION),
        }
    )
    reply = ws.receive_json()
    assert reply["type"] == "RUNNER_REGISTERED", reply
    assert ws.receive_json()["type"] == "WORKTREE_SYNC"
    if protocol_version < MIN_RUNNER_PROTOCOL_VERSION:
        simulate_protocol(reply["runner_id"], protocol_version)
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
    epic = client.post(f"/api/v1/projects/{project['id']}/epics", json={"title": "D"}).json()
    card = client.post(f"/api/v1/epics/{epic['id']}/cards", json={"title": "Setup auth"}).json()
    return project, card


def test_invalid_token_is_rejected(client: TestClient) -> None:
    make_project(client)
    with client.websocket_connect("/ws/runners") as ws:
        ws.send_json({"type": "RUNNER_REGISTER", "token": "proj_tok_wrong", "runner_name": "x", "protocol_version": RUNNER_PROTOCOL_VERSION})
        assert ws.receive_json() == {"type": "ERROR", "detail": "Invalid runner token"}
        with pytest.raises(WebSocketDisconnect):
            ws.receive_json()


def test_outdated_runner_protocol_is_refused(client: TestClient) -> None:
    project = make_project(client)
    with client.websocket_connect("/ws/runners") as ws:
        # Protocol 1 runners do not send `protocol_version` and would ignore the `steps` of a dispatch.
        ws.send_json({"type": "RUNNER_REGISTER", "token": project["runner_token"], "runner_name": "old"})
        assert ws.receive_json() == {"type": "ERROR", "detail": RUNNER_OUTDATED_DETAIL}
        with pytest.raises(WebSocketDisconnect) as closed:
            ws.receive_json()
        assert closed.value.code == 4426
    assert "runner_online" not in client.get(f"/api/v1/projects/{project['id']}").json()


def test_protocol_2_runner_is_refused(client: TestClient) -> None:
    """v2 runners would ignore `previous_output` and run a restarted chained step without its input."""
    project = make_project(client)
    with client.websocket_connect("/ws/runners") as ws:
        ws.send_json(
            {"type": "RUNNER_REGISTER", "token": project["runner_token"], "runner_name": "old", "protocol_version": 2}
        )
        assert ws.receive_json()["detail"] == RUNNER_OUTDATED_DETAIL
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
        assert ws.receive_json()["detail"] == RUNNER_OUTDATED_DETAIL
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
        assert ws.receive_json()["detail"] == RUNNER_OUTDATED_DETAIL
        with pytest.raises(WebSocketDisconnect) as closed:
            ws.receive_json()
        assert closed.value.code == 4426


def test_runner_on_protocol_13_is_refused(client: TestClient) -> None:
    """Feature 039: a runner below 14 would ignore an error verdict, silently advancing a rejected PR (FR-027)."""
    project = make_project(client)
    with client.websocket_connect("/ws/runners") as ws:
        ws.send_json(
            {"type": "RUNNER_REGISTER", "token": project["runner_token"], "runner_name": "old", "protocol_version": 13}
        )
        assert ws.receive_json()["detail"] == RUNNER_OUTDATED_DETAIL
        with pytest.raises(WebSocketDisconnect) as closed:
            ws.receive_json()
        assert closed.value.code == 4426


def test_runner_on_protocol_18_is_refused_with_the_update_guidance(client: TestClient) -> None:
    """v19 is the new minimum (epic 3d19367b, D6): a runner at 18 is closed with 4426 and told to update."""
    project = make_project(client)
    with client.websocket_connect("/ws/runners") as ws:
        ws.send_json(
            {"type": "RUNNER_REGISTER", "token": project["runner_token"], "runner_name": "old", "protocol_version": 18}
        )
        detail = ws.receive_json()["detail"]
        assert detail == RUNNER_OUTDATED_DETAIL
        assert detail.startswith(f"Runner desatualizado: o servidor exige o protocolo {MIN_RUNNER_PROTOCOL_VERSION}")
        with pytest.raises(WebSocketDisconnect) as closed:
            ws.receive_json()
        assert closed.value.code == 4426
    assert "runner_online" not in client.get(f"/api/v1/projects/{project['id']}").json()


def test_runner_on_protocol_19_is_accepted(client: TestClient) -> None:
    project = make_project(client)
    with client.websocket_connect("/ws/runners") as ws:
        assert register(ws, project["runner_token"], protocol_version=19)["type"] == "RUNNER_REGISTERED"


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
    assert (msg.idea_id, msg.job_id, msg.task_id, msg.epic_id) == (idea, job, None, None)


def test_job_dispatch_carries_the_first_steps_context_and_partial_steps() -> None:
    step = StepSpec(step_index=1, agent_id=uuid.uuid4(), version=2, name="Coder", prompt="Code")
    base = {
        "project_id": uuid.uuid4(),
        "repo_url": "https://github.com/acme/demo",
        "task_id": uuid.uuid4(),
        "job_id": uuid.uuid4(),
        "column": "doing",
        "branch_name": "feature/x",
        "base_branch": "main",
        "title": "T",
        "description": "",
        "steps": [step],
    }
    assert JobDispatch(**base).model_dump(mode="json")["context_text"] is None
    dumped = JobDispatch(**base, context_text="## Contexto recebido").model_dump(mode="json")
    assert dumped["context_text"] == "## Contexto recebido"
    assert not {"previous_output", "produce_handoff", "handoff"} & dumped.keys()
    assert [s["step_index"] for s in dumped["steps"]] == [1]


def test_job_dispatch_carries_the_effort_and_persists_it_in_the_snapshot(client: TestClient) -> None:
    """D7: the step effort travels in JOB_DISPATCH and in the persisted `agent_snapshot`; absent is null."""
    project = make_project(client)
    model = make_model(client, "Effortful", "effortful-model", available_efforts=["low", "high"])
    effortful = make_agent(client, project["id"], name="Effortful Dev", model_id=model["id"], effort="high")
    plain = make_agent(client, project["id"], name="Plain Dev")
    put_inline_pipeline(
        client,
        project["id"],
        columns={"doing": {"agents": [{"name": effortful["name"]}, {"name": plain["name"]}]}},
    )
    epic = client.post(f"/api/v1/projects/{project['id']}/epics", json={"title": "D"}).json()
    card = client.post(f"/api/v1/epics/{epic['id']}/cards", json={"title": "Setup auth"}).json()

    with client.websocket_connect("/ws/runners") as runner:
        register(runner, project["runner_token"])
        moved = client.post(f"/api/v1/cards/{card['id']}/move", json={"column": "doing"})
        assert moved.status_code == 200, moved.text
        dispatch = runner.receive_json()

    assert dispatch["type"] == "JOB_DISPATCH"
    assert [(s["name"], s["effort"]) for s in dispatch["steps"]] == [("Effortful Dev", "high"), ("Plain Dev", None)]
    runs = client.get(f"/api/v1/cards/{card['id']}/runs").json()
    assert [(r["agent_snapshot"]["name"], r["agent_snapshot"]["effort"]) for r in runs] == [
        ("Effortful Dev", "high"),
        ("Plain Dev", None),
    ]


def test_first_message_must_be_register(client: TestClient) -> None:
    with client.websocket_connect("/ws/runners") as ws:
        ws.send_json({"type": "HEARTBEAT"})
        assert ws.receive_json()["type"] == "ERROR"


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
            assert "project_id" not in reply
            status = browser.receive_json()
            assert status["type"] == "RUNNER_STATUS" and status["online"] is True
            assert status["runners"] == ["dev-laptop"]
            assert "runner_online" not in client.get(f"/api/v1/projects/{project['id']}").json()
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


def test_runner_disconnect_marks_running_card(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    # The immediate failure is the pre-v15 behavior: the reconnect grace and the automatic resume on
    # reconnection are both off, so the retry below is the only thing that can start the card again.
    get_settings().runner_reconnect_grace_seconds = 0
    monkeypatch.setattr(get_settings(), "runner_auto_resume_max_attempts", 0)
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
    # The immediate failure is the pre-v15 behavior (the reconnect grace is off in this test).
    get_settings().runner_reconnect_grace_seconds = 0
    get_settings().heartbeat_timeout_seconds = 0.5
    project, card = setup_board(client, {"doing": {"agents": [AGENT]}})
    with client.websocket_connect("/ws/runners") as runner:
        register(runner, project["runner_token"])
        client.post(f"/api/v1/cards/{card['id']}/move", json={"column": "doing"})
        runner.receive_json()
        wait_for(lambda: client.get(f"/api/v1/cards/{card['id']}").json()["status"] == "runner_disconnected")
        assert "runner_online" not in client.get(f"/api/v1/projects/{project['id']}").json()


def test_production_archives_card(client: TestClient) -> None:
    project, card = setup_board(client, {})
    for column in ("todo", "doing", "review", "staging"):
        assert client.post(f"/api/v1/cards/{card['id']}/move", json={"column": column}).status_code == 200
    archived = client.post(f"/api/v1/cards/{card['id']}/move", json={"column": "production"}).json()
    assert archived["is_archived"] is True and archived["archived_at"] is not None

    assert [c for c in client.get(f"/api/v1/projects/{project['id']}/board").json() if c["type"] != "epic"] == []
    history = client.get(f"/api/v1/epics/{card['epic_id']}/cards").json()
    assert [c["id"] for c in history if c["type"] != "epic"] == [card["id"]]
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


def test_final_column_without_the_archive_option_keeps_the_card_after_a_successful_run(client: TestClient) -> None:
    project, card = setup_board(client, {"production": {"agents": [{"name": "Deployer", "command": "make deploy"}]}})
    edit_columns(client, default_board(client, project["id"])["id"], {"production": {"auto_archive": False}})
    with client.websocket_connect("/ws/runners") as runner:
        register(runner, project["runner_token"])
        client.post(f"/api/v1/cards/{card['id']}/move", json={"column": "production"})
        job = runner.receive_json()
        runner.send_json({"type": "JOB_FINISHED", "task_id": card["id"], "job_id": job["job_id"], "status": "success"})
        runner.send_json({"type": "HEARTBEAT"})
        runner.receive_json()
    kept = client.get(f"/api/v1/cards/{card['id']}").json()
    assert (kept["column"], kept["status"], kept["is_archived"]) == ("production", "success", False)


def test_restart_releases_jobs_left_running(client: TestClient) -> None:
    # The immediate failure is the pre-v15 behavior (the reconnect grace is off in this test).
    get_settings().runner_reconnect_grace_seconds = 0
    project, card = setup_board(client, {"doing": {"agents": [AGENT]}})
    with client.websocket_connect("/ws/runners") as runner:
        register(runner, project["runner_token"])
        client.post(f"/api/v1/cards/{card['id']}/move", json={"column": "doing"})
        # Simulate the process dying without running any disconnect cleanup.
        manager._runners.clear()

    # A fresh app on the same database is a restarted server.
    with TestClient(create_app()) as restarted:
        sign_in(restarted, client.cookies[SESSION_COOKIE])
        stored = restarted.get(f"/api/v1/cards/{card['id']}").json()
        assert (stored["status"], stored["last_error"]) == ("runner_disconnected", "Server restarted during the job")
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
        {"doing": {"agents": [AGENT, {"name": "Reviewer", "prompt": "Review"}]}},
    )
    with (
        client.websocket_connect(f"/ws/clients?project_id={project['id']}") as browser,
        client.websocket_connect("/ws/runners") as runner,
    ):
        register(runner, project["runner_token"])
        client.post(f"/api/v1/cards/{card['id']}/move", json={"column": "doing"})
        dispatch = runner.receive_json()
        assert [(s["step_index"], s["name"], "chain_previous" in s) for s in dispatch["steps"]] == [
            (0, "Backend Senior Developer", False),
            (1, "Reviewer", False),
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
                "warnings": [{"code": "write_attempt", "detail": "Reverted: notes.md"}],
            }
        )
        done = receive_until(browser, run_event(1, "success"))["run"]
        assert done["warnings"] == [{"code": "write_attempt", "detail": "Reverted: notes.md"}]
        runner.send_json({"type": "JOB_FINISHED", "task_id": card["id"], "job_id": job_id, "status": "success"})
        receive_until(browser, card_event("ready_for_review"))

    runs = client.get(f"/api/v1/cards/{card['id']}/runs").json()
    assert [(r["step_index"], r["status"], r["output"]) for r in runs] == [(0, "success", "Implemented"), (1, "success", "LGTM")]
    assert runs[0]["skills_called"] == ["git"] and runs[1]["chained_input"] is None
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
    # The immediate failure is the pre-v15 behavior (the reconnect grace is off in this test).
    get_settings().runner_reconnect_grace_seconds = 0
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


def test_archive_broadcasts_epic_updated_with_archived_flag(client: TestClient) -> None:
    project = make_project(client)
    epic = client.post(f"/api/v1/projects/{project['id']}/epics", json={"title": "D"}).json()
    base = f"/api/v1/projects/{project['id']}/epics/{epic['id']}"
    with client.websocket_connect(f"/ws/clients?project_id={project['id']}") as ws:
        # Wait for the initial RUNNER_STATUS so add_client() is guaranteed to have completed before mutating.
        assert ws.receive_json()["type"] == "RUNNER_STATUS"
        client.patch(base, json={"prd": "Scope"})
        updated = receive_until(ws, lambda m: m["type"] == "EPIC_UPDATED")
        assert updated["archived"] is False

        assert client.post(f"{base}/archive", json={"reason": "Done elsewhere"}).status_code == 200
        archived = receive_until(ws, lambda m: m["type"] == "EPIC_UPDATED")
        assert archived == {
            "type": "EPIC_UPDATED",
            "epic_id": epic["id"],
            "status": "planning",
            "archived": True,
            "product_in_review": False,
            "job_state": None,
        }


def test_delete_broadcasts_to_clients(client: TestClient) -> None:
    project = make_project(client)
    epic = client.post(f"/api/v1/projects/{project['id']}/epics", json={"title": "D"}).json()
    base = f"/api/v1/projects/{project['id']}/epics/{epic['id']}"
    client.post(f"{base}/archive", json={"reason": "Paused"})
    with client.websocket_connect(f"/ws/clients?project_id={project['id']}") as ws:
        assert ws.receive_json()["type"] == "RUNNER_STATUS"
        assert client.request("DELETE", base, json={"confirm_title": "D"}).status_code == 204
        deleted = receive_until(ws, lambda m: m["type"] == "EPIC_DELETED")
        assert deleted == {"type": "EPIC_DELETED", "epic_id": epic["id"]}


def _make_standalone(card_id: str) -> None:
    """Detaches a card from its epic straight in the database (standalone cards, feature 014)."""

    async def work(session: AsyncSession) -> None:
        card = await session.get(TaskCard, uuid.UUID(card_id))
        assert card is not None
        card.epic_id = None

    run_db(work)


def test_standalone_card_dispatches_without_epic(client: TestClient) -> None:
    project, card = setup_board(client, {"doing": {"agents": [AGENT]}})
    _make_standalone(card["id"])
    with client.websocket_connect("/ws/runners") as runner:
        register(runner, project["runner_token"])
        moved = client.post(f"/api/v1/cards/{card['id']}/move", json={"column": "doing"}).json()
        assert moved["status"] == "running" and moved["epic_id"] is None
        dispatch = runner.receive_json()
        assert dispatch["type"] == "JOB_DISPATCH" and dispatch["task_id"] == card["id"]
        assert dispatch["epic_id"] is None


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
        assert deleted == {"type": "CARD_DELETED", "card_id": card["id"], "epic_id": None}


def test_type_only_edit_reaches_clients_with_the_new_type(client: TestClient) -> None:
    """A type-only PATCH of a running card emits CARD_UPDATED and leaves the job untouched (D2)."""
    project = make_project(client)
    card = client.post(f"/api/v1/projects/{project['id']}/cards", json={"title": "Fix typo"}).json()
    job_id = uuid.uuid4()
    set_card(card["id"], column="doing", status="running", current_job_id=job_id)

    with client.websocket_connect(f"/ws/clients?project_id={project['id']}") as browser:
        response = client.patch(f"/api/v1/cards/{card['id']}", json={"type": "bug"})
        assert response.status_code == 200, response.text
        updated = receive_until(
            browser, lambda m: m["type"] == "CARD_UPDATED" and m["card"]["id"] == card["id"]
        )

    assert updated["card"]["type"] == "bug"
    assert (
        updated["card"]["column"],
        updated["card"]["status"],
        updated["card"]["current_job_id"],
    ) == ("doing", "running", str(job_id))


def test_card_moved_to_another_board_reaches_clients_with_the_new_board_id(client: TestClient) -> None:
    """The cross-board broadcast carries the destination board and the new key (D11)."""
    project = make_project(client)
    target = client.post(
        f"/api/v1/projects/{project['id']}/boards", json={"name": "Speckit", "prefix": "SPK"}
    )
    assert target.status_code == 201, target.text
    board = target.json()
    card = client.post(f"/api/v1/projects/{project['id']}/cards", json={"title": "Move me"}).json()

    with client.websocket_connect(f"/ws/clients?project_id={project['id']}") as browser:
        response = client.post(
            f"/api/v1/cards/{card['id']}/move",
            json={"column": "doing", "board_id": board["id"]},
        )
        assert response.status_code == 200, response.text
        updated = receive_until(browser, lambda m: m["type"] == "CARD_UPDATED" and m["card"]["id"] == card["id"])

    assert updated["card"]["board_id"] == board["id"]
    assert updated["card"]["board_id"] != card["board_id"]
    assert updated["card"]["key"] == f"{board['prefix']}-1"
    assert updated["card"]["column"] == "doing"


def test_saving_the_pipeline_notifies_clients(client: TestClient) -> None:
    """Open cards refresh their chain view (feature 016) on AGENTS_CHANGED."""
    project = make_project(client)
    with client.websocket_connect(f"/ws/clients?project_id={project['id']}") as browser:
        put_inline_pipeline(client, project["id"], columns={"doing": {"agents": [AGENT]}})
        receive_until(browser, lambda m: m["type"] == "AGENTS_CHANGED" and m["project_id"] == project["id"])


def test_job_dispatch_serializes_optional_github_issue_number() -> None:
    """D3: JobDispatch carries github_issue_number when set and defaults to None."""
    step = StepSpec(step_index=0, agent_id=uuid.uuid4(), version=1, name="Dev", prompt="Do it")
    base = {
        "project_id": uuid.uuid4(),
        "repo_url": "https://github.com/acme/demo",
        "task_id": uuid.uuid4(),
        "job_id": uuid.uuid4(),
        "column": "doing",
        "branch_name": "feature/x",
        "base_branch": "main",
        "title": "T",
        "description": "Body",
        "steps": [step],
    }
    assert JobDispatch(**base).model_dump(mode="json")["github_issue_number"] is None
    with_issue = JobDispatch(**base, github_issue_number=123).model_dump(mode="json")
    assert with_issue["github_issue_number"] == 123
    assert with_issue["description"] == "Body"


def test_job_finished_ignores_invalid_pr_url_and_keeps_existing(
    client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    """Issue #504: a JOB_FINISHED with a gh hint prefixed to pr_url never overwrites card.pr_url."""
    import logging

    project, card = setup_board(client, {"doing": {"agents": [AGENT], "auto_advance": False}})
    existing_url = "https://github.com/acme/demo/pull/503"
    hinted_url = (
        "hint: if you need to wait for this pull request to be reviewed\n"
        f"    gh event listen --resource {existing_url} --event ...\n"
        f"{existing_url}"
    )

    async def seed_pr_url(session: AsyncSession) -> None:
        row = await session.get(TaskCard, uuid.UUID(card["id"]))
        assert row is not None
        row.pr_url = existing_url

    run_db(seed_pr_url)

    with (
        caplog.at_level(logging.WARNING, logger="app.services.orchestrator"),
        client.websocket_connect(f"/ws/clients?project_id={project['id']}") as browser,
        client.websocket_connect("/ws/runners") as runner,
    ):
        register(runner, project["runner_token"])
        client.post(f"/api/v1/cards/{card['id']}/move", json={"column": "doing"})
        dispatch = runner.receive_json()
        runner.send_json(
            {
                "type": "JOB_FINISHED",
                "task_id": card["id"],
                "job_id": dispatch["job_id"],
                "status": "success",
                "pr_url": hinted_url,
            }
        )
        receive_until(browser, card_event("ready_for_review", "doing"))

    stored = client.get(f"/api/v1/cards/{card['id']}").json()
    assert stored["pr_url"] == existing_url
    assert any("Ignoring invalid pr_url in JOB_FINISHED" in r.message for r in caplog.records)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("https://github.com/acme/demo/pull/503", "https://github.com/acme/demo/pull/503"),
        ("  https://github.com/acme/demo/pull/503\n", "https://github.com/acme/demo/pull/503"),
        (None, None),
        ("", None),
        ("   \t\n", None),
        ("https://github.com/acme/demo/pull/503/", None),
        ("https://github.com/acme/demo/pull/503/files", None),
        ("https://github.com/acme/demo/pull/503?diff=split", None),
        ("https://github.com/acme/demo/pull/503#issuecomment-1", None),
        ("http://github.com/acme/demo/pull/503", None),
        ("https://gitlab.com/acme/demo/pull/503", None),
        ("https://github.com/acme/demo/pull/abc", None),
        ("hint: wait\nhttps://github.com/acme/demo/pull/503", None),
    ],
)
def test_valid_github_pr_url(value: str | None, expected: str | None) -> None:
    assert valid_github_pr_url(value) == expected
