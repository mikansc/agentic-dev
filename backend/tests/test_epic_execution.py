"""From an approved epic to its feature branch, ADRs, draft PR and cards (feature 029, US4)."""

import json
from typing import Any

from fastapi.testclient import TestClient

from app.services.orchestrator import orchestrator
from tests.conftest import default_board, make_agent, make_project, runner_online, set_column_pipelines, sync_runner
from tests.test_epic_technical import (
    THREE,
    approve,
    close_with,
    empty_stage_with_agents,
    epic_url,
    refined_epic,
    review,
)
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


def test_generated_cards_keep_the_envelope_order_at_the_end_of_the_backlog(client: TestClient) -> None:
    project = make_project(client)
    for title in ("Antigo 1", "Antigo 2"):
        response = client.post(f"/api/v1/projects/{project['id']}/cards", json={"title": title})
        assert response.status_code == 201, response.text
    ordered = {
        "type": "cards",
        "cards": [
            {"title": t, "description": "## Objetivo", "requirement_refs": ["RF-01"], "decision_keys": ["D1"]}
            for t in ("A", "B", "C")
        ],
    }
    with runner_online(client, project) as runner:
        epic, _, prepare = refine_and_approve(client, project, runner)
        [generate] = finish(runner, prepare, pr_url="https://github.com/acme/demo/pull/7", pr_state="open")
        assert finish(runner, generate, output=json.dumps(ordered)) == []

    board = default_board(client, project["id"])
    cards = client.get(f"/api/v1/projects/{project['id']}/board", params={"board_id": board["id"]}).json()
    backlog = sorted((c for c in cards if c["column"] == "backlog"), key=lambda c: c["position"])
    assert [c["title"] for c in backlog] == ["Antigo 1", "Antigo 2", "A", "B", "C"]
    positions = [c["position"] for c in backlog]
    assert positions == sorted(set(positions))
    assert client.get(epic_url(epic)).json()["status"] == "executing"


def test_a_writer_card_generator_gets_the_default_under_the_fallback_name(client: TestClient) -> None:
    project = empty_stage_with_agents(client, "card_generation", {"Gerador de cards": {"can_write": True}})
    with runner_online(client, project) as runner:
        _, _, prepare = refine_and_approve(client, project, runner)
        [generate] = finish(runner, prepare, pr_url="https://github.com/acme/demo/pull/7", pr_state="open")
        assert [(s["name"], s["can_write"]) for s in generate["steps"]] == [("Gerador de cards (padrão)", False)]
    pipeline = client.get(f"/api/v1/projects/{project['id']}/pipeline").json()
    assert [s["agent"]["name"] for s in pipeline["card_generation"]] == ["Gerador de cards (padrão)"]


def test_without_a_usable_card_generator_the_preparation_fails(client: TestClient) -> None:
    project = empty_stage_with_agents(
        client,
        "card_generation",
        {"Gerador de cards": {"can_write": True}, "Gerador de cards (padrão)": {"can_write": True}},
    )
    with runner_online(client, project) as runner:
        epic, _, prepare = refine_and_approve(client, project, runner)
        assert finish(runner, prepare, pr_url="https://github.com/acme/demo/pull/7", pr_state="open") == []
        failed = client.get(epic_url(epic)).json()
    assert failed["status"] == "prepare_failed" and "Gerador de cards" in failed["prepare_error"]
    assert failed["job_action"] == "generate_cards" and failed["job_state"] is None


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


def test_epic_jobs_wait_for_a_free_slot(client: TestClient, monkeypatch) -> None:
    from app.services import orchestrator as orchestrator_module

    monkeypatch.setattr(orchestrator_module, "DEFAULT_MAX_PARALLEL", 1)
    project = make_project(client)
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


# ---------- execution on the feature branch and conclusion (US5) ----------


def executing_epic(client: TestClient, project: dict[str, Any], runner: Any) -> tuple[dict[str, Any], str]:
    """An epic whose two cards were generated on the default board, and its feature branch."""
    epic, _, prepare = refine_and_approve(client, project, runner)
    [generate] = finish(runner, prepare, pr_url="https://github.com/acme/demo/pull/7", pr_state="open")
    finish(runner, generate, output=json.dumps(CARDS))
    body = client.get(epic_url(epic)).json()
    assert body["status"] == "executing"
    return body, prepare["feature_branch"]


def job_dispatches(runner: Any) -> list[dict[str, Any]]:
    return [m for m in sync_runner(runner) if m["type"] == "JOB_DISPATCH"]


def move(client: TestClient, card: dict[str, Any], column: str) -> None:
    response = client.post(f"/api/v1/cards/{card['id']}/move", json={"column": column})
    assert response.status_code == 200, response.text


def card_finished(runner: Any, dispatch: dict[str, Any], status: str = "success", **extra: Any) -> list[dict[str, Any]]:
    runner.send_json(
        {"type": "JOB_FINISHED", "task_id": dispatch["task_id"], "job_id": dispatch["job_id"], "status": status, **extra}
    )
    return sync_runner(runner)


