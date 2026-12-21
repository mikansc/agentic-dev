"""Preparing an epic per affected repository (epic 1e9a218d, D10–D13): the approval's preview and refusal, the
sequential preparation with selective retry, branch/ADRs/PR per repository and cards following their repository."""

import json
import uuid
from typing import Any

from fastapi.testclient import TestClient

from tests.conftest import (
    RUNNER_REPOS,
    issue_token,
    machine_online,
    make_agent,
    make_chain,
    make_epic,
    make_project,
    runner_online,
    set_card,
    set_column_pipelines,
    sync_runner,
)
from tests.test_epic_technical import approve, close_with, conversation, epic_url, review, start
from tests.test_waiting_clone import clone_requests

API, WEB, DOCS = "acme/api", "acme/web", "acme/docs"


def decision(title: str, repositories: list[str], adr: str | None = None) -> dict[str, Any]:
    return {
        "title": title,
        "description": f"Descrição de {title}",
        "requirement_refs": ["RF-01"],
        "tradeoffs": "t",
        "impacts": "i",
        "repositories": repositories,
        **({"adr": adr} if adr else {}),
    }


# D1 in api, D2 in web, D3 a project-level decision (no repository); docs is not affected.
DECISIONS = [
    decision("Sessões no Redis", [API], "# ADR: sessões"),
    decision("Tela de login", [WEB], "# ADR: login"),
    decision("Glossário do domínio", [], "# ADR: glossário"),
]


def three_repo_project(client: TestClient) -> dict[str, Any]:
    project = make_project(
        client,
        repositories=[
            {"repo_url": f"https://github.com/{API}", "alias": "api", "adr_dir": "docs/decisions"},
            {"repo_url": f"https://github.com/{WEB}", "alias": "web", "default_branch": "develop"},
            {"repo_url": f"https://github.com/{DOCS}", "alias": "docs"},
        ],
    )
    return project


def ids(project: dict[str, Any]) -> tuple[str, str, str]:
    api, web, docs = (repo["id"] for repo in project["repositories"])
    return api, web, docs


def refined(
    client: TestClient, project: dict[str, Any], runner: Any, decisions: list[dict[str, Any]] = DECISIONS
) -> tuple[dict[str, Any], dict[str, Any]]:
    """An epic whose initial round closed with `decisions` (revision 1), and its technical conversation."""
    epic = make_epic(client, project["id"])
    idea = conversation(client, start(client, epic))
    body = close_with(client, epic, idea, runner, {"type": "decisions", "summary": "## Arq", "decisions": decisions})
    assert body["technical_revision"] == 1, body
    return body, idea


def epic_dispatches(runner: Any) -> list[dict[str, Any]]:
    return [m for m in sync_runner(runner) if m["type"] == "EPIC_DISPATCH"]


def finish(runner: Any, dispatch: dict[str, Any], status: str = "success", **extra: Any) -> list[dict[str, Any]]:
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
    return epic_dispatches(runner)


def repositories(client: TestClient, epic: dict[str, Any]) -> list[tuple[str, str | None, str]]:
    return [(r["label"], r["status"], r["action"]) for r in client.get(epic_url(epic)).json()["repositories"]]


# ---------- approval: preview and refusal (D5, D10, D11) ----------


def test_the_planning_epic_previews_the_affected_repositories(client: TestClient) -> None:
    project = three_repo_project(client)
    api, web, _ = ids(project)
    with runner_online(client, project) as runner:
        epic, _ = refined(client, project, runner)

    preview = epic["repositories"]
    assert [(r["repository_id"], r["label"], r["status"], r["action"], r["has_branch"]) for r in preview] == [
        (api, "api", None, "prepare", False),
        (web, "web", None, "prepare", False),
    ]
    assert (preview[0]["adr_dir"], preview[1]["default_branch"]) == ("docs/decisions", "develop")
    # The project-level decision selects no repository.
    assert epic["decisions"][2]["current"]["repositories"] == []


