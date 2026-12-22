"""End to end: a card without the clone, the confirmation and the clone's result (epic 3a00a718, CA-01, CA-02, CA-03,
RNF-02, RNF-07)."""

import logging
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.conftest import issue, machine_online, register_runner, sync_runner
from tests.test_clone_confirmation_api import confirm, pending, refuse
from tests.test_clone_result_resume import _cloned
from tests.test_dispatch_requester import _card, _dispatches, _move, _project
from tests.test_waiting_clone import card_of, clone_requests, no_clone_machine


def test_two_machines_the_clone_and_the_job_go_to_the_chosen_one(client: TestClient) -> None:
    project = _project(client)
    with (
        machine_online(client, no_clone_machine(client, "a"), "alpha", sync=False) as alpha,
        machine_online(client, no_clone_machine(client, "b"), "beta", sync=False) as beta,
    ):
        card = _card(client, project["id"])
        assert _move(client, card)["status"] == "waiting_clone"
        request = pending(client, project)
        assert request is not None and len(request["machines"]) == 2
        beta_id = next(m["runner_id"] for m in request["machines"] if m["runner_name"] == "beta")
        assert confirm(client, project, request["request_id"], beta_id).status_code == 200
        assert sync_runner(alpha) == []
        [clone] = sync_runner(beta)
        assert clone["type"] == "CLONE_REQUEST"
        # Once cloned, the card runs with no other action, on the machine that has the clone (CA-01, CA-03).
        [dispatch] = _dispatches(_cloned(beta, project, request["request_id"]))
        assert dispatch["task_id"] == card["id"]
        assert _dispatches(sync_runner(alpha)) == []
        assert card_of(client, card)["status"] == "running"


def test_a_colleagues_machine_never_counts(client: TestClient, login_as: Any) -> None:
    project = _project(client)
    _, other = login_as()
    _, their_token = issue(other.id, scope="runner")
    with client.websocket_connect("/ws/runners") as theirs:
        register_runner(theirs, their_token, "theirs", sync=False)
        card = _card(client, project["id"])
        # The requester has no machine online: `queued`, and no request on the colleague's machine (CA-02, RNF-02).
        assert _move(client, card)["status"] == "queued"
        assert sync_runner(theirs) == []
    assert clone_requests(project) == []


def test_the_requests_lifecycle_is_logged(client: TestClient, caplog: pytest.LogCaptureFixture) -> None:
    project = _project(client)
    caplog.set_level(logging.INFO)
    with machine_online(client, no_clone_machine(client), "laptop", sync=False) as runner:
        first = _card(client, project["id"], "First")
        _move(client, first)
        refused = pending(client, project)
        assert refused is not None
        assert refuse(client, project, refused["request_id"]).status_code == 200
        assert client.post(f"/api/v1/cards/{first['id']}/retry").status_code == 200
        request = pending(client, project)
        assert request is not None
        assert confirm(client, project, request["request_id"]).status_code == 200
        sync_runner(runner)
        _cloned(runner, project, request["request_id"])
    logs = caplog.text
    repo_id = project["repositories"][0]["id"]
    # Creation, confirmation, refusal and result, each with the request, the repository and the machine (RNF-07).
    assert f"Clone request {refused['request_id']} awaiting confirmation: repository {repo_id}" in logs
    assert f"Clone request/batch {refused['request_id']} refused: project {project['id']}" in logs
    assert f"Clone request/batch {request['request_id']} confirmed: project {project['id']} on runner laptop" in logs
    assert f"Clone {request['request_id']} of repository {repo_id} on runner laptop: success" in logs