def test_epic_cards_start_from_the_feature_branch(client: TestClient) -> None:
    project = make_project(client)
    dev = make_agent(client, project["id"], name="Dev")
    set_column_pipelines(client, project["id"], {"doing": ([{"agent_id": dev["id"]}], False)})
    standalone = client.post(f"/api/v1/projects/{project['id']}/cards", json={"title": "Avulso"}).json()
    with runner_online(client, project) as runner:
        epic, branch = executing_epic(client, project, runner)
        card = next(c for c in epic["cards"] if c["title"] == "Login com GitHub")
        move(client, card, "doing")
        [epic_job] = job_dispatches(runner)
        move(client, standalone, "doing")
        [standalone_job] = job_dispatches(runner)

    assert epic_job["base_branch"] == branch and epic_job["actions"] == []
    assert epic_job["epic"]["feature_branch"] == branch and epic_job["epic"]["title"] == epic["title"]
    assert [d["key"] for d in epic_job["epic"]["decisions"]] == ["D1"]
    assert standalone_job["base_branch"] == "main" and standalone_job["epic"] is None


def test_final_column_merges_into_the_feature_branch_and_the_last_card_finalizes_the_pr(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        epic, branch = executing_epic(client, project, runner)
        first, second = sorted(epic["cards"], key=lambda c: c["number"])
        # The final column has no agents: epic cards still get a job that merges their PR.
        move(client, first, "production")
        [merge] = job_dispatches(runner)
        assert (merge["actions"], merge["steps"], merge["base_branch"]) == (["merge_pull_request"], [], branch)
        card_finished(runner, merge, pr_url="https://github.com/acme/demo/pull/8", pr_merged=True)
        done = client.get(f"/api/v1/cards/{first['id']}").json()
        assert done["is_archived"] and done["pr_merged_at"] is not None
        assert done["pr_url"] == "https://github.com/acme/demo/pull/8"
        assert client.get(epic_url(epic)).json()["status"] == "executing"

        move(client, second, "production")
        [merge2] = job_dispatches(runner)
        messages = card_finished(runner, merge2, pr_merged=True)
        [finalize] = [m for m in messages if m["type"] == "EPIC_DISPATCH"]
        assert finalize["action"] == "finalize_pr" and finalize["feature_branch"] == branch
        assert "## Cards" in finalize["pr"]["body"] and "Login com GitHub" in finalize["pr"]["body"]
        assert client.get(epic_url(epic)).json()["status"] == "ready_for_merge"
        # A finalize_pr takes no slot: it is not part of the queue.
        assert client.get(f"/api/v1/projects/{project['id']}/slot-queue").json()["items"] == []

        assert finish(runner, finalize, pr_url="https://github.com/acme/demo/pull/7", pr_state="open") == []
        ready = client.get(epic_url(epic)).json()
        assert (ready["status"], ready["feature_pr_state"], ready["job_action"]) == ("ready_for_merge", "open", None)

        # The poller checks the PR: still closed without merge, then merged.
        assert client.portal is not None
        client.portal.call(orchestrator.check_feature_prs, None)
        [check] = dispatches(runner)
        assert check["action"] == "check_pr"
        finish(runner, check, pr_state="closed", pr_url="https://github.com/acme/demo/pull/7")
        closed = client.get(epic_url(epic)).json()
        assert (closed["status"], closed["feature_pr_state"]) == ("ready_for_merge", "closed")

        client.portal.call(orchestrator.check_feature_prs, None)
        [check2] = dispatches(runner)
        runner.send_json(
            {"type": "EPIC_FINISHED", "epic_id": epic["id"], "job_id": check2["job_id"], "action": "check_pr",
             "status": "success", "pr_state": "merged", "pr_url": "https://github.com/acme/demo/pull/7"}
        )
        released = [m for m in sync_runner(runner) if m["type"] == "WORKTREE_RELEASE"]

    completed = client.get(epic_url(epic)).json()
    assert (completed["status"], completed["feature_pr_state"]) == ("completed", "merged")
    assert completed["completed_at"] is not None
    assert released == [{"type": "WORKTREE_RELEASE", "project_id": project["id"], "kind": "epic", "id": epic["id"]}]


def test_merge_conflict_sends_the_card_back_to_its_last_agent_column(client: TestClient) -> None:
    project = make_project(client)
    dev = make_agent(client, project["id"], name="Dev")
    reviewer = make_agent(client, project["id"], name="Reviewer")
    set_column_pipelines(
        client,
        project["id"],
        {"doing": ([{"agent_id": dev["id"]}], False), "review": ([{"agent_id": reviewer["id"]}], False)},
    )
    with runner_online(client, project) as runner:
        epic, branch = executing_epic(client, project, runner)
        card = epic["cards"][0]
        move(client, card, "production")
        [merge] = job_dispatches(runner)
        messages = card_finished(
            runner, merge, status="failed", error_code="merge_conflict", error="PR não mergeável"
        )
        [resolve] = [m for m in messages if m["type"] == "JOB_DISPATCH"]

    assert resolve["column"] == "review" and resolve["base_branch"] == branch
    assert resolve["handoff"]["column_key"] == "production"
    assert any(branch in item for item in resolve["handoff"]["content"]["pending"])
    back = client.get(f"/api/v1/cards/{card['id']}").json()
    assert back["column"] == "review" and back["merge_conflict_at"] is not None and not back["is_archived"]


def test_deleting_the_last_active_card_finalizes_the_pr(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        epic, _ = executing_epic(client, project, runner)
        first, second = epic["cards"]
        move(client, first, "production")
        [merge] = job_dispatches(runner)
        card_finished(runner, merge, pr_merged=True)
        response = client.request("DELETE", f"/api/v1/cards/{second['id']}")
        assert response.status_code == 204, response.text
        [finalize] = dispatches(runner)
    assert finalize["action"] == "finalize_pr"
    assert client.get(epic_url(epic)).json()["status"] == "ready_for_merge"
