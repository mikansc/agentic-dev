"""Preparing an epic per affected repository (epic 1e9a218d, D10–D13): the approval's preview and refusal, the
sequential preparation with selective retry, branch/ADRs/PR per repository and cards following their repository."""

from typing import Any

from fastapi.testclient import TestClient

from tests.conftest import make_epic, make_project, runner_online, set_card, sync_runner
from tests.test_epic_technical import approve, close_with, conversation, epic_url, start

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
