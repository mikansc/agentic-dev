"""From an approved epic to its feature branch, ADRs, draft PR and cards (feature 029, US4)."""

import json
from typing import Any

from fastapi.testclient import TestClient

from tests.conftest import make_project, runner_online, sync_runner
from tests.test_epic_technical import THREE, approve, close_with, epic_url, refined_epic, review
from tests.test_websocket_protocol import wait_for

WITH_ADR = {
    **THREE,
    "decisions": [
        {**THREE["decisions"][0], "title": "Sessões no Redis", "adr": "# ADR: sessões\n\nRedis."},
        *THREE["decisions"][1:],
    ],
}
CARDS = {
    "type": "cards",
    "cards": [
        {"title": "Login com GitHub", "description": "Critérios", "requirement_refs": ["RF-01"], "decision_keys": ["D1", "D9"]},
        {"title": "Logs", "description": "", "requirement_refs": [], "decision_keys": ["d2"]},
    ],
}


def dispatches(runner: Any) -> list[dict[str, Any]]:
    return [m for m in sync_runner(runner) if m["type"] == "EPIC_DISPATCH"]


def finish(runner: Any, dispatch: dict[str, Any], status: str = "success", **extra: Any) -> list[dict[str, Any]]:
    """The runner ends the epic job; returns the EPIC_DISPATCH messages the cloud sent next."""
    runner.send_json(
        {
            "type": "EPIC_FINISHED",
            "epic_id": dispatch["epic_id"],
            "job_id": dispatch["job_id"],
            "action": dispatch["action"],
            "status": status,
            **extra,
        }
    )
    return dispatches(runner)


