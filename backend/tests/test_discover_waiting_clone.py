"""A discover turn of a project none of the requester's machines online has cloned (epic 3a00a718, D1, D2,
D10): persisted as `waiting_clone` instead of failing, resumed after the clone, failed on a refusal."""

from typing import Any

from fastapi.testclient import TestClient

from app.models import CloneStatus, DiscoverTurnStatus
from app.services.orchestrator import orchestrator
from tests.conftest import machine_online, make_project, runner_online, sync_runner
from tests.test_clone_confirmation_api import confirm, pending, refuse
from tests.test_clone_result_resume import _cloned
from tests.test_discover_api import create, dispatches, register, start, stored_turn
from tests.test_waiting_clone import clone_requests, no_clone_machine
from tests.test_websocket_protocol import receive_until


def idea_body(client: TestClient, idea: dict[str, Any]) -> dict[str, Any]:
    response = client.get(f"/api/v1/ideas/{idea['id']}")
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def cancel(client: TestClient, idea: dict[str, Any], turn_id: str) -> Any:
    return client.post(f"/api/v1/ideas/{idea['id']}/turns/{turn_id}/cancel")


def restart_backend(client: TestClient) -> None:
    """The startup recovery of a new backend process, on the app's event loop."""
    assert client.portal is not None
    client.portal.call(orchestrator.recover_after_restart)


def test_the_turn_waits_for_the_clone_and_runs_after_it(client: TestClient) -> None:
    project = make_project(client)
    with machine_online(client, no_clone_machine(client), "laptop", sync=False) as runner:
        with client.websocket_connect(f"/ws/clients?project_id={project['id']}") as browser:
            idea = create(client, project)
            # The browser paints the wait from DISCOVER_UPDATED itself (RF-05).
            waiting = receive_until(
                browser, lambda m: m["type"] == "DISCOVER_UPDATED" and m.get("turn_status") == "waiting_clone"
            )
            assert waiting["idea_id"] == idea["id"]
        assert idea["active_turn"]["status"] == DiscoverTurnStatus.WAITING_CLONE
        assert idea["has_active_turn"] is True
        # Nothing reaches the machine, and the owner's request waits for the confirmation (D4, RF-09).
        assert sync_runner(runner) == []
        [request] = clone_requests(project)
        assert request.status == CloneStatus.AWAITING_CONFIRMATION
        # The REST read shows the wait, and a new backend process keeps it (D2, RF-04, RF-05).
        assert idea_body(client, idea)["active_turn"]["status"] == "waiting_clone"
        restart_backend(client)
        assert idea_body(client, idea)["active_turn"]["status"] == "waiting_clone"

        with client.websocket_connect(f"/ws/clients?project_id={project['id']}") as browser:
            request_body = pending(client, project)
            assert request_body is not None and request_body["request_id"] == str(request.id)
            assert confirm(client, project, request_body["request_id"]).status_code == 200
            [clone] = sync_runner(runner)
            assert clone["type"] == "CLONE_REQUEST"
            sent = _cloned(runner, project, request_body["request_id"])
            dispatched = [message for message in sent if message["type"] == "DISCOVER_DISPATCH"]
            assert len(dispatched) == 1 and dispatched[0]["turn_id"] == idea["active_turn"]["id"]

        resumed = idea_body(client, idea)
        assert resumed["active_turn"]["status"] == "running" and resumed["has_active_turn"] is True
        assert stored_turn(idea["active_turn"]["id"]).status == DiscoverTurnStatus.RUNNING


def test_cancelling_a_waiting_turn_keeps_the_request_and_sends_no_cancel(client: TestClient) -> None:
    project = make_project(client)
    with machine_online(client, no_clone_machine(client), "laptop", sync=False) as runner:
        idea = create(client, project)
        response = cancel(client, idea, idea["active_turn"]["id"])
        assert response.status_code == 200, response.text
        # No JOB_CANCEL: no runner had the turn yet (D10).
        assert sync_runner(runner) == []
        [request] = clone_requests(project)
        assert request.status == CloneStatus.AWAITING_CONFIRMATION

    body = response.json()
    assert body["active_turn"] is None and body["has_active_turn"] is False
    assert body["messages"][0]["state"] == "interrupted"
    assert stored_turn(idea["active_turn"]["id"]).status == DiscoverTurnStatus.CANCELLED