def test_approval_without_affected_repositories_is_refused(client: TestClient) -> None:
    project = three_repo_project(client)
    with runner_online(client, project) as runner:
        epic, _ = refined(client, project, runner, [decision("Glossário", [])])
        response = approve(client, epic)
        assert epic_dispatches(runner) == []

    assert response.status_code == 409
    assert response.json()["code"] == "no_affected_repositories"
    assert "Revise as decisões" in response.json()["detail"]
    body = client.get(epic_url(epic)).json()
    assert (body["status"], body["approved_at"], body["repositories"]) == ("planning", None, [])


def test_approval_prepares_only_the_affected_repositories(client: TestClient) -> None:
    project = three_repo_project(client)
    with runner_online(client, project) as runner:
        epic, _ = refined(client, project, runner)
        response = approve(client, epic)
        assert response.status_code == 200, response.text
        sync_runner(runner)

    body = response.json()
    assert [(r["label"], r["action"]) for r in body["repositories"]] == [("api", "prepare"), ("web", "prepare")]
    assert {r["status"] for r in body["repositories"]} <= {"pending", "running"}


def test_progress_counts_the_cards_per_repository(client: TestClient) -> None:
    project = three_repo_project(client)
    api, web, _ = ids(project)
    epic = make_epic(client, project["id"])
    created = []
    for title, repository_id in (("A1", api), ("A2", api), ("W1", web)):
        response = client.post(
            f"/api/v1/projects/{project['id']}/cards",
            json={"title": title, "epic_id": epic["id"], "repository_id": repository_id},
        )
        assert response.status_code == 201, response.text
        created.append(response.json())
    set_card(created[0]["id"], is_archived=True)

    progress = client.get(epic_url(epic, "/progress")).json()
    assert (progress["total"], progress["done"]) == (3, 1)
    assert [(r["repository_id"], r["label"], r["total"], r["done"]) for r in progress["by_repository"]] == [
        (api, "api", 2, 1),
        (web, "web", 1, 0),
    ]


# ---------- sequential preparation, branch, ADRs and PR per repository (D12, D13) ----------

CARDS = {
    "type": "cards",
    "cards": [
        {
            "title": "Sessões",
            "description": "",
            "repository": "api",
            "requirement_refs": ["RF-01"],
            "decision_keys": ["D1"],
        }
    ],
}


def approved(client: TestClient, project: dict[str, Any], runner: Any) -> tuple[dict[str, Any], dict[str, Any]]:
    """The epic of DECISIONS approved, and the first repository's EPIC_DISPATCH."""
    epic, _ = refined(client, project, runner)
    assert approve(client, epic).status_code == 200
    [first] = epic_dispatches(runner)
    return epic, first


def test_each_affected_repository_gets_its_branch_adrs_and_pr_in_turn(client: TestClient) -> None:
    project = three_repo_project(client)
    api, web, docs = ids(project)
    with runner_online(client, project) as runner:
        epic, prepare_api = approved(client, project, runner)
        id8 = epic["id"][:8]

        assert (prepare_api["action"], prepare_api["repository_id"], prepare_api["repository_label"]) == ("prepare", api, "api")
        assert (prepare_api["base_branch"], prepare_api["adr_dir"]) == ("main", "docs/decisions")
        # The repository's decision and the project-level one, in the repository's ADR folder.
        assert [a["path"] for a in prepare_api["adrs"]] == [
            f"docs/decisions/{id8}-D1-sessoes-no-redis.md",
            f"docs/decisions/{id8}-D3-glossario-do-dominio.md",
        ]
        body = prepare_api["pr"]["body"]
        assert "## Decisões técnicas\n\n- **D1** Sessões no Redis" in body
        assert "## Decisões do projeto\n\n- **D3** Glossário do domínio" in body and "D2" not in body
        running = client.get(epic_url(epic)).json()
        assert running["job_repository_id"] == api
        assert [(r["label"], r["status"], r["attempts"]) for r in running["repositories"]] == [
            ("api", "running", 1),
            ("web", "pending", 0),
        ]

        # The next repository inherits the slot, with its own base branch, ADR folder and PR.
        [prepare_web] = finish(runner, prepare_api, pr_url="https://github.com/acme/api/pull/1", pr_state="open")
        assert (prepare_web["action"], prepare_web["repository_id"], prepare_web["base_branch"]) == ("prepare", web, "develop")
        assert prepare_web["feature_branch"] == prepare_api["feature_branch"]
        assert [a["path"] for a in prepare_web["adrs"]] == [
            f"docs/adr/{id8}-D2-tela-de-login.md",
            f"docs/adr/{id8}-D3-glossario-do-dominio.md",
        ]
        assert "- **D2** Tela de login" in prepare_web["pr"]["body"] and "D1" not in prepare_web["pr"]["body"]

        [generate] = finish(runner, prepare_web, pr_url="https://github.com/acme/web/pull/2", pr_state="open")
        assert (generate["action"], generate["context"]["scope"]) == ("generate_cards", "all")
        finish(runner, generate, output="```json\n" + json.dumps(CARDS) + "\n```")

    body = client.get(epic_url(epic)).json()
    assert body["status"] == "executing" and body["job_repository_id"] is None
    assert [(r["repository_id"], r["status"], r["has_branch"], r["feature_pr_url"]) for r in body["repositories"]] == [
        (api, "done", True, "https://github.com/acme/api/pull/1"),
        (web, "done", True, "https://github.com/acme/web/pull/2"),
    ]
    assert docs not in {r["repository_id"] for r in body["repositories"]}
    [summary] = client.get(f"/api/v1/projects/{project['id']}/epics").json()
    assert [(pr["label"], pr["url"], pr["state"]) for pr in summary["feature_prs"]] == [
        ("api", "https://github.com/acme/api/pull/1", "open"),
        ("web", "https://github.com/acme/web/pull/2", "open"),
    ]


