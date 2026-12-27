"""Clones per repository (v16, D3, D5, D14), end to end: a card needs only its target repository's clone, a
multi-repository batch has one request per missing repository and resumes only once it is whole, an ended
request fails only the items that waited on it, and multi-repository card generation needs v16."""

import contextlib
import uuid
from collections.abc import Iterator
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import CloneStatus, ProjectRepository
from app.schemas.ws_messages import MIN_RUNNER_PROTOCOL_VERSION
from tests.conftest import (
    simulate_protocol,
    RUNNER_REPOS,
    issue_token,
    machine_online,
    make_chain,
    make_project,
    run_db,
    runner_online,
    sync_runner,
)
from tests.test_clone_confirmation_api import confirm, pending, refuse
from tests.test_discover_api import create
from tests.test_discover_waiting_clone import idea_body
from tests.test_dispatch_requester import _card, _dispatches, _move
from tests.test_epic_execution import dispatches as epic_dispatches
from tests.test_epic_execution import finish as finish_epic_job
from tests.test_epic_repositories import decision, refined
from tests.test_epic_technical import approve, epic_url
from tests.test_waiting_clone import card_of, clone_requests
from tests.test_websocket_protocol import wait_for

API, WEB = "acme/api", "acme/web"


def _multi_repo_project(client: TestClient) -> dict[str, Any]:
    project = make_project(
        client,
        repositories=[{"repo_url": f"https://github.com/{API}"}, {"repo_url": f"https://github.com/{WEB}"}],
    )
    make_chain(client, project["id"], ("Dev",))
    return project


def _ids(project: dict[str, Any]) -> tuple[str, str]:
    api, web = project["repositories"]
    return api["id"], web["id"]


def _machine(client: TestClient, name: str, repos: list[str]) -> str:
    """A runner token of the signed-in user whose machine reports `repos`."""
    token: str = issue_token(client, name=f"{name}-{uuid.uuid4().hex[:8]}")["token"]
    RUNNER_REPOS[token] = repos
    return token


@contextlib.contextmanager
def _old_machine(client: TestClient, name: str, repos: list[str], protocol_version: int) -> Iterator[Any]:
    with client.websocket_connect("/ws/runners") as ws:
        ws.send_json(
            {
                "type": "RUNNER_REGISTER",
                "token": _machine(client, name, repos),
                "runner_name": name,
                "system_info": {"os": "darwin", "root_dir": "/home/dev/code"},
                "repos": repos,
                "protocol_version": MIN_RUNNER_PROTOCOL_VERSION,
            }
        )
        reply = ws.receive_json()
        assert reply["type"] == "RUNNER_REGISTERED"
        simulate_protocol(reply["runner_id"], protocol_version)  # the minimum is 19: an older runner is simulated
        yield ws


def _legacy_first_link(project: dict[str, Any]) -> None:
    """Migration 0049: the link of a project made before multi-repository keeps the project's own id."""

    async def work(session: AsyncSession) -> None:
        await session.execute(
            update(ProjectRepository)
            .where(ProjectRepository.id == uuid.UUID(project["repositories"][0]["id"]))
            .values(id=uuid.UUID(project["id"]))
        )

    run_db(work)
    project["repositories"][0]["id"] = project["id"]


def _clone_requests_of(runner: Any) -> list[dict[str, Any]]:
    return [m for m in sync_runner(runner) if m["type"] == "CLONE_REQUEST"]


def _result(runner: Any, request: dict[str, Any], status: str = "success", **extra: Any) -> None:
    runner.send_json(
        {
            "type": "CLONE_RESULT",
            "request_id": request["request_id"],
            "repository_id": request["repository_id"],
            "status": status,
            **extra,
        }
    )


def _status_of(project: dict[str, Any], repository_id: str) -> list[CloneStatus]:
    return [r.status for r in clone_requests(project) if str(r.repository_id) == repository_id]


# ---------- criterion 4: a card needs only its target repository's clone (R1, R7) ----------


def test_a_machine_with_only_another_repository_makes_the_card_wait_for_its_target(client: TestClient) -> None:
    project = _multi_repo_project(client)
    api_id, web_id = _ids(project)
    with (
        machine_online(client, _machine(client, "alpha", []), "alpha", sync=False) as alpha,
        machine_online(client, _machine(client, "beta", [WEB]), "beta", sync=False) as beta,
    ):
        card = _card(client, project["id"], repository_id=api_id)
        # beta has a clone of the project, but not the target repository's: no dispatch (R1).
        assert _move(client, card)["status"] == "waiting_clone"
        assert _dispatches(sync_runner(beta)) == []
        # The request is opened for the target repository only.
        [request] = clone_requests(project)
        assert str(request.repository_id) == api_id and request.status == CloneStatus.AWAITING_CONFIRMATION
        assert web_id not in {str(r.repository_id) for r in clone_requests(project)}

        # Confirmed on alpha, then the user clones api by hand on beta, which already served the project:
        # the card goes on there (R7), in its target repository.
        body = pending(client, project)
        assert body is not None
        assert confirm(client, project, body["request_id"], body["runner_id"]).status_code == 200
        sync_runner(alpha)
        beta.send_json({"type": "RUNNER_REPOS", "repos": [API, WEB]})
        [dispatch] = _dispatches(sync_runner(beta))
        assert dispatch["repository_id"] == api_id
        assert card_of(client, card)["status"] == "running"


