"""An epic job dispatched to a project none of the approver's machines online has cloned (epic 3a00a718,
D1, D2, D10): `waiting_clone` instead of running, resumed after the clone, failed on a refusal, no timeout."""

from typing import Any

from fastapi.testclient import TestClient

from app.models import CloneStatus
from app.services.orchestrator import orchestrator
from tests.conftest import machine_online, make_project, runner_online, sync_runner
from tests.test_clone_confirmation_api import confirm, pending, refuse
from tests.test_clone_result_resume import _cloned
from tests.test_epic_technical import approve, epic_url, refined_epic
from tests.test_waiting_clone import clone_requests, no_clone_machine
from tests.test_websocket_protocol import receive_until


def refined(client: TestClient, project: dict[str, Any]) -> dict[str, Any]:
    """An epic refined to revision 1, with decisions ready for its approval."""
    with runner_online(client, project) as runner:
        epic, _ = refined_epic(client, project, runner)
    return epic


def epic_body(client: TestClient, epic: dict[str, Any]) -> dict[str, Any]:
    response = client.get(epic_url(epic))
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def restart_backend(client: TestClient) -> None:
    """The startup recovery of a new backend process, on the app's event loop."""
    assert client.portal is not None
    client.portal.call(orchestrator.recover_after_restart)


def test_the_epic_waits_for_the_clone_and_prepares_itself_after_it(client: TestClient) -> None:
    project = make_project(client)
    epic = refined(client, project)
    with machine_online(client, no_clone_machine(client), "laptop", sync=False) as runner:
        with client.websocket_connect(f"/ws/clients?project_id={project['id']}") as browser:
            approved = approve(client, epic)
            # The browser paints the wait from EPIC_UPDATED itself (RF-05).
            waiting = receive_until(browser, lambda m: m["type"] == "EPIC_UPDATED" and m["job_state"] == "waiting_clone")
            assert waiting["epic_id"] == epic["id"]
        assert approved.status_code == 200, approved.text
        body = approved.json()
        assert body["status"] == "preparing" and body["job_action"] == "prepare"
        assert body["job_state"] == "waiting_clone"
        # Neither the job nor the CLONE_REQUEST reaches the machine before the confirmation (D1, RF-09).
        assert sync_runner(runner) == []
        # The REST read shows the wait too, and the waiting epic is out of the slot queue (D2, RF-05).
        assert epic_body(client, epic)["job_state"] == "waiting_clone"
        queue = client.get(f"/api/v1/projects/{project['id']}/slot-queue").json()["items"]
        assert queue == []
        [stored] = clone_requests(project)
        assert stored.status == CloneStatus.AWAITING_CONFIRMATION

        # A new backend process does not fail or resume the job: it keeps waiting for the clone (D10, RF-04).
        restart_backend(client)
        assert epic_body(client, epic)["job_state"] == "waiting_clone"

        request = pending(client, project)
        assert request is not None and request["request_id"] == str(stored.id)
        assert confirm(client, project, request["request_id"]).status_code == 200
        [clone] = sync_runner(runner)
        assert clone["type"] == "CLONE_REQUEST"

        sent = _cloned(runner, project, request["request_id"])
        dispatches = [message for message in sent if message["type"] == "EPIC_DISPATCH"]
        assert [message["action"] for message in dispatches] == ["prepare"]
        assert epic_body(client, epic)["job_state"] == "running"


def test_a_refused_clone_fails_the_epic_with_the_same_message_as_the_cards(client: TestClient) -> None:
    project = make_project(client)
    epic = refined(client, project)
    with machine_online(client, no_clone_machine(client), "laptop", sync=False) as runner:
        assert approve(client, epic).json()["job_state"] == "waiting_clone"
        request = pending(client, project)
        assert request is not None
        # The refusal fails the preparation; "Tentar de novo" queues it again and opens a new request (RF-08).
        assert refuse(client, project, request["request_id"]).status_code == 200
        assert sync_runner(runner) == []

    failed = epic_body(client, epic)
    assert failed["status"] == "prepare_failed"
    assert failed["prepare_error"] == "Falha ao preparar acme/demo: Clone recusado pelo usuário"
    assert failed["job_action"] == "prepare" and failed["job_state"] is None


def test_a_definitive_clone_failure_fails_the_preparation(client: TestClient) -> None:
    project = make_project(client)
    epic = refined(client, project)
    with machine_online(client, no_clone_machine(client), "laptop", sync=False) as runner:
        assert approve(client, epic).json()["job_state"] == "waiting_clone"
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
                "category": "auth_permission",
                "message": "Autenticação ou permissão.",
            }
        )
        assert sync_runner(runner) == []

    failed = epic_body(client, epic)
    assert failed["status"] == "prepare_failed"
    assert failed["prepare_error"] == (
        "Falha ao preparar acme/demo: Não foi possível clonar acme/demo: Autenticação ou permissão."
    )
    assert [(r["status"], r["failures"]) for r in failed["repositories"]] == [("failed", 1)]
    assert failed["job_state"] is None


def test_an_epic_whose_clone_vanished_goes_back_to_waiting_for_it(client: TestClient) -> None:
    """D6: the epic job ends with `clone_missing`; the preparation is not failed, it waits for a new clone."""
    project = make_project(client)
    epic = refined(client, project)
    with runner_online(client, project) as runner:
        assert approve(client, epic).status_code == 200
        [dispatch] = [m for m in sync_runner(runner) if m["type"] == "EPIC_DISPATCH"]
        runner.send_json({"type": "RUNNER_REPOS", "repos": []})
        runner.send_json(
            {
                "type": "EPIC_FINISHED",
                "epic_id": epic["id"],
                "job_id": dispatch["job_id"],
                "action": "prepare",
                "status": "failed",
                "error_code": "clone_missing",
            }
        )
        sent = sync_runner(runner)
        assert [m for m in sent if m["type"] == "EPIC_DISPATCH"] == []
        body = epic_body(client, epic)
        assert body["status"] == "preparing" and body["job_action"] == "prepare"
        assert body["job_state"] == "waiting_clone" and body["prepare_error"] is None
        [request] = clone_requests(project)
        assert request.status == CloneStatus.AWAITING_CONFIRMATION