def test_a_failure_names_the_repository_and_retry_resumes_from_it(client: TestClient) -> None:
    project = three_repo_project(client)
    api, web, _ = ids(project)
    with runner_online(client, project) as runner:
        epic, prepare_api = approved(client, project, runner)
        [prepare_web] = finish(runner, prepare_api, pr_url="https://github.com/acme/api/pull/1", pr_state="open")
        # The failure ends the preparation: nothing else is dispatched.
        assert finish(runner, prepare_web, status="failed", error="git push recusado") == []
        failed = client.get(epic_url(epic)).json()
        assert (failed["status"], failed["prepare_error"]) == ("prepare_failed", "Falha ao preparar web: git push recusado")
        assert [(r["label"], r["status"], r["error"], r["failures"]) for r in failed["repositories"]] == [
            ("api", "done", None, 0),
            ("web", "failed", "git push recusado", 1),
        ]

        # "Tentar de novo" resumes from the failed repository, without repeating the done one.
        assert client.post(epic_url(epic, "/prepare/retry")).status_code == 200
        [again] = epic_dispatches(runner)
        assert (again["action"], again["repository_id"]) == ("prepare", web)
        [generate] = finish(runner, again, pr_url="https://github.com/acme/web/pull/2", pr_state="open")
        assert generate["action"] == "generate_cards"

    repositories_after = client.get(epic_url(epic)).json()["repositories"]
    assert [(r["repository_id"], r["status"], r["attempts"], r["failures"]) for r in repositories_after] == [
        (api, "done", 1, 0),
        (web, "done", 2, 1),
    ]


def test_retry_with_every_repository_done_generates_the_cards_again(client: TestClient) -> None:
    project = three_repo_project(client)
    with runner_online(client, project) as runner:
        epic, prepare_api = approved(client, project, runner)
        [prepare_web] = finish(runner, prepare_api, pr_url="https://github.com/acme/api/pull/1")
        [generate] = finish(runner, prepare_web, pr_url="https://github.com/acme/web/pull/2")
        finish(runner, generate, output="Não consegui.")
        assert client.get(epic_url(epic)).json()["status"] == "prepare_failed"

        assert client.post(epic_url(epic, "/prepare/retry")).status_code == 200
        [again] = epic_dispatches(runner)
    assert (again["action"], again["context"]["scope"]) == ("generate_cards", "all")