def test_a_legacy_link_does_not_let_a_machine_with_another_repository_take_the_card(client: TestClient) -> None:
    """The legacy first link has the project's id: a machine with another clone of the project serves the
    project, but not that link (R1)."""
    project = _multi_repo_project(client)
    _legacy_first_link(project)
    with machine_online(client, _machine(client, "beta", [WEB]), "beta", sync=False) as beta:
        card = _card(client, project["id"], repository_id=project["id"])
        assert _move(client, card)["status"] == "waiting_clone"
        assert _dispatches(sync_runner(beta)) == []
        [request] = clone_requests(project)
        assert str(request.repository_id) == project["id"]


def test_a_clone_missing_result_on_a_legacy_link_does_not_loop_on_the_machine(client: TestClient) -> None:
    """D6, R5: the legacy link's id is the project's; forgetting the project alone left the link served."""
    project = make_project(client)
    make_chain(client, project["id"], ("Dev",))
    _legacy_first_link(project)
    card = _card(client, project["id"])
    with runner_online(client, project) as runner:
        assert _move(client, card)["status"] == "running"
        [dispatch] = _dispatches(sync_runner(runner))
        runner.send_json(
            {
                "type": "JOB_FINISHED",
                "task_id": card["id"],
                "job_id": dispatch["job_id"],
                "status": "failed",
                "error_code": "clone_missing",
            }
        )
        assert _dispatches(sync_runner(runner)) == []
        assert card_of(client, card)["status"] == "waiting_clone"


# ---------- criterion 5: one request per missing repository, resumed once the batch is whole ----------


def test_a_batch_resumes_the_turn_only_once_every_clone_is_in_place(client: TestClient) -> None:
    project = _multi_repo_project(client)
    api_id, web_id = _ids(project)
    with machine_online(client, _machine(client, "alpha", []), "alpha", sync=False) as alpha:
        idea = create(client, project)
        assert idea["active_turn"]["status"] == "waiting_clone"
        # One request per missing repository, in one batch, and the modal counts them per machine.
        requests = clone_requests(project)
        assert sorted(str(r.repository_id) for r in requests) == sorted([api_id, web_id])
        assert len({r.batch_id for r in requests}) == 1 and requests[0].batch_id is not None
        body = pending(client, project)
        assert body is not None
        assert [m["missing"] for m in body["machines"]] == [2]

        assert confirm(client, project, body["request_id"]).status_code == 200
        sent = {m["repository_id"]: m for m in _clone_requests_of(alpha)}
        assert set(sent) == {api_id, web_id}

        alpha.send_json({"type": "RUNNER_REPOS", "repos": [API]})
        _result(alpha, sent[api_id], cloned=True)
        assert [m for m in sync_runner(alpha) if m["type"] == "DISCOVER_DISPATCH"] == []
        assert idea_body(client, idea)["active_turn"]["status"] == "waiting_clone"

        alpha.send_json({"type": "RUNNER_REPOS", "repos": [API, WEB]})
        _result(alpha, sent[web_id], cloned=True)
        assert len([m for m in sync_runner(alpha) if m["type"] == "DISCOVER_DISPATCH"]) == 1
        assert idea_body(client, idea)["active_turn"]["status"] == "running"


def test_confirming_a_batch_on_another_machine_clones_every_repository_it_lacks(client: TestClient) -> None:
    """R6: the batch was opened for what the pre-selected machine lacked; the chosen one lacks more."""
    project = _multi_repo_project(client)
    api_id, web_id = _ids(project)
    with (
        machine_online(client, _machine(client, "alpha", [API]), "alpha", sync=False),
        machine_online(client, _machine(client, "beta", []), "beta", sync=False) as beta,
    ):
        idea = create(client, project)
        assert idea["active_turn"]["status"] == "waiting_clone"
        # alpha, pre-selected, lacks web only; beta lacks both, as the modal shows.
        [only_web] = clone_requests(project)
        assert str(only_web.repository_id) == web_id
        body = pending(client, project)
        assert body is not None
        missing = {m["runner_name"]: m["missing"] for m in body["machines"]}
        assert missing == {"alpha": 1, "beta": 2}
        beta_id = next(m["runner_id"] for m in body["machines"] if m["runner_name"] == "beta")

        assert confirm(client, project, body["request_id"], beta_id).status_code == 200
        sent = {m["repository_id"] for m in _clone_requests_of(beta)}
        assert sent == {api_id, web_id}
        assert {r.batch_id for r in clone_requests(project)} == {only_web.batch_id}


