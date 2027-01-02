"""From an approved epic to its feature branch, ADRs, draft PR and cards (feature 029, US4)."""

import json
import logging
import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.models import CardType
from app.schemas.ws_messages import ADR_COMMENT_PROTOCOL_VERSION, RUNNER_PROTOCOL_VERSION
from app.services.orchestrator import orchestrator
from tests.conftest import (
    RUNNER_REPOS,
    default_board,
    edit_columns,
    make_agent,
    make_project,
    runner_online,
    set_card,
    set_column_pipelines,
    set_machine_limit,
    sync_runner,
)
from tests.test_epic_technical import (
    THREE,
    approve,
    close_with,
    conversation,
    empty_stage_with_agents,
    epic_url,
    refined_epic,
    review,
)
from tests.test_models_api import make_model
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
        assert [(pr["url"], pr["state"], pr["label"]) for pr in after_prepare["feature_prs"]] == [
            ("https://github.com/acme/demo/pull/7", "open", "acme/demo")
        ]
        assert after_prepare["status"] == "preparing" and after_prepare["job_action"] == "generate_cards"

        assert generate["action"] == "generate_cards" and generate["context"]["scope"] == "all"
        assert [s["name"] for s in generate["steps"]] == ["Gerador de cards"]
        assert [d["key"] for d in generate["context"]["decisions"]] == ["D1", "D2", "D3"]
        assert generate["context"]["prd"]
        assert generate["context"]["existing_cards"] == []
        assert finish(runner, generate, output="```json\n" + json.dumps(CARDS) + "\n```") == []

    body = client.get(epic_url(epic)).json()
    assert body["status"] == "executing" and body["job_action"] is None and body["job_state"] is None
    assert body["cards_generated_revision"] == 2
    cards = sorted((c for c in body["cards"] if c["type"] != "epic"), key=lambda c: c["number"])
    assert [(c["title"], c["board_id"], c["column"], c["key"]) for c in cards] == [
        ("Login com GitHub", other["id"], "backlog", "SPEC-1"),
        ("Logs", other["id"], "backlog", "SPEC-2"),
    ]
    assert cards[0]["requirement_refs"] == ["RF-01"] and cards[0]["decision_keys"] == ["D1"]  # D9 is not a decision
    assert cards[1]["decision_keys"] == ["D2"]
    # Cards prepared by the epic are Tarefa (D5).
    assert {c["type"] for c in cards} == {"task"}


def test_generate_cards_dispatch_carries_the_agent_effort(client: TestClient) -> None:
    """D7: the card generation step carries the effort of its agent in EPIC_DISPATCH."""
    project = make_project(client)
    model = make_model(client, "Effortful", "effortful-model", available_efforts=["low", "high"])
    generator = next(
        a for a in client.get(f"/api/v1/projects/{project['id']}/agents").json() if a["name"] == "Gerador de cards"
    )
    patched = client.patch(
        f"/api/v1/projects/{project['id']}/agents/{generator['id']}",
        json={"model_id": model["id"], "effort": "high"},
    )
    assert patched.status_code == 200, patched.text

    with runner_online(client, project) as runner:
        _, _, prepare = refine_and_approve(client, project, runner)
        [generate] = finish(runner, prepare, pr_url="https://github.com/acme/demo/pull/7", pr_state="open")

    assert generate["action"] == "generate_cards"
    assert [(s["name"], s["model"], s["effort"]) for s in generate["steps"]] == [
        ("Gerador de cards", "effortful-model", "high")
    ]


def test_epic_dispatch_carries_the_workspace_repositories(client: TestClient) -> None:
    """D4/D14: a preparation brings the same `repositories` as a discover turn; the generation brings the affected
    repository checked out at the feature branch, and the context names it with its folder."""
    project = make_project(client)
    with runner_online(client, project) as runner:
        _, _, prepare = refine_and_approve(client, project, runner)
        [generate] = finish(runner, prepare, pr_url="https://github.com/acme/demo/pull/7", pr_state="open")

    repository = {
        "repository_id": project["repositories"][0]["id"],
        "repo_url": "https://github.com/acme/demo",
        "label": "acme/demo",
        "folder": "demo",
    }
    branch = prepare["feature_branch"]
    assert prepare["repositories"] == [{**repository, "base_branch": "main"}]
    assert generate["repositories"] == [{**repository, "base_branch": branch}]
    # The legacy single-repository path of v14/v15 runners keeps its repository and base branch.
    assert (generate["repository_id"], generate["base_branch"]) == (repository["repository_id"], "main")
    assert generate["context"]["repositories"] == [
        {"label": "acme/demo", "slug": "acme/demo", "folder": "demo", "feature_branch": branch}
    ]
    assert {tuple(d["repositories"]) for d in generate["context"]["decisions"]} == {("acme/demo",)}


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
    backlog = sorted(
        (c for c in cards if c["column"] == "backlog" and c["type"] != "epic"),
        key=lambda c: c["position"],
    )
    assert [c["title"] for c in backlog] == ["Antigo 1", "Antigo 2", "A", "B", "C"]
    assert {c["type"] for c in backlog} == {"task"}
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
        assert (failed["status"], failed["prepare_error"], failed["feature_branch"]) == (
            "prepare_failed",
            "Falha ao preparar acme/demo: git push recusado",
            None,
        )
        [repository] = failed["repositories"]
        assert (repository["status"], repository["error"], repository["attempts"], repository["failures"]) == (
            "failed",
            "git push recusado",
            1,
            1,
        )
        assert client.post(epic_url(epic, "/cards/generate")).json()["code"] == "epic_state"
        assert client.post(epic_url(epic, "/prepare/retry")).status_code == 200
        [again] = dispatches(runner)
        # Still preparing while the runner is online; once it disconnects the job fails and a retry is allowed again.
        assert client.post(epic_url(epic, "/prepare/retry")).json()["code"] == "epic_state"
    assert again["action"] == "prepare"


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
        assert len([c for c in body["cards"] if c["type"] != "epic"]) == 2

        response = client.post(epic_url(epic, "/cards/generate"))
        assert response.status_code == 202, response.text
        [changed] = dispatches(runner)
        finish(
            runner,
            changed,
            output=json.dumps(
                {
                    "type": "cards",
                    "cards": [
                        {"title": "D3 revisada", "description": "", "requirement_refs": ["RF-01"], "decision_keys": ["D3"]}
                    ],
                }
            ),
        )

    assert changed["action"] == "generate_cards" and changed["context"]["scope"] == "changed"
    assert [d["key"] for d in changed["context"]["decisions"]] == ["D3"]
    assert {c["title"] for c in changed["context"]["existing_cards"]} == {
        "Login com GitHub",
        "Logs",
    }
    new_cards = [c for c in client.get(epic_url(epic)).json()["cards"] if c["title"] == "D3 revisada"]
    assert [c["type"] for c in new_cards] == ["task"]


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
    set_machine_limit(1)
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