def test_reapproval_prepares_the_new_repository_and_leaves_the_one_that_left(client: TestClient) -> None:
    project = three_repo_project(client)
    api, web, docs = ids(project)
    with runner_online(client, project) as runner:
        epic, idea = refined(client, project, runner, [decision("Sessões", [API], "# ADR"), decision("Guia", [DOCS])])
        assert approve(client, epic).status_code == 200
        [prepare_api] = epic_dispatches(runner)
        [prepare_docs] = finish(runner, prepare_api, pr_url="https://github.com/acme/api/pull/1")
        assert prepare_docs["repository_id"] == docs
        [generate] = finish(runner, prepare_docs, pr_url="https://github.com/acme/docs/pull/9")
        finish(runner, generate, output=json.dumps(CARDS))

        # D2 moves from docs to web: api updates its ADRs, web gets the branch, docs is left as it is.
        assert review(client, epic, [{"key": "D2", "comment": "É da web"}]).status_code == 202
        sync_runner(runner)
        close_with(client, epic, idea, runner, {"type": "decisions", "decisions": [{**decision("Guia", [WEB]), "key": "D2"}]})
        planning = client.get(epic_url(epic)).json()
        assert [(r["label"], r["action"], r["has_branch"]) for r in planning["repositories"]] == [
            ("api", "update_adrs", True),
            ("web", "prepare", False),
        ]
        assert approve(client, epic, revision=2).status_code == 200
        [update_api] = epic_dispatches(runner)
        assert (update_api["action"], update_api["repository_id"]) == ("update_adrs", api)
        [prepare_web] = finish(runner, update_api)
        assert (prepare_web["action"], prepare_web["repository_id"]) == ("prepare", web)
        # A new repository brings the cards of the changes.
        [changed] = finish(runner, prepare_web, pr_url="https://github.com/acme/web/pull/4")
        assert (changed["action"], changed["context"]["scope"]) == ("generate_cards", "changed")
        # The existing cards carry their repository, so the generator does not repeat them (D14).
        assert [(c["title"], c["repository"]) for c in changed["context"]["existing_cards"]] == [("Sessões", "api")]
        assert [r["label"] for r in changed["repositories"]] == ["api", "web"]

    rows = {r["label"]: r for r in client.get(epic_url(epic)).json()["repositories"]}
    assert (rows["api"]["action"], rows["api"]["status"], rows["api"]["attempts"]) == ("update_adrs", "done", 2)
    assert (rows["web"]["action"], rows["web"]["status"]) == ("prepare", "done")
    assert (rows["docs"]["status"], rows["docs"]["attempts"], rows["docs"]["feature_pr_url"]) == (
        "done",
        1,
        "https://github.com/acme/docs/pull/9",
    )


def test_reapproval_after_a_failure_leaves_the_failed_repository_that_left(client: TestClient) -> None:
    project = three_repo_project(client)
    api, web, docs = ids(project)
    with runner_online(client, project) as runner:
        epic, idea = refined(client, project, runner, [decision("Sessões", [API], "# ADR"), decision("Tela", [WEB])])
        assert approve(client, epic).status_code == 200
        [prepare_api] = epic_dispatches(runner)
        [prepare_web] = finish(runner, prepare_api, pr_url="https://github.com/acme/api/pull/1")
        assert finish(runner, prepare_web, status="failed", error="git push recusado") == []
        assert client.get(epic_url(epic)).json()["status"] == "prepare_failed"

        # The failed preparation goes back to review: D2 moves from web to docs.
        assert review(client, epic, [{"key": "D2", "comment": "É da docs"}]).status_code == 202
        sync_runner(runner)
        close_with(client, epic, idea, runner, {"type": "decisions", "decisions": [{**decision("Tela", [DOCS]), "key": "D2"}]})
        assert approve(client, epic, revision=2).status_code == 200
        # web left the set: it is not prepared, even failed; api updates its ADRs and docs gets the branch.
        [update_api] = epic_dispatches(runner)
        assert (update_api["action"], update_api["repository_id"]) == ("update_adrs", api)
        [prepare_docs] = finish(runner, update_api)
        assert (prepare_docs["action"], prepare_docs["repository_id"]) == ("prepare", docs)
        [generate] = finish(runner, prepare_docs, pr_url="https://github.com/acme/docs/pull/9")
        assert (generate["action"], generate["context"]["scope"]) == ("generate_cards", "all")

    rows = {r["repository_id"]: r for r in client.get(epic_url(epic)).json()["repositories"]}
    assert (rows[web]["status"], rows[web]["attempts"], rows[web]["has_branch"]) == ("failed", 1, False)
    assert (rows[api]["status"], rows[docs]["status"]) == ("done", "done")