def refine_and_approve(
    client: TestClient, project: dict[str, Any], runner: Any, board_id: str | None = None
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    epic, idea = refined_epic(client, project, runner)
    # Replace the initial decisions by ones with an ADR: review D1 and give it one.
    assert review(client, epic, [{"key": "D1"}]).status_code == 202
    sync_runner(runner)
    close_with(client, epic, idea, runner, {"type": "decisions", "decisions": [{**WITH_ADR["decisions"][0], "key": "D1"}]})
    response = approve(client, epic, revision=2, board_id=board_id)
    assert response.status_code == 200, response.text
    [prepare] = dispatches(runner)
    return response.json(), idea, prepare


def test_approval_prepares_the_branch_then_generates_the_cards(client: TestClient) -> None:
    project = make_project(client)
    other = client.post(f"/api/v1/projects/{project['id']}/boards", json={"name": "Speckit", "prefix": "SPEC"}).json()
    with runner_online(client, project) as runner:
        epic, _, prepare = refine_and_approve(client, project, runner, board_id=other["id"])
        assert epic["job_action"] == "prepare" and epic["job_state"] == "running"

        id8 = epic["id"][:8]
        assert prepare["action"] == "prepare" and prepare["base_branch"] == "main"
        assert prepare["feature_branch"].startswith(f"epic/{id8}-")
        assert prepare["adrs"] == [{"path": f"docs/adr/{id8}-D1-sessoes-no-redis.md", "content": "# ADR: sessões\n\nRedis."}]
        assert prepare["pr"]["title"] == epic["title"] and "**D1** Sessões no Redis" in prepare["pr"]["body"]
        assert prepare["commit_message"]

        [generate] = finish(runner, prepare, pr_url="https://github.com/acme/demo/pull/7", pr_state="open")
        after_prepare = client.get(epic_url(epic)).json()
        assert after_prepare["feature_branch"] == prepare["feature_branch"]
        assert (after_prepare["feature_pr_url"], after_prepare["feature_pr_state"]) == ("https://github.com/acme/demo/pull/7", "open")
        assert after_prepare["status"] == "preparing" and after_prepare["job_action"] == "generate_cards"

        assert generate["action"] == "generate_cards" and generate["context"]["scope"] == "all"
        assert [s["name"] for s in generate["steps"]] == ["Gerador de cards"]
        assert [d["key"] for d in generate["context"]["decisions"]] == ["D1", "D2", "D3"]
        assert generate["context"]["prd"] and generate["context"]["existing_cards"] == []
        assert finish(runner, generate, output="```json\n" + json.dumps(CARDS) + "\n```") == []

    body = client.get(epic_url(epic)).json()
    assert body["status"] == "executing" and body["job_action"] is None and body["job_state"] is None
    assert body["cards_generated_revision"] == 2
    cards = sorted(body["cards"], key=lambda c: c["number"])
    assert [(c["title"], c["board_id"], c["column"], c["key"]) for c in cards] == [
        ("Login com GitHub", other["id"], "backlog", "SPEC-1"),
        ("Logs", other["id"], "backlog", "SPEC-2"),
    ]
    assert cards[0]["requirement_refs"] == ["RF-01"] and cards[0]["decision_keys"] == ["D1"]  # D9 is not a decision
    assert cards[1]["decision_keys"] == ["D2"]


def test_invalid_cards_fail_the_preparation_and_retry_repeats_the_step(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        epic, _, prepare = refine_and_approve(client, project, runner)
        [generate] = finish(runner, prepare, pr_url="https://github.com/acme/demo/pull/7", pr_state="open")
        finish(runner, generate, output="Não consegui.")
        failed = client.get(epic_url(epic)).json()
        assert failed["status"] == "prepare_failed" and failed["prepare_error"] == "Resposta do gerador de cards inválida"
        assert failed["job_action"] == "generate_cards" and failed["job_state"] is None

        retried = client.post(epic_url(epic, "/prepare/retry"))
        assert retried.status_code == 200, retried.text
        [again] = dispatches(runner)
        assert again["action"] == "generate_cards"
        assert retried.json()["status"] == "preparing" and retried.json()["prepare_error"] is None


def test_prepare_failure_and_retry(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        epic, _, prepare = refine_and_approve(client, project, runner)
        finish(runner, prepare, status="failed", error="git push recusado")
        failed = client.get(epic_url(epic)).json()
        assert (failed["status"], failed["prepare_error"], failed["feature_branch"]) == ("prepare_failed", "git push recusado", None)
        assert client.post(epic_url(epic, "/cards/generate")).json()["code"] == "epic_state"
        assert client.post(epic_url(epic, "/prepare/retry")).status_code == 200
        [again] = dispatches(runner)
    assert again["action"] == "prepare"
    assert client.post(epic_url(epic, "/prepare/retry")).json()["code"] == "epic_state"


def test_reapproval_updates_the_adrs_and_cards_come_for_the_changes(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        epic, idea, prepare = refine_and_approve(client, project, runner)
        [generate] = finish(runner, prepare, pr_url="https://github.com/acme/demo/pull/7", pr_state="open")
        finish(runner, generate, output=json.dumps(CARDS))

        # D3 changes in a review round; re-approving only updates the ADRs on the branch.
        assert review(client, epic, [{"key": "D3", "comment": "Rever"}], revision=2).status_code == 202
        sync_runner(runner)
        close_with(client, epic, idea, runner, {"type": "decisions", "decisions": [{**THREE["decisions"][2], "key": "D3", "title": "D3 revisada"}]})
        assert approve(client, epic, revision=3).status_code == 200
        [update] = dispatches(runner)
        assert update["action"] == "update_adrs" and update["feature_branch"] == prepare["feature_branch"]
        assert finish(runner, update) == []
        body = client.get(epic_url(epic)).json()
        assert body["status"] == "executing" and body["cards_generated_revision"] == 2 and body["approved_revision"] == 3
        assert len(body["cards"]) == 2

        response = client.post(epic_url(epic, "/cards/generate"))
        assert response.status_code == 202, response.text
        [changed] = dispatches(runner)

    assert changed["action"] == "generate_cards" and changed["context"]["scope"] == "changed"
    assert [d["key"] for d in changed["context"]["decisions"]] == ["D3"]
    assert {c["title"] for c in changed["context"]["existing_cards"]} == {"Login com GitHub", "Logs"}


def test_without_a_runner_the_job_waits_and_leaves_when_one_connects(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        epic, idea = refined_epic(client, project, runner)
    response = approve(client, epic)
    assert response.json()["job_state"] == "queued" and response.json()["status"] == "preparing"
    with runner_online(client, project) as runner:
        [prepare] = dispatches(runner)
        assert prepare["action"] == "prepare"
        assert client.get(epic_url(epic)).json()["job_state"] == "running"
    # The runner left during the job: the preparation fails and can be retried.
    wait_for(lambda: client.get(epic_url(epic)).json()["status"] == "prepare_failed")
    assert "desconectou" in client.get(epic_url(epic)).json()["prepare_error"]


def test_epic_jobs_wait_for_a_free_slot(client: TestClient) -> None:
    project = make_project(client)
    client.patch(f"/api/v1/projects/{project['id']}", json={"max_parallel": 1})
    with runner_online(client, project) as runner:
        first, _, prepare = refine_and_approve(client, project, runner)
        second, _ = refined_epic(client, project, runner)
        waiting = approve(client, second).json()
        assert waiting["job_state"] == "queued"
        queue = client.get(f"/api/v1/projects/{project['id']}/slot-queue").json()["items"]
        assert queue == [{"kind": "epic", "card_id": None, "board_id": None, "epic_id": second["id"], "position": 1}]

        # The first epic's next job (cards) inherits its slot; the second keeps waiting.
        [generate] = finish(runner, prepare, pr_url="https://github.com/acme/demo/pull/1", pr_state="open")
        assert generate["epic_id"] == first["id"]
        [next_prepare] = finish(runner, generate, output=json.dumps(CARDS))
    assert next_prepare["epic_id"] == second["id"] and next_prepare["action"] == "prepare"