def test_a_refused_clone_fails_the_turn_and_the_retry_waits_again(client: TestClient) -> None:
    project = make_project(client)
    with machine_online(client, no_clone_machine(client), "laptop", sync=False) as runner:
        idea = create(client, project)
        request = pending(client, project)
        assert request is not None
        assert refuse(client, project, request["request_id"]).status_code == 200
        assert sync_runner(runner) == []

        body = idea_body(client, idea)
        assert body["active_turn"] is None and body["has_active_turn"] is False
        failed = body["messages"][-1]
        assert (failed["author"], failed["kind"], failed["body"]) == (
            "system",
            "error",
            "Clone recusado pelo usuário",
        )
        assert stored_turn(idea["active_turn"]["id"]).status == DiscoverTurnStatus.FAILED

        # "Tentar novamente" runs the turn again: it waits on a new request (RF-08, D9).
        retried = client.post(f"/api/v1/ideas/{idea['id']}/turns/{idea['active_turn']['id']}/retry")
        assert retried.status_code == 202, retried.text
        assert retried.json()["active_turn"]["status"] == "waiting_clone"
        new_request = pending(client, project)
        assert new_request is not None and new_request["request_id"] != request["request_id"]


def test_a_definitive_clone_failure_fails_the_turn_with_the_classified_message(client: TestClient) -> None:
    project = make_project(client)
    with machine_online(client, no_clone_machine(client), "laptop", sync=False) as runner:
        idea = create(client, project)
        request = pending(client, project)
        assert request is not None
        assert confirm(client, project, request["request_id"]).status_code == 200
        sync_runner(runner)
        runner.send_json(
            {
                "type": "CLONE_RESULT",
                "request_id": request["request_id"],
                "project_id": project["id"],
                "status": "failed",
                "category": "network",
                "message": "Rede.",
            }
        )
        assert sync_runner(runner) == []

    body = idea_body(client, idea)
    assert body["active_turn"] is None
    assert body["messages"][-1]["body"] == "Não foi possível clonar acme/demo: Rede."
    assert stored_turn(idea["active_turn"]["id"]).status == DiscoverTurnStatus.FAILED


def test_a_turn_whose_clone_vanished_goes_back_to_waiting_for_it(client: TestClient) -> None:
    """D6: the turn never reached the agent; it waits for a clone again instead of failing."""
    project = make_project(client)
    with runner_online(client, project) as runner:
        idea = create(client, project)
        [dispatch] = dispatches(runner)
        runner.send_json({"type": "RUNNER_REPOS", "repos": []})
        runner.send_json(
            {
                "type": "DISCOVER_FINISHED",
                "job_id": dispatch["job_id"],
                "idea_id": idea["id"],
                "turn_id": dispatch["turn_id"],
                "status": "failed",
                "error_code": "clone_missing",
            }
        )
        sent = sync_runner(runner)
        assert [m for m in sent if m["type"] == "DISCOVER_DISPATCH"] == []
        body = idea_body(client, idea)
        assert body["active_turn"]["status"] == "waiting_clone"
        assert body["has_active_turn"] is True
        [request] = clone_requests(project)
        assert request.status == CloneStatus.AWAITING_CONFIRMATION


def test_the_start_without_a_clone_waits_for_it_and_the_refinement_begins_when_the_clone_is_ready(
    client: TestClient,
) -> None:
    project = make_project(client)
    idea = register(client, project)
    with machine_online(client, no_clone_machine(client), "laptop", sync=False) as runner:
        started = start(client, idea)
        assert started.status_code == 202, started.text
        body = started.json()
        # The idea is already refining with its text as the first message; the agent waits for the clone (RF-26).
        assert body["status"] == "refining" and [m["body"] for m in body["messages"]] == [idea["initial_text"]]
        assert body["active_turn"]["status"] == "waiting_clone" and body["has_active_turn"] is True
        assert sync_runner(runner) == []
        [request] = clone_requests(project)
        assert request.status == CloneStatus.AWAITING_CONFIRMATION
        assert idea_body(client, idea)["active_turn"]["status"] == "waiting_clone"

        request_body = pending(client, project)
        assert request_body is not None and request_body["request_id"] == str(request.id)
        assert confirm(client, project, request_body["request_id"]).status_code == 200
        [clone] = sync_runner(runner)
        assert clone["type"] == "CLONE_REQUEST"
        sent = _cloned(runner, project, request_body["request_id"])
        dispatched = [message for message in sent if message["type"] == "DISCOVER_DISPATCH"]
        assert len(dispatched) == 1 and dispatched[0]["turn_id"] == body["active_turn"]["id"]
        assert dispatched[0]["message"] == idea["initial_text"]

    assert idea_body(client, idea)["active_turn"]["status"] == "running"