def test_each_repository_waits_only_for_its_own_clone(client: TestClient) -> None:
    project = three_repo_project(client)
    api, web, _ = ids(project)
    with runner_online(client, project) as runner:
        epic, _ = refined(client, project, runner)
    token = issue_token(client, name=f"api-only-{uuid.uuid4().hex[:8]}")["token"]
    RUNNER_REPOS[token] = [API]
    with machine_online(client, token, "api-only", sync=False) as machine:
        assert approve(client, epic).status_code == 200
        # The api clone is on the machine: its preparation runs without asking for the others.
        [prepare_api] = epic_dispatches(machine)
        assert prepare_api["repository_id"] == api
        assert clone_requests(project) == []

        assert finish(machine, prepare_api, pr_url="https://github.com/acme/api/pull/1") == []
        waiting = client.get(epic_url(epic)).json()
        assert (waiting["job_state"], waiting["job_repository_id"]) == ("waiting_clone", web)
        assert [(r["label"], r["status"]) for r in waiting["repositories"]] == [("api", "done"), ("web", "pending")]
        assert {str(r.repository_id) for r in clone_requests(project)} == {web}


# ---------- card generation in the affected repositories (D8, D14) ----------


def test_the_generation_sees_only_the_affected_repositories_at_the_feature_branch(client: TestClient) -> None:
    project = three_repo_project(client)
    api, web, docs = ids(project)
    with runner_online(client, project) as runner:
        epic, prepare_api = approved(client, project, runner)
        [prepare_web] = finish(runner, prepare_api, pr_url="https://github.com/acme/api/pull/1")
        [generate] = finish(runner, prepare_web, pr_url="https://github.com/acme/web/pull/2")

    branch = prepare_api["feature_branch"]
    # docs is not affected: neither mounted nor offered to the cards.
    assert [(r["repository_id"], r["label"], r["folder"], r["base_branch"]) for r in generate["repositories"]] == [
        (api, "api", "api", branch),
        (web, "web", "web", branch),
    ]
    context = generate["context"]
    assert context["repositories"] == [
        {"label": "api", "slug": API, "folder": "api", "feature_branch": branch},
        {"label": "web", "slug": WEB, "folder": "web", "feature_branch": branch},
    ]
    assert [(d["key"], d["repositories"]) for d in context["decisions"]] == [("D1", ["api"]), ("D2", ["web"]), ("D3", [])]
    assert docs not in {r["repository_id"] for r in generate["repositories"]}


def test_the_generation_needs_only_the_affected_clones(client: TestClient) -> None:
    project = three_repo_project(client)
    with runner_online(client, project) as runner:
        epic, _ = refined(client, project, runner)
    token = issue_token(client, name=f"api-web-{uuid.uuid4().hex[:8]}")["token"]
    RUNNER_REPOS[token] = [API, WEB]
    with machine_online(client, token, "api-web", sync=False) as machine:
        assert approve(client, epic).status_code == 200
        [prepare_api] = epic_dispatches(machine)
        [prepare_web] = finish(machine, prepare_api, pr_url="https://github.com/acme/api/pull/1")
        # The machine has no docs clone, and the generation does not ask for it.
        [generate] = finish(machine, prepare_web, pr_url="https://github.com/acme/web/pull/2")
        assert generate["action"] == "generate_cards"
        assert clone_requests(project) == []