def test_final_column_merges_into_the_feature_branch_without_finalizing_pr(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        epic, branch = executing_epic(client, project, runner)
        controller = next(c for c in epic["cards"] if c["type"] == "epic")
        assert client.request("DELETE", f"/api/v1/cards/{controller['id']}").status_code == 204
        first, second = sorted((c for c in epic["cards"] if c["type"] != "epic"), key=lambda c: c["number"])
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
        assert [m for m in messages if m["type"] == "EPIC_DISPATCH"] == []

    current = client.get(epic_url(epic)).json()
    assert (current["status"], current["job_action"]) == ("executing", None)
    assert [pr["state"] for pr in current["feature_prs"]] == ["open"]


def test_final_column_without_the_merge_option_does_not_merge(client: TestClient) -> None:
    project = make_project(client)
    edit_columns(client, default_board(client, project["id"])["id"], {"production": {"auto_merge": False}})
    with runner_online(client, project) as runner:
        epic, _ = executing_epic(client, project, runner)
        card = next(c for c in epic["cards"] if c["type"] != "epic")
        move(client, card, "production")
        assert job_dispatches(runner) == []
    # The archive option is independent: the card is archived although nothing was merged.
    done = client.get(f"/api/v1/cards/{card['id']}").json()
    assert done["is_archived"] and done["pr_merged_at"] is None


def test_the_merge_follows_the_final_role_not_the_production_key(client: TestClient) -> None:
    project = make_project(client)
    board = default_board(client, project["id"])["id"]
    edit_columns(client, board, {"staging": {"role": "final", "auto_merge": True}, "production": {"role": "free"}})
    with runner_online(client, project) as runner:
        epic, branch = executing_epic(client, project, runner)
        card = next(c for c in epic["cards"] if c["type"] != "epic")
        move(client, card, "production")
        assert job_dispatches(runner) == []
        move(client, card, "staging")
        [merge] = job_dispatches(runner)
    assert (merge["actions"], merge["base_branch"]) == (["merge_pull_request"], branch)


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
        card = next(c for c in epic["cards"] if c["type"] != "epic")
        move(client, card, "production")
        [merge] = job_dispatches(runner)
        messages = card_finished(
            runner, merge, status="failed", error_code="merge_conflict", error="PR não mergeável"
        )
        [resolve] = [m for m in messages if m["type"] == "JOB_DISPATCH"]

    assert resolve["column"] == "review" and resolve["base_branch"] == branch
    # The conflict is a platform notice of the card, not a synthetic handoff version (epic 04edd5a0, D8).
    assert resolve["context_text"] is None
    [notice] = resolve["platform_notices"]
    assert notice["kind"] == "merge_conflict" and f"`{branch}`" in notice["text"]
    back = client.get(f"/api/v1/cards/{card['id']}").json()
    assert back["column"] == "review" and back["merge_conflict_at"] is not None and not back["is_archived"]


def test_deleting_the_last_active_card_keeps_epic_executing(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        epic, _ = executing_epic(client, project, runner)
        controller = next(c for c in epic["cards"] if c["type"] == "epic")
        assert client.request("DELETE", f"/api/v1/cards/{controller['id']}").status_code == 204
        first, second = [c for c in epic["cards"] if c["type"] != "epic"]
        move(client, first, "production")
        [merge] = job_dispatches(runner)
        card_finished(runner, merge, pr_merged=True)
        response = client.request("DELETE", f"/api/v1/cards/{second['id']}")
        assert response.status_code == 204, response.text
        assert dispatches(runner) == []
    current = client.get(epic_url(epic)).json()
    assert current["status"] == "executing" and current["job_action"] is None


# ---------- structured cards envelope normalization (feature 034, T019) ----------


def _seed_cards_normalizer() -> None:
    """Seeds ProviderProfile, ModelCatalogEntry, and AppSettings.structured_output_model_id directly via ORM."""
    import uuid
    from decimal import Decimal
    from sqlalchemy.ext.asyncio import AsyncSession

    from app.core.crypto import encrypt
    from app.models import AppSettings, InstructorMode, ModelCatalogEntry, ModelHarness, ProviderKind, ProviderProfile
    from app.models.app_settings import SINGLETON_ID
    from tests.conftest import run_db

    async def work(session: AsyncSession) -> None:
        profile = ProviderProfile(
            name=f"CardsNorm-{uuid.uuid4().hex[:8]}",
            provider=ProviderKind.GEMINI,
            base_url=None,
            token_encrypted=encrypt("sk-cards-normalizer-secret"),
        )
        session.add(profile)
        await session.flush()
        model = ModelCatalogEntry(
            title=f"CardsNormalizer-{uuid.uuid4().hex[:8]}",
            identifier="gemini-2.5-flash",
            harness=ModelHarness.LITELLM,
            instructor_mode=InstructorMode.JSON,
            provider_profile_id=profile.id,
            input_price_per_mtok=Decimal("0.15"),
            output_price_per_mtok=Decimal("0.60"),
        )
        session.add(model)
        await session.flush()
        settings_row = await session.get(AppSettings, SINGLETON_ID)
        if settings_row is None:
            session.add(AppSettings(id=SINGLETON_ID, structured_output_model_id=model.id))
        else:
            settings_row.structured_output_model_id = model.id

    run_db(work)


def _cards_json_completion(payload: dict[str, Any], *, prompt_tokens: int = 140, completion_tokens: int = 55) -> Any:
    from litellm.types.utils import Choices, Message, ModelResponse, Usage

    return ModelResponse(
        id="resp_cards_norm",
        choices=[Choices(index=0, message=Message(role="assistant", content=json.dumps({"content": payload})))],
        usage=Usage(
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=prompt_tokens + completion_tokens,
        ),
    )


def test_generate_cards_recovers_malformed_envelope_adds_warning_and_records_epic_usage(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """T019: Recover CardsEnvelope when parse_cards_envelope returns None -> cards in order, warning on last run, UsageRecord(BACKEND)."""
    import uuid
    import pytest
    from sqlalchemy import select
    from sqlalchemy.ext.asyncio import AsyncSession

    from app.models import AgentRun, UsageRecord, UsageSource
    from app.services import structured_output
    from tests.conftest import run_db

    _ = pytest
    _seed_cards_normalizer()

    async def normalize_cards(**_kwargs: Any) -> Any:
        return _cards_json_completion(
            {
                "outcome": "extracted",
                "data": {
                    "type": "cards",
                    "cards": [
                        {
                            "title": "Primeiro card",
                            "description": "Critérios 1",
                            "requirement_refs": ["RF-01"],
                            "decision_keys": ["D1"],
                        },
                        {
                            "title": "Segundo card",
                            "description": "Critérios 2",
                            "requirement_refs": ["RF-01"],
                            "decision_keys": ["D2"],
                        },
                        {
                            "title": "Terceiro card",
                            "description": "Critérios 3",
                            "requirement_refs": [],
                            "decision_keys": ["D3"],
                        },
                    ],
                },
            }
        )

    monkeypatch.setattr(structured_output, "acompletion", normalize_cards)

    project = make_project(client)
    malformed_output = (
        "Seguem os cards gerados para o épico:\n"
        "1. Primeiro card (RF-01, D1) - Critérios 1\n"
        "2. Segundo card (RF-01, D2) - Critérios 2\n"
        "3. Terceiro card (D3) - Critérios 3\n"
        "```json\n{\"type\": \"cards\", \"cards\": [BROKEN\n```"
    )

    with runner_online(client, project) as runner:
        epic, _, prepare = refine_and_approve(client, project, runner)
        [generate] = finish(runner, prepare, pr_url="https://github.com/acme/demo/pull/7", pr_state="open")
        runner.send_json({"type": "AGENT_RUN_STARTED", "job_id": generate["job_id"], "step_index": 0})
        runner.send_json(
            {
                "type": "AGENT_RUN_FINISHED",
                "job_id": generate["job_id"],
                "step_index": 0,
                "status": "success",
                "output": malformed_output,
                "warnings": [],
            }
        )
        assert finish(runner, generate, output=malformed_output) == []

    body = client.get(epic_url(epic)).json()
    assert body["status"] == "executing"
    assert body["cards_generated_revision"] == 2
    cards = sorted((c for c in body["cards"] if c["type"] != "epic"), key=lambda c: c["number"])
    assert [c["title"] for c in cards] == ["Primeiro card", "Segundo card", "Terceiro card"]
    assert [c["decision_keys"] for c in cards] == [["D1"], ["D2"], ["D3"]]

    async def inspect_db(session: AsyncSession) -> tuple[AgentRun, list[UsageRecord]]:
        last_run = await session.scalar(
            select(AgentRun)
            .where(AgentRun.job_id == uuid.UUID(generate["job_id"]))
            .order_by(AgentRun.step_index.desc())
            .limit(1)
        )
        assert last_run is not None
        usages = (
            await session.scalars(
                select(UsageRecord).where(
                    UsageRecord.project_id == uuid.UUID(project["id"]),
                    UsageRecord.source == UsageSource.BACKEND,
                )
            )
        ).all()
        return last_run, list(usages)

    last_run, usages = run_db(inspect_db)
    assert any(w.get("code") == "envelope_normalized" for w in last_run.warnings)
    assert len(usages) == 1
    assert usages[0].epic_id == uuid.UUID(epic["id"])
    assert usages[0].stage_kind == "structured_fallback"
    assert usages[0].agent_name == "Normalização estruturada"
    assert usages[0].run_status == "success"
    assert usages[0].input_tokens == 140 and usages[0].output_tokens == 55


def test_generate_cards_unrecoverable_output_fails_prepare_with_zero_cards(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """T019 / SC-002: UnrecoverableOutput in generate_cards fails with PREPARE_FAILED (INVALID_CARDS) and 0 cards."""
    import uuid
    import pytest
    from sqlalchemy import select
    from sqlalchemy.ext.asyncio import AsyncSession

    from app.models import AgentRun, UsageRecord, UsageSource
    from app.services import structured_output
    from tests.conftest import run_db

    _ = pytest
    _seed_cards_normalizer()

    async def unrecoverable_cards(**_kwargs: Any) -> Any:
        return _cards_json_completion(
            {"outcome": "unrecoverable", "reason": "A saída não contém definições explícitas de cards."}
        )

    monkeypatch.setattr(structured_output, "acompletion", unrecoverable_cards)

    project = make_project(client)
    with runner_online(client, project) as runner:
        epic, _, prepare = refine_and_approve(client, project, runner)
        [generate] = finish(runner, prepare, pr_url="https://github.com/acme/demo/pull/7", pr_state="open")
        runner.send_json({"type": "AGENT_RUN_STARTED", "job_id": generate["job_id"], "step_index": 0})
        runner.send_json(
            {
                "type": "AGENT_RUN_FINISHED",
                "job_id": generate["job_id"],
                "step_index": 0,
                "status": "success",
                "output": "Desculpe, ocorreu um erro e não consegui listar os cards.",
                "warnings": [],
            }
        )
        assert finish(runner, generate, output="Desculpe, ocorreu um erro e não consegui listar os cards.") == []

    failed = client.get(epic_url(epic)).json()
    assert failed["status"] == "prepare_failed"
    assert failed["prepare_error"] == "Resposta do gerador de cards inválida"
    assert [c for c in failed["cards"] if c["type"] != "epic"] == []

    async def inspect_db(session: AsyncSession) -> tuple[AgentRun, list[UsageRecord]]:
        last_run = await session.scalar(
            select(AgentRun)
            .where(AgentRun.job_id == uuid.UUID(generate["job_id"]))
            .order_by(AgentRun.step_index.desc())
            .limit(1)
        )
        assert last_run is not None
        usages = (
            await session.scalars(
                select(UsageRecord).where(
                    UsageRecord.project_id == uuid.UUID(project["id"]),
                    UsageRecord.source == UsageSource.BACKEND,
                )
            )
        ).all()
        return last_run, list(usages)

    last_run, usages = run_db(inspect_db)
    assert all(w.get("code") != "envelope_normalized" for w in last_run.warnings)
    assert len(usages) == 1
    assert usages[0].epic_id == uuid.UUID(epic["id"])


# ---------- epic controller card completion (card 2971a8da, D5/D9-D14) ----------


def test_moving_controller_card_to_production_is_blocked_while_epic_not_executing(client: TestClient) -> None:
    project = make_project(client)
    # 1) planning
    created = client.post(
        f"/api/v1/projects/{project['id']}/epics", json={"title": "Auth", "prd": "PRD"}
    ).json()
    controller = next(c for c in created["cards"] if c["type"] == "epic")
    res_planning = client.post(f"/api/v1/cards/{controller['id']}/move", json={"column": "production"})
    assert res_planning.status_code == 409
    assert res_planning.json()["code"] == "epic_completion_blocked"
    assert client.get(f"/api/v1/cards/{controller['id']}").json()["column"] == "backlog"

    # 2) preparing and 3) prepare_failed
    with runner_online(client, project) as runner:
        epic, _, prepare = refine_and_approve(client, project, runner)
        ctrl = next(c for c in epic["cards"] if c["type"] == "epic")
        res_preparing = client.post(f"/api/v1/cards/{ctrl['id']}/move", json={"column": "production"})
        assert res_preparing.status_code == 409
        assert res_preparing.json()["code"] == "epic_completion_blocked"

        assert finish(runner, prepare, status="failed", error="git failed") == []
        assert client.get(epic_url(epic)).json()["status"] == "prepare_failed"
        res_failed = client.post(f"/api/v1/cards/{ctrl['id']}/move", json={"column": "production"})
        assert res_failed.status_code == 409
        assert res_failed.json()["code"] == "epic_completion_blocked"
        still = client.get(f"/api/v1/cards/{ctrl['id']}").json()
        assert still["column"] == "backlog" and not still["is_archived"]


def test_moving_controller_card_to_production_is_blocked_with_active_children(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        epic, _ = executing_epic(client, project, runner)
        controller = next(c for c in epic["cards"] if c["type"] == "epic")
        res = client.post(f"/api/v1/cards/{controller['id']}/move", json={"column": "production"})
        assert res.status_code == 409
        body = res.json()
        assert body["code"] == "epic_completion_blocked"
        assert "ativo" in body["detail"]
        still = client.get(f"/api/v1/cards/{controller['id']}").json()
        assert still["column"] == "backlog" and not still["is_archived"]
        assert client.get(epic_url(epic)).json()["status"] == "executing"


def test_moving_controller_card_to_production_completes_executing_epic_and_releases_worktree(
    client: TestClient,
) -> None:
    project = make_project(client)
    with (
        client.websocket_connect(f"/ws/clients?project_id={project['id']}") as browser,
        runner_online(client, project) as runner,
    ):
        epic, _ = executing_epic(client, project, runner)
        controller = next(c for c in epic["cards"] if c["type"] == "epic")
        for child in (c for c in epic["cards"] if c["type"] != "epic"):
            move(client, child, "production")
            [merge] = job_dispatches(runner)
            card_finished(runner, merge, pr_merged=True)
        assert client.get(epic_url(epic)).json()["status"] == "executing"

        # Drain prior browser events before moving controller card to production.
        # Move controller card: must NOT dispatch merge_pull_request (D9), must archive & complete epic.
        res = client.post(f"/api/v1/cards/{controller['id']}/move", json={"column": "production"})
        assert res.status_code == 200, res.text
        archived_ctrl = res.json()
        assert archived_ctrl["is_archived"] is True
        assert archived_ctrl["status"] == "success"
        assert archived_ctrl["column"] == "production"

        released = [m for m in sync_runner(runner) if m["type"] == "WORKTREE_RELEASE"]
        assert {
            "type": "WORKTREE_RELEASE",
            "project_id": project["id"],
            "repository_id": project["repositories"][0]["id"],
            "kind": "epic",
            "id": epic["id"],
        } in released
        assert not any(m["type"] == "JOB_DISPATCH" for m in sync_runner(runner))

        events: list[dict[str, Any]] = []
        for _ in range(50):
            msg = browser.receive_json()
            events.append(msg)
            if any(
                e["type"] == "EPIC_UPDATED" and e["epic_id"] == epic["id"] and e["status"] == "completed"
                for e in events
            ) and any(
                e["type"] == "CARD_UPDATED" and e["card"]["id"] == controller["id"] and e["card"]["is_archived"]
                for e in events
            ):
                break
        assert any(
            e["type"] == "CARD_UPDATED" and e["card"]["id"] == controller["id"] and e["card"]["is_archived"]
            for e in events
        )
        assert any(
            e["type"] == "EPIC_UPDATED" and e["epic_id"] == epic["id"] and e["status"] == "completed"
            for e in events
        )

    completed = client.get(epic_url(epic)).json()
    assert completed["status"] == "completed"
    assert completed["completed_at"] is not None


def test_standalone_epic_card_archives_in_production_without_completing_epic(client: TestClient) -> None:
    project = make_project(client)
    created = client.post(
        f"/api/v1/projects/{project['id']}/cards",
        json={"title": "Épico avulso", "type": "task"},
    )
    assert created.status_code == 201, created.text
    card = created.json()
    # Legacy epic card without epic_id (D8): cannot be created via API anymore, simulated directly in DB.
    set_card(card["id"], type=CardType.EPIC)
    card = client.get(f"/api/v1/cards/{card['id']}").json()
    assert card["type"] == "epic" and card["epic_id"] is None

    res = client.post(f"/api/v1/cards/{card['id']}/move", json={"column": "production"})
    assert res.status_code == 200, res.text
    done = res.json()
    assert done["is_archived"] is True
    assert done["status"] == "success"
    assert done["column"] == "production"


def test_production_pipeline_does_not_run_on_controller_card_and_completes_epic(client: TestClient) -> None:
    project = make_project(client)
    deploy_agent = make_agent(client, project["id"], name="Deployer")
    with runner_online(client, project) as runner:
        epic, _ = executing_epic(client, project, runner)
        controller = next(c for c in epic["cards"] if c["type"] == "epic")
        for child in (c for c in epic["cards"] if c["type"] != "epic"):
            assert client.request("DELETE", f"/api/v1/cards/{child['id']}").status_code == 204

        set_column_pipelines(client, project["id"], {"production": ([{"agent_id": deploy_agent["id"]}], False)})
        assert (
            client.patch(
                f"/api/v1/cards/{controller['id']}/agentic-execution",
                json={"agentic_execution": True},
            ).status_code
            == 409
        )
        move(client, controller, "production")
        assert job_dispatches(runner) == []

    archived_ctrl = client.get(f"/api/v1/cards/{controller['id']}").json()
    assert archived_ctrl["status"] == "success"
    assert archived_ctrl["is_archived"] is True
    assert client.get(epic_url(epic)).json()["status"] == "completed"


def test_feature_pr_body_aggregates_deduplicates_and_sorts_card_issues(client: TestClient) -> None:
    project = make_project(client)
    dev = make_agent(client, project["id"], name="Dev")
    set_column_pipelines(client, project["id"], {"doing": ([{"agent_id": dev["id"]}], False)})
    with runner_online(client, project) as runner:
        epic, idea, prepare = refine_and_approve(client, project, runner)
        assert "Closes #" not in prepare["pr"]["body"]
        [generate] = finish(runner, prepare, pr_url="https://github.com/acme/demo/pull/7", pr_state="open")
        finish(runner, generate, output=json.dumps(CARDS))

        cards = [c for c in client.get(epic_url(epic)).json()["cards"] if c["type"] != "epic"]
        assert client.patch(f"/api/v1/cards/{cards[0]['id']}", json={"github_issue_number": 12}).status_code == 200
        assert client.patch(f"/api/v1/cards/{cards[1]['id']}", json={"github_issue_number": 5}).status_code == 200
        # Duplicate issue number on another card + archived card with a smaller issue number (D10).
        dup = client.post(
            f"/api/v1/projects/{project['id']}/cards",
            json={"title": "Dup", "epic_id": epic["id"], "github_issue_number": 12},
        ).json()
        archived = client.post(
            f"/api/v1/projects/{project['id']}/cards",
            json={"title": "Archived", "epic_id": epic["id"], "github_issue_number": 3},
        ).json()
        set_card(archived["id"], is_archived=True)
        assert dup["github_issue_number"] == 12

        move(client, cards[0], "doing")
        [card_job] = job_dispatches(runner)
        body = card_job["epic"]["feature_pr_body"]
        assert body is not None
        assert body.endswith("\n\nCloses #3\nCloses #5\nCloses #12")
        assert body.count("Closes #12") == 1

        # Re-approval update_adrs dispatch carries the same aggregated PR body.
        assert review(client, epic, [{"key": "D3", "comment": "Rever"}], revision=2).status_code == 202
        sync_runner(runner)
        close_with(
            client,
            epic,
            idea,
            runner,
            {"type": "decisions", "decisions": [{**THREE["decisions"][2], "key": "D3", "title": "D3 revisada"}]},
        )
        assert approve(client, epic, revision=3).status_code == 200
        [update] = dispatches(runner)
        assert update["action"] == "update_adrs"
        assert update["pr"]["body"].endswith("\n\nCloses #3\nCloses #5\nCloses #12")
        assert update["pr"]["body"].count("Closes #12") == 1


def test_feature_pr_body_without_card_issues_has_no_closes_lines(client: TestClient) -> None:
    project = make_project(client)
    dev = make_agent(client, project["id"], name="Dev")
    set_column_pipelines(client, project["id"], {"doing": ([{"agent_id": dev["id"]}], False)})
    with runner_online(client, project) as runner:
        epic, _ = executing_epic(client, project, runner)
        card = next(c for c in epic["cards"] if c["type"] != "epic")
        move(client, card, "doing")
        [card_job] = job_dispatches(runner)

    body = card_job["epic"]["feature_pr_body"]
    assert body is not None
    assert "Closes #" not in body
    assert "PR de feature do épico" in body




def test_play_in_an_epic_final_column_never_dispatches_merge_pull_request(client: TestClient) -> None:
    project = make_project(client)
    deployer = make_agent(client, project["id"], name="Deployer")
    set_column_pipelines(client, project["id"], {"production": ([{"agent_id": deployer["id"]}], False)})
    with runner_online(client, project) as runner:
        epic, branch = executing_epic(client, project, runner)
        controller = next(c for c in epic["cards"] if c["type"] == "epic")
        assert client.request("DELETE", f"/api/v1/cards/{controller['id']}").status_code == 204
        card = next(c for c in epic["cards"] if c["type"] != "epic")
        set_card(card["id"], column="production", status="failed")
        played = client.post(
            f"/api/v1/cards/{card['id']}/steps/0/run", json={"agent_id": deployer["id"]}
        )
        assert played.status_code == 200, played.text
        [dispatch] = job_dispatches(runner)
    assert dispatch["task_id"] == card["id"]
    assert (dispatch["base_branch"], dispatch["actions"]) == (branch, [])
    assert [s["step_index"] for s in dispatch["steps"]] == [0]


# ---------- fallback na geração de cards (epic 3d2a411e, D4) ----------


def _generator_with_fallback(client: TestClient, project: dict[str, Any]) -> dict[str, Any]:
    primary = make_model(client, "Principal", "primary-model")
    backup = make_model(client, "Reserva", "backup-model")
    generator = next(
        a for a in client.get(f"/api/v1/projects/{project['id']}/agents").json() if a["name"] == "Gerador de cards"
    )
    patched = client.patch(
        f"/api/v1/projects/{project['id']}/agents/{generator['id']}",
        json={"model_id": primary["id"], "fallback_model_id": backup["id"]},
    )
    assert patched.status_code == 200, patched.text
    return backup


def _finish_generation_via_fallback(runner: Any, generate: dict[str, Any], output: str) -> None:
    """The step's primary failed (rate limit) and its fallback answered `output`."""
    runner.send_json({"type": "AGENT_RUN_STARTED", "job_id": generate["job_id"], "step_index": 0})
    usage = {
        "state": "complete",
        "input_tokens": 10,
        "output_tokens": 5,
        "cache_read_tokens": 0,
        "cache_write_tokens": 0,
        "models": [],
    }
    runner.send_json(
        {
            "type": "AGENT_RUN_FINISHED",
            "job_id": generate["job_id"],
            "step_index": 0,
            "status": "success",
            "output": output,
            "warnings": [],
            "usage": usage,
            "fallback": {"status": "success", "model": "backup-model", "title": "Reserva", "harness": "claude"},
            "primary_attempt": {
                "model": "primary-model",
                "harness": "claude",
                "error": "rate limit exceeded",
                "reason_code": "quota_or_rate_limit",
                "reason_summary": "Cota ou limite de taxa",
                "usage": usage,
                "logs": "primary log\n",
                "logs_truncated": False,
            },
        }
    )


def test_only_generate_cards_carries_the_fallback_and_prepare_stays_without_it(client: TestClient) -> None:
    project = make_project(client)
    _generator_with_fallback(client, project)
    with runner_online(client, project) as runner:
        _, _, prepare = refine_and_approve(client, project, runner)
        assert not prepare.get("steps")
        [generate] = finish(runner, prepare, pr_url="https://github.com/acme/demo/pull/7", pr_state="open")
    [step] = generate["steps"]
    assert step["model"] == "primary-model"
    assert step["fallback"]["model"] == "backup-model"


def test_invalid_envelope_from_the_fallback_fails_both_attempts_and_keeps_prepared_repositories(
    client: TestClient,
) -> None:
    import uuid

    from sqlalchemy import select
    from sqlalchemy.ext.asyncio import AsyncSession

    from app.models import AgentRun, EpicRepository, PrepareStatus, UsageRecord
    from tests.conftest import run_db

    project = make_project(client)
    _generator_with_fallback(client, project)
    with runner_online(client, project) as runner:
        epic, _, prepare = refine_and_approve(client, project, runner)
        [generate] = finish(runner, prepare, pr_url="https://github.com/acme/demo/pull/7", pr_state="open")
        _finish_generation_via_fallback(runner, generate, "Não consegui.")
        # No third attempt: the job ends and nothing else is dispatched.
        assert finish(runner, generate, output="Não consegui.") == []

        failed = client.get(epic_url(epic)).json()
        assert failed["status"] == "prepare_failed"
        error = failed["prepare_error"]
        assert "rate limit exceeded" in error and "Resposta do gerador de cards inválida" in error
        assert error.index("rate limit exceeded") < error.index("Resposta do gerador de cards inválida")

        async def inspect_db(session: AsyncSession) -> tuple[AgentRun, list[UsageRecord], list[EpicRepository]]:
            run = await session.scalar(select(AgentRun).where(AgentRun.job_id == uuid.UUID(generate["job_id"])))
            assert run is not None
            await session.refresh(run, ["usages"])
            rows = (await session.scalars(select(EpicRepository).where(EpicRepository.epic_id == uuid.UUID(epic["id"])))).all()
            return run, list(run.usages), list(rows)

        run, usages, rows = run_db(inspect_db)
        assert run.status.value == "failed" and run.outcome is not None and run.outcome.value == "error"
        assert run.fallback_info["status"] == "failed" and run.fallback_info["error"] == "Resposta do gerador de cards inválida"
        assert run.error == error
        assert {u.attempt_index: u.run_status for u in usages} == {1: "failed", 2: "failed"}
        assert rows and all(r.prepare_status == PrepareStatus.DONE for r in rows)

        # "Tentar de novo" repeats only the card generation, with the fallback again.
        assert client.post(epic_url(epic, "/prepare/retry")).status_code == 200
        [again] = dispatches(runner)
        assert again["action"] == "generate_cards" and again["steps"][0]["fallback"]["model"] == "backup-model"


def test_invalid_repository_from_the_fallback_fails_the_run_with_both_reasons(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.services import epic_execution

    monkeypatch.setattr(
        epic_execution, "resolve_card_repositories", lambda cards, links, folders: ([], "Repositório inválido: x")
    )
    project = make_project(client)
    _generator_with_fallback(client, project)
    with runner_online(client, project) as runner:
        epic, _, prepare = refine_and_approve(client, project, runner)
        [generate] = finish(runner, prepare, pr_url="https://github.com/acme/demo/pull/7", pr_state="open")
        _finish_generation_via_fallback(runner, generate, "```json\n" + json.dumps(CARDS) + "\n```")
        assert finish(runner, generate, output="```json\n" + json.dumps(CARDS) + "\n```") == []
    failed = client.get(epic_url(epic)).json()
    assert failed["status"] == "prepare_failed"
    assert failed["prepare_error"].index("rate limit exceeded") < failed["prepare_error"].index("Repositório inválido: x")
    assert [c for c in failed["cards"] if c["type"] != "epic"] == []


def test_a_primary_only_failure_keeps_the_plain_invalid_cards_error(client: TestClient) -> None:
    """Without a fallback in play, the epic error stays the plain one (RF-10 negative control)."""
    project = make_project(client)
    with runner_online(client, project) as runner:
        epic, _, prepare = refine_and_approve(client, project, runner)
        [generate] = finish(runner, prepare, pr_url="https://github.com/acme/demo/pull/7", pr_state="open")
        assert [s.get("fallback") for s in generate["steps"]] == [None]
        finish(runner, generate, output="Não consegui.")
    assert client.get(epic_url(epic)).json()["prepare_error"] == "Resposta do gerador de cards inválida"


# ---------- endpoints do fallback da geração de cards (epic 3d2a411e, D6) ----------


def _card_generation_run_url(epic: dict[str, Any], project: dict[str, Any]) -> str:
    return f"/api/v1/projects/{project['id']}/epics/{epic['id']}/card-generation-run"


def test_card_generation_run_is_null_before_any_generation(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        epic, _, _ = refine_and_approve(client, project, runner)
    response = client.get(_card_generation_run_url(epic, project))
    assert response.status_code == 200 and response.json() is None


def test_card_generation_run_returns_only_the_latest_run_without_the_primary_logs(client: TestClient) -> None:
    project = make_project(client)
    _generator_with_fallback(client, project)
    with runner_online(client, project) as runner:
        epic, _, prepare = refine_and_approve(client, project, runner)
        [first] = finish(runner, prepare, pr_url="https://github.com/acme/demo/pull/7", pr_state="open")
        _finish_generation_via_fallback(runner, first, "Não consegui.")
        finish(runner, first, output="Não consegui.")
        assert client.post(epic_url(epic, "/prepare/retry")).status_code == 200
        [second] = dispatches(runner)
        runner.send_json({"type": "AGENT_RUN_STARTED", "job_id": second["job_id"], "step_index": 0})
        sync_runner(runner)

        latest = client.get(_card_generation_run_url(epic, project)).json()
        assert latest["job_id"] == second["job_id"] and latest["scope"] == "card_generation"
        assert latest.get("fallback") is None  # the newest generation has no fallback yet: the old one is not shown
        assert "primary log" not in str(latest)


def test_fallback_logs_are_served_on_demand_and_scoped_to_the_epic_generation(client: TestClient) -> None:
    project = make_project(client)
    other = make_project(client, name="Outro projeto")
    _generator_with_fallback(client, project)
    with runner_online(client, project) as runner:
        epic, _, prepare = refine_and_approve(client, project, runner)
        [generate] = finish(runner, prepare, pr_url="https://github.com/acme/demo/pull/7", pr_state="open")
        _finish_generation_via_fallback(runner, generate, "Não consegui.")
        finish(runner, generate, output="Não consegui.")

    run = client.get(_card_generation_run_url(epic, project)).json()
    assert run["fallback"]["status"] == "failed" and run["fallback"]["primary_logs_available"] is True
    assert "primary log" not in str(run)
    base = f"/api/v1/projects/{project['id']}/epics/{epic['id']}/runs"
    ok = client.get(f"{base}/{run['id']}/fallback-logs")
    assert ok.status_code == 200 and ok.json() == {"logs": "primary log\n", "truncated": False}
    # Another project, an unknown run, and a run of another scope never answer.
    assert client.get(f"/api/v1/projects/{other['id']}/epics/{epic['id']}/runs/{run['id']}/fallback-logs").status_code == 404
    assert client.get(f"{base}/{'0' * 8}-0000-0000-0000-{'0' * 12}/fallback-logs").status_code == 404
    assert client.get(f"/api/v1/projects/{other['id']}/epics/{epic['id']}/card-generation-run").status_code == 404


def test_epic_read_keeps_its_contract_without_fallback_fields(client: TestClient) -> None:
    project = make_project(client)
    _generator_with_fallback(client, project)
    with runner_online(client, project) as runner:
        epic, _, prepare = refine_and_approve(client, project, runner)
        [generate] = finish(runner, prepare, pr_url="https://github.com/acme/demo/pull/7", pr_state="open")
        _finish_generation_via_fallback(runner, generate, "Não consegui.")
        finish(runner, generate, output="Não consegui.")
    body = client.get(epic_url(epic)).json()
    assert not [k for k in body if "fallback" in k]


# ---------- ADR writing off: the single ADR comment on the feature PR (epic 3d2480e6, D3, D4) ----------


def adrs_off_project(client: TestClient) -> dict[str, Any]:
    project = make_project(client)
    assert client.patch(f"/api/v1/projects/{project['id']}", json={"write_adrs": False}).status_code == 200
    return project


def repository_state(client: TestClient, epic: dict[str, Any]) -> dict[str, Any]:
    state: dict[str, Any] = client.get(epic_url(epic)).json()["repositories"][0]
    return state


def test_protocol_21_is_additive() -> None:
    assert ADR_COMMENT_PROTOCOL_VERSION == 21
    assert RUNNER_PROTOCOL_VERSION == 26


def test_dispatch_with_adrs_on_is_the_same_as_before_and_carries_no_comment(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        epic, _, prepare = refine_and_approve(client, project, runner)

    assert prepare["write_adrs"] is True
    assert prepare["adr_dir"] == "docs/adr" and len(prepare["adrs"]) == 1
    assert prepare["commit_message"] == f"docs(adr): decisões técnicas de {epic['title']}"
    assert prepare["adr_comment"] is None and prepare["adr_comment_id"] is None
    assert repository_state(client, epic)["adr_comment_status"] is None


def test_dispatch_with_adrs_off_sends_the_comment_and_no_files(client: TestClient) -> None:
    project = adrs_off_project(client)
    with runner_online(client, project) as runner:
        epic, _, prepare = refine_and_approve(client, project, runner)

        assert prepare["write_adrs"] is False
        assert prepare["adrs"] == [] and prepare["adr_dir"] is None
        assert prepare["commit_message"] == f"chore(epic): inicia branch de {epic['title']}"
        comment = prepare["adr_comment"]
        assert comment.startswith(f"<!-- agentic-dev:epic-adrs epic_id={epic['id']} -->\n")
        assert "sobrescritas" in comment
        assert "## D1 — Sessões no Redis\n\n# ADR: sessões\n\nRedis." in comment
        # Only decisions with an ADR enter the comment.
        assert "## D2" not in comment and "---" not in comment
        assert prepare["adr_comment_id"] is None
        assert repository_state(client, epic)["adr_comment_status"] == "running"


def test_comment_result_is_recorded_and_the_next_approval_updates_it_in_place(client: TestClient) -> None:
    project = adrs_off_project(client)
    url = "https://github.com/acme/demo/pull/7#issuecomment-555"
    with runner_online(client, project) as runner:
        epic, idea, prepare = refine_and_approve(client, project, runner)
        [generate] = finish(
            runner,
            prepare,
            pr_url="https://github.com/acme/demo/pull/7",
            pr_state="open",
            adr_comment_status="published",
            adr_comment_id=555,
            adr_comment_url=url,
        )
        finish(runner, generate, output=json.dumps(CARDS))
        state = repository_state(client, epic)
        assert (state["adr_comment_status"], state["adr_comment_url"], state["adr_comment_error"]) == ("published", url, None)

        assert review(client, epic, [{"key": "D3", "comment": "Rever"}], revision=2).status_code == 202
        sync_runner(runner)
        close_with(client, epic, idea, runner, {"type": "decisions", "decisions": [{**THREE["decisions"][2], "key": "D3", "title": "D3 revisada"}]})
        assert approve(client, epic, revision=3).status_code == 200
        [update] = dispatches(runner)

    assert update["action"] == "update_adrs" and update["adr_comment_id"] == 555
    assert update["adrs"] == [] and update["adr_dir"] is None


def test_dispatch_deletes_the_comment_when_no_adr_applies_anymore(client: TestClient) -> None:
    project = adrs_off_project(client)
    with runner_online(client, project) as runner:
        epic, idea, prepare = refine_and_approve(client, project, runner)
        [generate] = finish(
            runner, prepare, pr_url="https://github.com/acme/demo/pull/7", adr_comment_status="published", adr_comment_id=555
        )
        finish(runner, generate, output=json.dumps(CARDS))
        assert review(client, epic, [{"key": "D1"}], revision=2).status_code == 202
        sync_runner(runner)
        close_with(client, epic, idea, runner, {"type": "decisions", "decisions": [{**THREE["decisions"][0], "key": "D1", "adr": ""}]})
        assert approve(client, epic, revision=3).status_code == 200
        [update] = dispatches(runner)
        assert update["adr_comment"] is None and update["adr_comment_id"] == 555
        finish(runner, update, adr_comment_status="deleted")

    state = repository_state(client, epic)
    assert (state["adr_comment_status"], state["adr_comment_url"]) == (None, None)


def test_without_applicable_adrs_no_comment_and_no_notice(client: TestClient) -> None:
    project = adrs_off_project(client)
    with runner_online(client, project) as runner:
        epic, _ = refined_epic(client, project, runner)
        assert approve(client, epic, revision=1).status_code == 200
        [prepare] = dispatches(runner)
        assert prepare["write_adrs"] is False and prepare["adr_comment"] is None
        finish(runner, prepare, pr_url="https://github.com/acme/demo/pull/7", adr_comment_status="skipped")

    state = repository_state(client, epic)
    assert (state["adr_comment_status"], state["adr_comment_error"]) == (None, None)


def test_runner_older_than_21_does_not_block_and_the_repository_records_the_update_hint(
    client: TestClient, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("app.api.websocket.MIN_RUNNER_PROTOCOL_VERSION", 19)
    project = adrs_off_project(client)
    with client.websocket_connect("/ws/runners") as runner:
        runner.send_json(
            {
                "type": "RUNNER_REGISTER",
                "token": project["runner_token"],
                "runner_name": "old",
                "system_info": {"os": "darwin", "root_dir": "/home/dev/code"},
                "repos": RUNNER_REPOS.get(project["runner_token"], []),
                "protocol_version": 20,
            }
        )
        assert runner.receive_json()["type"] == "RUNNER_REGISTERED"
        assert runner.receive_json()["type"] == "WORKTREE_SYNC"
        with caplog.at_level(logging.WARNING, logger="app.services.epic_execution"):
            epic, _, prepare = refine_and_approve(client, project, runner)
            [generate] = finish(runner, prepare, pr_url="https://github.com/acme/demo/pull/7", pr_state="open")

    # The epic goes on to the cards; the comment is reported as failed with a way out.
    assert generate["action"] == "generate_cards"
    state = repository_state(client, epic)
    assert state["adr_comment_status"] == "failed"
    assert "agentic-runner" in state["adr_comment_error"] and "protocolo 21" in state["adr_comment_error"]
    [record] = [r for r in caplog.records if getattr(r, "event", None) == "epic_adr_comment_failed"]
    assert record.reason == "runner_outdated"  # type: ignore[attr-defined]


@pytest.mark.parametrize("reason, error", [("github_error", "HTTP 500"), ("comment_too_large", "limite")])
def test_failed_comment_never_fails_the_preparation_and_logs_its_reason(
    client: TestClient, caplog: pytest.LogCaptureFixture, reason: str, error: str
) -> None:
    project = adrs_off_project(client)
    huge = {**WITH_ADR["decisions"][0], "key": "D1", "adr": "x" * 70_000}
    with runner_online(client, project) as runner:
        epic, idea = refined_epic(client, project, runner)
        if reason == "comment_too_large":
            assert review(client, epic, [{"key": "D1"}]).status_code == 202
            sync_runner(runner)
            close_with(client, epic, idea, runner, {"type": "decisions", "decisions": [huge]})
            assert approve(client, epic, revision=2).status_code == 200
        else:
            assert approve(client, epic, revision=1).status_code == 200
        [prepare] = dispatches(runner)
        with caplog.at_level(logging.WARNING, logger="app.services.epic_execution"):
            finish(
                runner,
                prepare,
                pr_url="https://github.com/acme/demo/pull/7",
                adr_comment_status="failed",
                adr_comment_error=f"Não foi possível publicar o comentário de ADRs no PR: {error}",
            )
        # Read while the runner is online: exiting `runner_online` disconnects it and fails `generate_cards`.
        body = client.get(epic_url(epic)).json()

    assert body["status"] == "preparing" and body["job_action"] == "generate_cards"
    state = body["repositories"][0]
    assert state["status"] == "done" and state["adr_comment_status"] == "failed"
    assert error in state["adr_comment_error"]
    [record] = [r for r in caplog.records if getattr(r, "event", None) == "epic_adr_comment_failed"]
    assert record.reason == reason  # type: ignore[attr-defined]


def test_published_comment_emits_its_structured_event(client: TestClient, caplog: pytest.LogCaptureFixture) -> None:
    project = adrs_off_project(client)
    with runner_online(client, project) as runner:
        epic, _, prepare = refine_and_approve(client, project, runner)
        with caplog.at_level(logging.INFO, logger="app.services.epic_execution"):
            finish(runner, prepare, pr_url="https://github.com/acme/demo/pull/7", adr_comment_status="published", adr_comment_id=9)

    [record] = [r for r in caplog.records if getattr(r, "event", None) == "epic_adr_comment_published"]
    assert record.epic_id == epic["id"]  # type: ignore[attr-defined]


# ---------- "Publicar de novo": the comment_adrs job (epic 3d2480e6, D5) ----------

PR_URL = "https://github.com/acme/demo/pull/7"


def publish_url(epic: dict[str, Any], repository_id: str | None = None) -> str:
    rid = repository_id or epic["repositories"][0]["repository_id"]
    return epic_url(epic, f"/repositories/{rid}/adr-comment/publish")


def executing_with_failed_comment(client: TestClient, runner: Any) -> dict[str, Any]:
    """An ADR-off epic that reached `executing` with its comment failed."""
    epic, _, prepare = refine_and_approve(client, project=runner.project, runner=runner)
    [generate] = finish(
        runner,
        prepare,
        pr_url=PR_URL,
        pr_state="open",
        adr_comment_status="failed",
        adr_comment_error="Não foi possível publicar o comentário de ADRs no PR: HTTP 500",
    )
    finish(runner, generate, output=json.dumps(CARDS))
    body = client.get(epic_url(epic)).json()
    assert body["status"] == "executing" and body["repositories"][0]["adr_comment_status"] == "failed"
    return epic


def test_publish_again_republishes_the_comment_without_leaving_executing(
    client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    project = adrs_off_project(client)
    with runner_online(client, project) as runner:
        runner.project = project
        epic = executing_with_failed_comment(client, runner)

        response = client.post(publish_url(epic))
        assert response.status_code == 202, response.text
        assert response.json()["status"] == "executing" and response.json()["job_action"] == "comment_adrs"
        [job] = dispatches(runner)
        assert job["action"] == "comment_adrs" and job["write_adrs"] is False
        assert job["pr_url"] == PR_URL and job["adr_comment"].startswith("<!-- agentic-dev:epic-adrs")
        running = client.get(epic_url(epic)).json()
        assert running["status"] == "executing" and running["job_state"] == "running"
        assert running["repositories"][0]["adr_comment_status"] == "running"
        assert running["repositories"][0]["adr_comment_error"] is None
        # Another job of the epic is refused while this one is in flight.
        assert client.post(publish_url(epic)).json()["code"] == "epic_state"

        with caplog.at_level(logging.INFO, logger="app.services.epic_execution"):
            finish(runner, job, adr_comment_status="published", adr_comment_id=9, adr_comment_url=PR_URL + "#c9")

    done = client.get(epic_url(epic)).json()
    assert (done["status"], done["job_action"], done["job_state"]) == ("executing", None, None)
    state = done["repositories"][0]
    assert (state["status"], state["adr_comment_status"], state["adr_comment_error"]) == ("done", "published", None)
    assert [r for r in caplog.records if getattr(r, "event", None) == "epic_adr_comment_recovered"]


def test_a_failed_publish_again_only_marks_the_comment_as_failed(client: TestClient) -> None:
    project = adrs_off_project(client)
    with runner_online(client, project) as runner:
        runner.project = project
        epic = executing_with_failed_comment(client, runner)
        for status, extra in (
            ("success", {"adr_comment_status": "failed", "adr_comment_error": "HTTP 502"}),
            ("failed", {"error": "git quebrou"}),
        ):
            assert client.post(publish_url(epic)).status_code == 202
            [job] = dispatches(runner)
            finish(runner, job, status, **extra)
            body = client.get(epic_url(epic)).json()
            assert (body["status"], body["job_action"], body["prepare_error"]) == ("executing", None, None)
            state = body["repositories"][0]
            assert (state["status"], state["adr_comment_status"]) == ("done", "failed")
            assert extra.get("adr_comment_error", extra.get("error")) in state["adr_comment_error"]


def test_publish_again_with_only_outdated_runners_fails_at_once_and_keeps_the_queue_free(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("app.api.websocket.MIN_RUNNER_PROTOCOL_VERSION", 19)
    project = adrs_off_project(client)
    with runner_online(client, project) as runner:
        runner.project = project
        epic = executing_with_failed_comment(client, runner)
    with client.websocket_connect("/ws/runners") as old:
        old.send_json(
            {
                "type": "RUNNER_REGISTER",
                "token": project["runner_token"],
                "runner_name": "old",
                "system_info": {"os": "darwin", "root_dir": "/home/dev/code"},
                "repos": RUNNER_REPOS.get(project["runner_token"], []),
                "protocol_version": 20,
            }
        )
        assert old.receive_json()["type"] == "RUNNER_REGISTERED"
        assert old.receive_json()["type"] == "WORKTREE_SYNC"
        assert client.post(publish_url(epic)).status_code == 202
        body = client.get(epic_url(epic)).json()
        assert (body["status"], body["job_action"], body["job_state"]) == ("executing", None, None)
        state = body["repositories"][0]
        assert state["adr_comment_status"] == "failed" and "protocolo 21" in state["adr_comment_error"]
        assert state["status"] == "done"
        assert dispatches(old) == []


def test_publish_again_without_a_runner_waits_in_the_queue(client: TestClient) -> None:
    project = adrs_off_project(client)
    with runner_online(client, project) as runner:
        runner.project = project
        epic = executing_with_failed_comment(client, runner)
    assert client.post(publish_url(epic)).status_code == 202
    body = client.get(epic_url(epic)).json()
    assert (body["status"], body["job_action"], body["job_state"]) == ("executing", "comment_adrs", "queued")
    with runner_online(client, project) as runner:
        [job] = dispatches(runner)
        assert job["action"] == "comment_adrs"


def test_publish_again_refuses_what_has_no_comment_to_publish(client: TestClient) -> None:
    # ADRs written as files: there is no comment.
    on_project = make_project(client)
    with runner_online(client, on_project) as runner:
        epic, _, prepare = refine_and_approve(client, on_project, runner)
        finish(runner, prepare, pr_url=PR_URL)
        assert client.post(publish_url(epic)).json()["code"] == "epic_state"

    off = adrs_off_project(client)
    with runner_online(client, off) as runner:
        runner.project = off
        epic, _, prepare = refine_and_approve(client, off, runner)
        # Still preparing: the branch and its PR do not exist yet.
        assert client.post(publish_url(epic)).json()["code"] == "epic_state"

    with runner_online(client, off) as runner:
        runner.project = off
        executing = executing_with_failed_comment(client, runner)
        assert client.post(publish_url(executing, str(uuid.uuid4()))).status_code == 404


def test_comment_adrs_in_flight_blocks_the_other_epic_actions() -> None:
    import asyncio

    from app.models import Epic, EpicStatus
    from app.services import epic_execution, epic_technical
    from app.services.errors import EpicStateError

    def in_flight(status: EpicStatus) -> Epic:
        return Epic(status=status, job_action="comment_adrs", cards_generated_revision=1, approved_revision=2)

    async def refused(call: Any) -> None:
        with pytest.raises(EpicStateError):
            await call

    asyncio.run(refused(epic_execution.generate_for_changes(None, in_flight(EpicStatus.EXECUTING))))  # type: ignore[arg-type]
    asyncio.run(refused(epic_execution.retry_preparation(None, in_flight(EpicStatus.PREPARE_FAILED))))  # type: ignore[arg-type]
    asyncio.run(refused(epic_technical.submit_review(None, in_flight(EpicStatus.EXECUTING), 1, [], None)))  # type: ignore[arg-type]


def test_publish_again_requires_dispatch_access(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.services import repo_access

    project = adrs_off_project(client)
    with runner_online(client, project) as runner:
        runner.project = project
        epic = executing_with_failed_comment(client, runner)

        async def denied(session: Any, user: Any, repo_url: str) -> str:
            return "denied"

        monkeypatch.setattr(repo_access, "_dispatch_access", denied)
        response = client.post(publish_url(epic))
        assert response.status_code == 403, response.text
        assert dispatches(runner) == []
    body = client.get(epic_url(epic)).json()
    assert (body["status"], body["job_action"]) == ("executing", None)
    assert body["repositories"][0]["adr_comment_status"] == "failed"


def test_publish_again_whose_clone_vanished_goes_back_to_waiting_for_it(client: TestClient) -> None:
    project = adrs_off_project(client)
    with runner_online(client, project) as runner:
        runner.project = project
        epic = executing_with_failed_comment(client, runner)
        assert client.post(publish_url(epic)).status_code == 202
        [job] = dispatches(runner)
        runner.send_json({"type": "RUNNER_REPOS", "repos": []})
        runner.send_json(
            {
                "type": "EPIC_FINISHED",
                "epic_id": job["epic_id"],
                "job_id": job["job_id"],
                "action": "comment_adrs",
                "status": "failed",
                "error_code": "clone_missing",
            }
        )
        assert dispatches(runner) == []
        body = client.get(epic_url(epic)).json()
        assert (body["status"], body["job_action"], body["job_state"]) == ("executing", "comment_adrs", "waiting_clone")
        assert body["prepare_error"] is None
        state = body["repositories"][0]
        assert state["status"] == "done" and state["adr_comment_status"] == "pending"


def test_a_lost_runner_only_marks_the_running_comment_as_failed(client: TestClient) -> None:
    project = adrs_off_project(client)
    with runner_online(client, project) as runner:
        runner.project = project
        epic = executing_with_failed_comment(client, runner)
        assert client.post(publish_url(epic)).status_code == 202
        [job] = dispatches(runner)
        assert job["action"] == "comment_adrs"
        assert client.get(epic_url(epic)).json()["job_state"] == "running"
    wait_for(lambda: client.get(epic_url(epic)).json()["job_action"] is None)
    body = client.get(epic_url(epic)).json()
    assert (body["status"], body["job_action"], body["job_state"], body["prepare_error"]) == (
        "executing",
        None,
        None,
        None,
    )
    state = body["repositories"][0]
    assert (state["status"], state["adr_comment_status"]) == ("done", "failed")
    assert state["adr_comment_error"]


def test_publish_again_in_prepare_failed_keeps_the_status_and_the_retry(client: TestClient) -> None:
    project = adrs_off_project(client)
    with runner_online(client, project) as runner:
        runner.project = project
        epic, _, prepare = refine_and_approve(client, project, runner)
        [generate] = finish(runner, prepare, pr_url=PR_URL, pr_state="open", adr_comment_status="failed", adr_comment_error="HTTP 500")
        finish(runner, generate, status="failed", error="cards quebrados")
        failed = client.get(epic_url(epic)).json()
        assert failed["status"] == "prepare_failed"

        assert client.post(publish_url(epic)).status_code == 202
        [job] = dispatches(runner)
        assert job["action"] == "comment_adrs"
        finish(runner, job, adr_comment_status="published", adr_comment_id=9)
        body = client.get(epic_url(epic)).json()
        assert (body["status"], body["job_action"]) == ("prepare_failed", None)
        assert body["repositories"][0]["adr_comment_status"] == "published"

        assert client.post(epic_url(epic, "/prepare/retry")).status_code == 200
        [again] = dispatches(runner)
        assert again["action"] == "generate_cards"


def test_epic_finished_ignores_invalid_pr_url(
    client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    """Issue #504: an EPIC_FINISHED with an invalid pr_url logs a warning and does not store it."""
    project = adrs_off_project(client)
    hinted_url = (
        "hint: if you need to wait for this pull request to be reviewed\n"
        f"{PR_URL}"
    )
    with (
        caplog.at_level(logging.WARNING, logger="app.services.epic_execution"),
        runner_online(client, project) as runner,
    ):
        epic, _, prepare = refine_and_approve(client, project, runner)
        finish(runner, prepare, pr_url=hinted_url, pr_state="open")

    state = repository_state(client, epic)
    assert state["feature_pr_url"] is None
    assert any("Ignoring invalid pr_url in EPIC_FINISHED" in r.message for r in caplog.records)


# ---------- confirming additive novelties (AD-509) ----------


def add_pending_decision(client: TestClient, epic: dict[str, Any], idea: dict[str, Any], runner: Any, decision: dict[str, Any]) -> dict[str, Any]:
    """A complement round that adds `decision` (a new key) to the approved epic; returns the epic."""
    from tests.test_epic_technical import complement

    assert complement(client, epic).status_code == 202
    sync_runner(runner)
    return close_with(client, epic, idea, runner, {"type": "decisions", "decisions": [decision]})


def confirm_changes(client: TestClient, epic: dict[str, Any], revision: int) -> Any:
    return client.post(epic_url(epic, "/technical/confirm"), json={"revision": revision})


def test_confirming_novelties_updates_the_adrs_and_leaves_the_cards_on_demand(
    client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        epic, idea, prepare = refine_and_approve(client, project, runner)
        [generate] = finish(runner, prepare, pr_url="https://github.com/acme/demo/pull/7", pr_state="open")
        finish(runner, generate, output=json.dumps(CARDS))
        before = client.get(epic_url(epic)).json()
        assert (before["status"], before["approved_revision"], before["cards_generated_revision"]) == ("executing", 2, 2)
        news = {"title": "Métricas", "description": "n", "requirement_refs": ["RF-01"], "tradeoffs": "t", "impacts": "i", "adr": "# ADR: métricas"}
        pending = add_pending_decision(client, before, idea, runner, news)
        assert pending["technical_revision"] == 3

        with caplog.at_level("INFO"):
            response = confirm_changes(client, epic, 3)
        assert response.status_code == 200, response.text
        # Not a new repository: the ADRs are updated on the existing branch and no card is generated by itself.
        [update] = dispatches(runner)
        assert update["action"] == "update_adrs" and update["feature_branch"] == prepare["feature_branch"]
        assert any(a["path"].endswith("D4-metricas.md") for a in update["adrs"])
        assert finish(runner, update) == []
        body = client.get(epic_url(epic)).json()
        assert (body["status"], body["approved_revision"], body["cards_generated_revision"]) == ("executing", 3, 2)
        assert (body["target_board_id"], body["write_adrs"]) == (before["target_board_id"], before["write_adrs"])
        assert len([c for c in body["cards"] if c["type"] != "epic"]) == 2

        # "Gerar cards para as mudanças" is now available.
        assert client.post(epic_url(epic, "/cards/generate")).status_code == 202
        [changed] = dispatches(runner)

    assert (changed["action"], changed["context"]["scope"]) == ("generate_cards", "changed")
    assert [d["key"] for d in changed["context"]["decisions"]] == ["D4"]
    [event] = [r for r in caplog.records if getattr(r, "event", None) == "epic_changes_confirmed"]
    assert (event.revision, event.new_repository) == (3, False)


def test_confirming_novelties_after_a_failed_preparation_prepares_again_and_generates_the_cards(
    client: TestClient,
) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        epic, idea, prepare = refine_and_approve(client, project, runner)
        assert finish(runner, prepare, status="failed", error="git push recusado") == []
        failed = client.get(epic_url(epic)).json()
        assert failed["status"] == "prepare_failed"
        news = {"title": "Métricas", "description": "n", "requirement_refs": ["RF-01"], "tradeoffs": "t", "impacts": "i"}
        pending = add_pending_decision(client, failed, idea, runner, news)

        assert confirm_changes(client, epic, pending["technical_revision"]).status_code == 200
        [again] = dispatches(runner)
        # No branch yet: the repository is prepared (not only its ADRs) and the cards for everything follow.
        assert again["action"] == "prepare"
        [generate] = finish(runner, again, pr_url="https://github.com/acme/demo/pull/7", pr_state="open")
        assert (generate["action"], generate["context"]["scope"]) == ("generate_cards", "all")
        finish(runner, generate, output=json.dumps(CARDS))

    body = client.get(epic_url(epic)).json()
    assert (body["status"], body["approved_revision"], body["cards_generated_revision"]) == ("executing", 3, 3)
    assert [d["key"] for d in body["decisions"]] == ["D1", "D2", "D3", "D4"]
    assert all(d["review_state"] == "approved" for d in body["decisions"])


def test_confirming_novelties_with_a_stale_revision_changes_nothing(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        epic, idea, prepare = refine_and_approve(client, project, runner)
        [generate] = finish(runner, prepare, pr_url="https://github.com/acme/demo/pull/7", pr_state="open")
        finish(runner, generate, output=json.dumps(CARDS))
        news = {"title": "Métricas", "description": "n", "requirement_refs": ["RF-01"], "tradeoffs": "t", "impacts": "i"}
        add_pending_decision(client, epic, idea, runner, news)
        response = confirm_changes(client, epic, 2)
        assert dispatches(runner) == []

    assert response.status_code == 409 and response.json()["code"] == "technical_changed"
    body = client.get(epic_url(epic)).json()
    assert (body["status"], body["approved_revision"]) == ("executing", 2)


def test_confirming_novelties_with_a_new_repository_prepares_it_and_generates_the_cards(
    client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    from tests.test_epic_repositories import CARDS as REPO_CARDS
    from tests.test_epic_repositories import DOCS, approved, decision, ids, three_repo_project

    project = three_repo_project(client)
    api, web, docs = ids(project)
    with runner_online(client, project) as runner:
        epic, prepare_api = approved(client, project, runner)
        [prepare_web] = finish(runner, prepare_api, pr_url="https://github.com/acme/api/pull/1", pr_state="open")
        [generate] = finish(runner, prepare_web, pr_url="https://github.com/acme/web/pull/2", pr_state="open")
        finish(runner, generate, output=json.dumps(REPO_CARDS))
        idea = conversation(client, epic)
        news = decision("Portal de docs", [DOCS], "# ADR: portal")
        pending = add_pending_decision(client, epic, idea, runner, news)

        with caplog.at_level("INFO"):
            assert confirm_changes(client, epic, pending["technical_revision"]).status_code == 200
        [update_api] = dispatches(runner)
        assert (update_api["action"], update_api["repository_id"]) == ("update_adrs", api)
        [update_web] = finish(runner, update_api)
        assert (update_web["action"], update_web["repository_id"]) == ("update_adrs", web)
        [prepare_docs] = finish(runner, update_web)
        assert (prepare_docs["action"], prepare_docs["repository_id"]) == ("prepare", docs)
        [changed] = finish(runner, prepare_docs, pr_url="https://github.com/acme/docs/pull/3", pr_state="open")

    # The new repository came with its cards: only the changes are generated.
    assert (changed["action"], changed["context"]["scope"]) == ("generate_cards", "changed")
    [event] = [r for r in caplog.records if getattr(r, "event", None) == "epic_changes_confirmed"]
    assert event.new_repository is True


# ---------- complement round pending: blocks (AD-507) ----------


def open_complement_round(epic: dict[str, Any]) -> None:
    """Opens a complement round on the epic directly in the database."""
    from app.models import TechRound, TechRoundKind
    from tests.conftest import run_db

    async def work(session: Any) -> None:
        session.add(
            TechRound(
                epic_id=uuid.UUID(epic["id"]),
                kind=TechRoundKind.COMPLEMENT,
                seq=epic["technical_revision"] + 1,
                scope=[],
                objective="Cobrir relatórios",
            )
        )

    run_db(work)


def add_pending_confirmation(epic: dict[str, Any]) -> None:
    """The additive close of a complement: the technical revision moves past the approval."""
    from app.models import Epic
    from tests.conftest import run_db

    async def work(session: Any) -> None:
        row = await session.get(Epic, uuid.UUID(epic["id"]))
        row.technical_revision += 1

    run_db(work)


@pytest.mark.parametrize("blocker", ["round_open", "pending"])
def test_complement_pending_blocks_the_epic_actions(client: TestClient, blocker: str) -> None:
    project = adrs_off_project(client)
    with runner_online(client, project) as runner:
        runner.project = project
        epic = executing_with_failed_comment(client, runner)
        controller = next(c for c in epic["cards"] if c["type"] == "epic")
        for child in (c for c in epic["cards"] if c["type"] != "epic"):
            client.post(f"/api/v1/cards/{child['id']}/move", json={"column": "production"})
            card_finished(runner, job_dispatches(runner)[0], pr_merged=True)
        if blocker == "round_open":
            open_complement_round(epic)
        else:
            add_pending_confirmation(epic)
        body = client.get(epic_url(epic)).json()
        assert body["complement_open"] is (blocker == "round_open")
        assert body["pending_confirmation"] is (blocker == "pending")

        for response in (client.post(epic_url(epic, "/cards/generate")), client.post(publish_url(epic))):
            assert response.status_code == 409 and response.json()["code"] == "epic_state", response.text
        completion = client.post(f"/api/v1/cards/{controller['id']}/move", json={"column": "production"})
        assert completion.status_code == 409 and completion.json()["code"] == "epic_completion_blocked"
        assert ("complementar" in completion.json()["detail"]) == (blocker == "round_open")
        assert dispatches(runner) == []
        assert client.get(epic_url(epic)).json()["status"] == "executing"


@pytest.mark.parametrize("blocker", ["round_open", "pending"])
def test_complement_pending_blocks_retrying_the_preparation(client: TestClient, blocker: str) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        epic, _, prepare = refine_and_approve(client, project, runner)
        assert finish(runner, prepare, status="failed", error="git failed") == []
        failed = client.get(epic_url(epic)).json()
        assert failed["status"] == "prepare_failed"
        assert failed["complement_open"] is False and failed["pending_confirmation"] is False
        (open_complement_round if blocker == "round_open" else add_pending_confirmation)(failed)
        response = client.post(epic_url(epic, "/prepare/retry"))
        assert response.status_code == 409 and response.json()["code"] == "epic_state", response.text
        assert dispatches(runner) == []