def test_an_ended_request_fails_only_the_items_that_waited_on_it(client: TestClient) -> None:
    """R2: the card waits on its target repository, the turn on the batch. Refusing the card's request leaves
    the turn waiting; a failed batch item fails the turn naming the repository, keeps the completed clone and
    leaves the card waiting. Card jobs need protocol 20 (epic 1cc2aba3, D8): the card's request goes to `zeta`
    (v19) and the batch to the older `alpha` (v16, first by name); a clone that completes on `alpha` cannot run
    the card, which asks for a clone on `zeta`."""
    project = _multi_repo_project(client)
    api_id, web_id = _ids(project)
    with (
        _old_machine(client, "alpha", [], 16) as alpha,
        machine_online(client, _machine(client, "zeta", []), "zeta", sync=False) as zeta,
    ):
        sync_runner(alpha)
        card = _card(client, project["id"], repository_id=api_id)
        assert _move(client, card)["status"] == "waiting_clone"
        [single] = clone_requests(project)
        assert str(single.repository_id) == api_id and single.batch_id is None
        # Multi-repository planning needs v16 only: the batch goes to alpha (D3).
        idea = create(client, project)
        assert idea["active_turn"]["status"] == "waiting_clone"
        batch = [r for r in clone_requests(project) if r.batch_id is not None]
        assert sorted(str(r.repository_id) for r in batch) == sorted([api_id, web_id])

        assert refuse(client, project, str(single.id)).status_code == 200
        assert idea_body(client, idea)["active_turn"]["status"] == "waiting_clone"
        # The card's repository still has the batch's request active: it keeps waiting for it.
        assert card_of(client, card)["status"] == "waiting_clone"

        assert confirm(client, project, str(batch[0].batch_id)).status_code == 200
        sent = {m["repository_id"]: m for m in _clone_requests_of(alpha)}
        assert set(sent) == {api_id, web_id}
        _result(alpha, sent[web_id], "failed", category="network", message="Rede.")
        sync_runner(alpha)
        body = idea_body(client, idea)
        assert body["active_turn"] is None
        assert body["messages"][-1]["body"] == f"Não foi possível clonar {WEB}: Rede."
        assert card_of(client, card)["status"] == "waiting_clone"

        alpha.send_json({"type": "RUNNER_REPOS", "repos": [API]})
        _result(alpha, sent[api_id], cloned=True)
        # The clone is in place, but only on a machine below protocol 20: no card job goes there, and the card
        # asks for a clone on the machine that can run it.
        assert _dispatches(sync_runner(alpha)) == []
        assert CloneStatus.SUCCEEDED in _status_of(project, api_id)
        assert _status_of(project, web_id) == [CloneStatus.FAILED]
        assert _dispatches(sync_runner(zeta)) == []
        assert card_of(client, card)["status"] == "waiting_clone"
        assert _status_of(project, api_id)[-1] == CloneStatus.AWAITING_CONFIRMATION


# ---------- criterion 3: multi-repository card generation needs v16 ----------


def test_multi_repo_card_generation_with_only_v15_machines_fails_as_runner_outdated(client: TestClient) -> None:
    project = make_project(
        client,
        repositories=[{"repo_url": f"https://github.com/{API}"}, {"repo_url": f"https://github.com/{WEB}"}],
    )
    with runner_online(client, project) as runner:
        epic, _ = refined(client, project, runner, [decision("API e web", [API, WEB])])
    approved = approve(client, epic)
    assert approved.status_code == 200, approved.text
    with _old_machine(client, "old", [API, WEB], 15) as old:
        # Each repository's preparation runs on v15 too; the generation spans both and needs v16.
        [prepare_api] = epic_dispatches(old)
        # v15 has no repository_id: the repository travels as its URL.
        assert (prepare_api["action"], prepare_api["repo_url"]) == ("prepare", f"https://github.com/{API}")
        [prepare_web] = finish_epic_job(old, prepare_api, pr_url="https://github.com/acme/api/pull/7", pr_state="open")
        assert (prepare_web["action"], prepare_web["repo_url"]) == ("prepare", f"https://github.com/{WEB}")
        assert finish_epic_job(old, prepare_web, pr_url="https://github.com/acme/web/pull/3", pr_state="open") == []
        wait_for(lambda: client.get(epic_url(epic)).json()["job_state"] is None)
    body = client.get(epic_url(epic)).json()
    assert body["job_action"] == "generate_cards"
    assert "protocolo v16" in (body["prepare_error"] or "")


def test_a_generation_with_one_affected_repository_runs_on_a_v15_machine(client: TestClient) -> None:
    """D12: with only one affected repository the generation keeps the single-repository path of v14/v15."""
    project = make_project(
        client,
        repositories=[{"repo_url": f"https://github.com/{API}"}, {"repo_url": f"https://github.com/{WEB}"}],
    )
    with runner_online(client, project) as runner:
        epic, _ = refined(client, project, runner, [decision("Só a API", [API])])
    assert approve(client, epic).status_code == 200
    with _old_machine(client, "old", [API], 15) as old:
        [prepare] = epic_dispatches(old)
        [generate] = finish_epic_job(old, prepare, pr_url="https://github.com/acme/api/pull/7", pr_state="open")
    assert (generate["action"], generate["repo_url"]) == ("generate_cards", f"https://github.com/{API}")
    assert clone_requests(project) == []