def test_generated_cards_resolve_alias_slug_and_folder_into_the_target_board_backlog(client: TestClient) -> None:
    project = three_repo_project(client)
    api, web, _ = ids(project)
    board = client.post(
        f"/api/v1/projects/{project['id']}/boards", json={"name": "Épicos", "prefix": "EP"}
    ).json()
    with runner_online(client, project) as runner:
        epic, _ = refined(client, project, runner)
        assert approve(client, epic, board_id=board["id"]).status_code == 200
        [prepare_api] = epic_dispatches(runner)
        [prepare_web] = finish(runner, prepare_api, pr_url="https://github.com/acme/api/pull/1")
        [generate] = finish(runner, prepare_web, pr_url="https://github.com/acme/web/pull/2")
        envelope = {
            "type": "cards",
            "cards": [
                {"title": "By alias", "repository": "API", "requirement_refs": ["RF-01"], "decision_keys": ["D1"]},
                {"title": "By slug", "repository": "ACME/WEB", "requirement_refs": ["RF-01"], "decision_keys": ["D2"]},
                {"title": "By folder", "repository": "web/", "requirement_refs": ["RF-01"], "decision_keys": ["D2"]},
            ],
        }
        finish(runner, generate, output=json.dumps(envelope))

    assert client.get(epic_url(epic)).json()["status"] == "executing"
    cards = client.get(f"/api/v1/projects/{project['id']}/board", params={"board_id": board["id"]}).json()
    epic_cards = [(c["title"], c["board_id"], c["column"], c["repository_id"]) for c in cards if c["type"] == "task"]
    assert epic_cards == [
        ("By alias", board["id"], "backlog", api),
        ("By slug", board["id"], "backlog", web),
        ("By folder", board["id"], "backlog", web),
    ]


def test_multi_repo_generation_rejects_missing_or_unaffected_repository_and_retries(client: TestClient) -> None:
    project = three_repo_project(client)
    with runner_online(client, project) as runner:
        epic, prepare_api = approved(client, project, runner)
        [prepare_web] = finish(runner, prepare_api, pr_url="https://github.com/acme/api/pull/1")
        [generate] = finish(runner, prepare_web, pr_url="https://github.com/acme/web/pull/2")

        # Card citing docs (active in project, but outside the epic's affected set) fails atomically.
        outside = {
            "type": "cards",
            "cards": [
                {"title": "OK", "repository": "api", "requirement_refs": ["RF-01"], "decision_keys": ["D1"]},
                {"title": "Fora", "repository": "docs", "requirement_refs": ["RF-01"], "decision_keys": ["D1"]},
            ],
        }
        finish(runner, generate, output=json.dumps(outside))
        failed = client.get(epic_url(epic)).json()
        assert failed["status"] == "prepare_failed"
        assert failed["prepare_error"] == "Card cita repositório fora do épico: docs"
        assert [c for c in client.get(f"/api/v1/projects/{project['id']}/board").json() if c["type"] == "task"] == []

        # Retry re-runs card generation.
        assert client.post(epic_url(epic, "/prepare/retry")).status_code == 200
        [retry_gen] = epic_dispatches(runner)
        assert (retry_gen["action"], retry_gen["context"]["scope"]) == ("generate_cards", "all")

        # Missing repository in a multi-repo epic also fails without creating cards.
        missing = {
            "type": "cards",
            "cards": [{"title": "Sem repo", "requirement_refs": ["RF-01"], "decision_keys": ["D1"]}],
        }
        finish(runner, retry_gen, output=json.dumps(missing))
        failed_missing = client.get(epic_url(epic)).json()
        assert failed_missing["status"] == "prepare_failed"
        assert "Sem repo" in failed_missing["prepare_error"]
        assert "api" in failed_missing["prepare_error"] and "web" in failed_missing["prepare_error"]
        assert [c for c in client.get(f"/api/v1/projects/{project['id']}/board").json() if c["type"] == "task"] == []

        # Retry again succeeds once every card names an affected repository.
        assert client.post(epic_url(epic, "/prepare/retry")).status_code == 200
        [retry_ok] = epic_dispatches(runner)
        finish(runner, retry_ok, output=json.dumps(CARDS))
        assert client.get(epic_url(epic)).json()["status"] == "executing"


# ---------- cards follow the branch of their repository (D13) ----------


def prepared(client: TestClient, project: dict[str, Any], runner: Any) -> tuple[dict[str, Any], str]:
    """The epic of DECISIONS executing, with api and web prepared (docs not), and its feature branch."""
    epic, prepare_api = approved(client, project, runner)
    [prepare_web] = finish(runner, prepare_api, pr_url="https://github.com/acme/api/pull/1")
    [generate] = finish(runner, prepare_web, pr_url="https://github.com/acme/web/pull/2")
    finish(runner, generate, output=json.dumps(CARDS))
    assert client.get(epic_url(epic)).json()["status"] == "executing"
    return epic, prepare_api["feature_branch"]


def epic_card(client: TestClient, project: dict[str, Any], epic: dict[str, Any], title: str, repository_id: str, **extra: Any) -> dict[str, Any]:
    response = client.post(
        f"/api/v1/projects/{project['id']}/cards",
        json={"title": title, "epic_id": epic["id"], "repository_id": repository_id, **extra},
    )
    assert response.status_code == 201, response.text
    card: dict[str, Any] = response.json()
    return card


def job_dispatches(runner: Any) -> list[dict[str, Any]]:
    return [m for m in sync_runner(runner) if m["type"] == "JOB_DISPATCH"]


def move(client: TestClient, card: dict[str, Any], column: str) -> None:
    response = client.post(f"/api/v1/cards/{card['id']}/move", json={"column": column})
    assert response.status_code == 200, response.text


def test_a_card_starts_from_the_feature_branch_only_in_a_prepared_repository(client: TestClient) -> None:
    project = three_repo_project(client)
    api, web, docs = ids(project)
    make_chain(client, project["id"], ("Dev",))
    with runner_online(client, project) as runner:
        epic, branch = prepared(client, project, runner)
        web_card = epic_card(client, project, epic, "Login", web, github_issue_number=12)
        epic_card(client, project, epic, "Sessões", api, github_issue_number=5)
        docs_card = epic_card(client, project, epic, "Guia", docs, github_issue_number=7)
        move(client, web_card, "doing")
        [web_job] = job_dispatches(runner)
        move(client, docs_card, "doing")
        [docs_job] = job_dispatches(runner)

    assert (web_job["repository_id"], web_job["base_branch"], web_job["epic"]["feature_branch"]) == (web, branch, branch)
    # The PR body of web closes only the issues of web's cards.
    assert web_job["epic"]["feature_pr_body"].endswith("Closes #12")
    assert "Closes #5" not in web_job["epic"]["feature_pr_body"]
    # docs has no feature branch: the card starts from its base branch and its PR targets it.
    assert (docs_job["repository_id"], docs_job["base_branch"]) == (docs, "main")
    assert (docs_job["epic"]["feature_branch"], docs_job["epic"]["feature_pr_body"]) == (None, None)


def test_only_a_card_of_a_prepared_repository_merges_into_the_feature_branch(client: TestClient) -> None:
    project = three_repo_project(client)
    api, _, docs = ids(project)
    with runner_online(client, project) as runner:
        epic, branch = prepared(client, project, runner)
        api_card = epic_card(client, project, epic, "Sessões", api)
        docs_card = epic_card(client, project, epic, "Guia", docs)
        move(client, api_card, "production")
        [merge] = job_dispatches(runner)
        move(client, docs_card, "production")
        assert job_dispatches(runner) == []

    assert (merge["task_id"], merge["actions"], merge["base_branch"]) == (api_card["id"], ["merge_pull_request"], branch)
    # Without a feature branch in docs, the final column just archives the card (its PR targets main).
    assert client.get(f"/api/v1/cards/{docs_card['id']}").json()["is_archived"]


def test_a_merge_conflict_cites_the_branch_of_the_cards_repository(client: TestClient) -> None:
    project = three_repo_project(client)
    _, web, _ = ids(project)
    dev = make_agent(client, project["id"], name="Dev")
    set_column_pipelines(client, project["id"], {"review": ([{"agent_id": dev["id"]}], False)})
    with runner_online(client, project) as runner:
        epic, branch = prepared(client, project, runner)
        card = epic_card(client, project, epic, "Login", web)
        move(client, card, "production")
        [merge] = job_dispatches(runner)
        runner.send_json(
            {
                "type": "JOB_FINISHED",
                "task_id": merge["task_id"],
                "job_id": merge["job_id"],
                "status": "failed",
                "error_code": "merge_conflict",
            }
        )
        [resolve] = [m for m in sync_runner(runner) if m["type"] == "JOB_DISPATCH"]

    assert (resolve["column"], resolve["base_branch"]) == ("review", branch)
    assert resolve["handoff"]["content"]["pending"] == [
        f"resolver conflito com a feature branch `{branch}` de web: atualize o branch do card a partir dela"
    ]
    assert client.get(f"/api/v1/cards/{card['id']}").json()["merge_conflict_at"] is not None
