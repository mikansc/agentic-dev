"""The repository a card targets, the board's default repository and the epic's controller (epic 1e9a218d, D7, D8)."""

import uuid
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import KanbanBoard, TaskCard
from tests.conftest import default_board, make_project, run_db

API = "/api/v1"


def _two_repo_project(client: TestClient, name: str = "Multi") -> dict[str, Any]:
    return make_project(
        client,
        name=name,
        repositories=[
            {"repo_url": "https://github.com/acme/api", "alias": "API"},
            {"repo_url": "https://github.com/acme/web"},
        ],
    )


def _post_card(client: TestClient, project_id: str, **body: Any) -> Any:
    return client.post(f"{API}/projects/{project_id}/cards", json={"title": "Card", **body})


def _patch(client: TestClient, card_id: str, **body: Any) -> Any:
    return client.patch(f"{API}/cards/{card_id}", json=body)


def _set_default(client: TestClient, board_id: str, repository_id: str | None) -> Any:
    return client.patch(f"{API}/boards/{board_id}", json={"default_repository_id": repository_id})


def _set_card(card_id: str, **values: Any) -> None:
    async def work(session: AsyncSession) -> None:
        card = await session.get(TaskCard, uuid.UUID(card_id))
        assert card is not None
        for key, value in values.items():
            setattr(card, key, value)

    run_db(work)


# ---------- creation ----------


def test_single_repository_project_resolves_the_only_active_link(client: TestClient) -> None:
    project = make_project(client)
    response = _post_card(client, project["id"])
    assert response.status_code == 201, response.text
    card = response.json()
    link = project["repositories"][0]
    assert card["repository_id"] == link["id"]
    assert card["repository"] == {"id": link["id"], "label": "acme/demo", "slug": "acme/demo", "unlinked": False}
    # Reads of the board carry the same repository.
    board = client.get(f"{API}/projects/{project['id']}/board").json()
    assert board[0]["repository"]["label"] == "acme/demo"


def test_several_links_without_default_require_a_repository(client: TestClient) -> None:
    project = _two_repo_project(client)
    response = _post_card(client, project["id"])
    assert response.status_code == 422, response.text
    body = response.json()
    assert body["code"] == "repository_required"
    assert [(item["label"], item["slug"]) for item in body["repositories"]] == [("API", "acme/api"), ("acme/web", "acme/web")]
    assert client.get(f"{API}/projects/{project['id']}/board").json() == []


def test_explicit_repository_wins_over_the_board_default(client: TestClient) -> None:
    project = _two_repo_project(client)
    api_link, web_link = project["repositories"]
    board = default_board(client, project["id"])
    assert _set_default(client, board["id"], web_link["id"]).status_code == 200

    defaulted = _post_card(client, project["id"])
    assert defaulted.status_code == 201, defaulted.text
    assert defaulted.json()["repository"]["slug"] == "acme/web"

    explicit = _post_card(client, project["id"], repository_id=api_link["id"])
    assert explicit.status_code == 201, explicit.text
    assert explicit.json()["repository"] == {"id": api_link["id"], "label": "API", "slug": "acme/api", "unlinked": False}


def test_repository_of_another_project_or_unlinked_is_refused(client: TestClient) -> None:
    project = make_project(
        client,
        repositories=[
            {"repo_url": "https://github.com/acme/api"},
            {"repo_url": "https://github.com/acme/web"},
            {"repo_url": "https://github.com/acme/docs"},
        ],
    )
    other = make_project(client, name="Other", repo_url="https://github.com/acme/other")
    docs = project["repositories"][2]
    unlinked = client.delete(f"{API}/projects/{project['id']}/repositories/{docs['id']}")
    assert unlinked.status_code == 204, unlinked.text

    refused = _post_card(client, project["id"], repository_id=docs["id"])
    assert refused.status_code == 409 and refused.json()["code"] == "repository_unlinked"
    foreign = _post_card(client, project["id"], repository_id=other["repositories"][0]["id"])
    assert foreign.status_code == 404, foreign.text


def test_epic_controller_has_no_repository(client: TestClient) -> None:
    project = _two_repo_project(client)
    epic = client.post(f"{API}/projects/{project['id']}/epics", json={"title": "Épico"}).json()
    controller = epic["cards"][0]
    assert controller["type"] == "epic"
    assert controller["repository_id"] is None and controller["repository"] is None


# ---------- edits and type transitions ----------


def test_repository_changes_only_in_the_backlog(client: TestClient) -> None:
    project = _two_repo_project(client)
    api_link, web_link = project["repositories"]
    card = _post_card(client, project["id"], repository_id=api_link["id"]).json()

    changed = _patch(client, card["id"], repository_id=web_link["id"])
    assert changed.status_code == 200, changed.text
    assert changed.json()["repository"]["slug"] == "acme/web"

    _set_card(card["id"], column="doing")
    refused = _patch(client, card["id"], repository_id=api_link["id"])
    assert refused.status_code == 409 and refused.json()["code"] == "card_not_editable"
    assert client.get(f"{API}/cards/{card['id']}").json()["repository_id"] == web_link["id"]

    nulled = _patch(client, card["id"], repository_id=None)
    assert nulled.status_code == 422, nulled.text


def test_leaving_epic_resolves_a_repository_in_any_column(client: TestClient) -> None:
    project = _two_repo_project(client)
    web_link = project["repositories"][1]
    epic = client.post(f"{API}/projects/{project['id']}/epics", json={"title": "Épico"}).json()
    controller = epic["cards"][0]
    # Leaving `epic` needs a repository in any column: here, out of the Backlog with no default, a 422.
    _set_card(controller["id"], column="doing")
    refused = _patch(client, controller["id"], type="task")
    assert refused.status_code == 422 and refused.json()["code"] == "repository_required"

    board = default_board(client, project["id"])
    assert _set_default(client, board["id"], web_link["id"]).status_code == 200
    retyped = _patch(client, controller["id"], type="task")
    assert retyped.status_code == 200, retyped.text
    assert retyped.json()["repository_id"] == web_link["id"]


def test_becoming_epic_clears_the_repository(client: TestClient) -> None:
    project = make_project(client)
    epic = client.post(f"{API}/projects/{project['id']}/epics", json={"title": "Épico"}).json()
    controller = epic["cards"][0]
    assert client.delete(f"{API}/cards/{controller['id']}").status_code == 204
    card = _post_card(client, project["id"], epic_id=epic["id"]).json()
    assert card["repository_id"] == project["repositories"][0]["id"]

    to_epic = _patch(client, card["id"], type="epic")
    assert to_epic.status_code == 200, to_epic.text
    assert to_epic.json()["repository_id"] is None and to_epic.json()["repository"] is None


# ---------- board default ----------


def test_board_default_repository_must_be_an_active_link_of_the_project(client: TestClient) -> None:
    project = make_project(
        client,
        repositories=[
            {"repo_url": "https://github.com/acme/api"},
            {"repo_url": "https://github.com/acme/web"},
            {"repo_url": "https://github.com/acme/docs"},
        ],
    )
    other = make_project(client, name="Other", repo_url="https://github.com/acme/other")
    api_link, _, docs = project["repositories"]
    board = default_board(client, project["id"])

    set_default = _set_default(client, board["id"], api_link["id"])
    assert set_default.status_code == 200 and set_default.json()["default_repository_id"] == api_link["id"]
    foreign = _set_default(client, board["id"], other["repositories"][0]["id"])
    assert foreign.status_code == 404, foreign.text
    assert client.delete(f"{API}/projects/{project['id']}/repositories/{docs['id']}").status_code == 204
    unlinked = _set_default(client, board["id"], docs["id"])
    assert unlinked.status_code == 409 and unlinked.json()["code"] == "repository_unlinked"
    cleared = _set_default(client, board["id"], None)
    assert cleared.status_code == 200 and cleared.json()["default_repository_id"] is None

    created = client.post(
        f"{API}/projects/{project['id']}/boards",
        json={"name": "Web", "prefix": "WEB", "default_repository_id": api_link["id"]},
    )
    assert created.status_code == 201 and created.json()["default_repository_id"] == api_link["id"]

    async def stored_default(session: AsyncSession) -> uuid.UUID | None:
        stored = await session.get(KanbanBoard, uuid.UUID(created.json()["id"]))
        assert stored is not None
        return stored.default_repository_id

    assert run_db(stored_default) == uuid.UUID(api_link["id"])


# ---------- issue in the card's repository ----------


def test_issue_number_resolves_in_the_card_repository_and_foreign_url_is_refused(client: TestClient) -> None:
    project = _two_repo_project(client)
    api_link, web_link = project["repositories"]

    by_number = _post_card(client, project["id"], repository_id=api_link["id"], github_issue_number="#7")
    assert by_number.status_code == 201 and by_number.json()["github_issue_number"] == 7

    same_repo = _post_card(
        client, project["id"], repository_id=web_link["id"], github_issue_number="https://github.com/Acme/Web/issues/8"
    )
    assert same_repo.status_code == 201, same_repo.text
    assert same_repo.json()["github_issue_number"] == 8

    foreign = _post_card(
        client, project["id"], repository_id=api_link["id"], github_issue_number="https://github.com/acme/web/issues/9"
    )
    assert foreign.status_code == 422 and foreign.json()["code"] == "issue_repository_mismatch"

    edit_foreign = _patch(client, by_number.json()["id"], github_issue_number="https://github.com/acme/web/issues/9")
    assert edit_foreign.status_code == 422 and edit_foreign.json()["code"] == "issue_repository_mismatch"
    assert client.get(f"{API}/cards/{by_number.json()['id']}").json()["github_issue_number"] == 7


def test_changing_the_repository_of_a_card_with_issue_requires_the_issue(client: TestClient) -> None:
    project = _two_repo_project(client)
    api_link, web_link = project["repositories"]
    card = _post_card(client, project["id"], repository_id=api_link["id"], github_issue_number=7).json()

    missing = _patch(client, card["id"], repository_id=web_link["id"])
    assert missing.status_code == 422 and missing.json()["code"] == "validation_error"
    assert client.get(f"{API}/cards/{card['id']}").json()["repository_id"] == api_link["id"]

    # A URL of the old repository is checked against the new one.
    old_url = _patch(
        client, card["id"], repository_id=web_link["id"], github_issue_number="https://github.com/acme/api/issues/7"
    )
    assert old_url.status_code == 422 and old_url.json()["code"] == "issue_repository_mismatch"

    cleared = _patch(client, card["id"], repository_id=web_link["id"], github_issue_number=None)
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["repository_id"] == web_link["id"] and cleared.json()["github_issue_number"] is None

    # Without an issue, the repository changes alone; with a new issue of the new repository too.
    back = _patch(client, card["id"], repository_id=api_link["id"])
    assert back.status_code == 200, back.text
    moved = _patch(
        client, card["id"], repository_id=web_link["id"], github_issue_number="https://github.com/acme/web/issues/3"
    )
    assert moved.status_code == 200 and moved.json()["github_issue_number"] == 3


def test_card_issue_ref_uses_the_card_repository(client: TestClient) -> None:
    project = _two_repo_project(client)
    api_link, web_link = project["repositories"]
    card = _post_card(client, project["id"], repository_id=web_link["id"], github_issue_number=42).json()
    assert card["issue"] == {
        "number": 42,
        "repository_id": web_link["id"],
        "repository_slug": "acme/web",
        "url": "https://github.com/acme/web/issues/42",
    }

    without_issue = _post_card(client, project["id"], repository_id=api_link["id"]).json()
    assert without_issue["issue"] is None

    epic = client.post(f"{API}/projects/{project['id']}/epics", json={"title": "Épico"}).json()
    controller_id = epic["controller_card_id"] if "controller_card_id" in epic else None
    if controller_id is not None:
        controller = client.get(f"{API}/cards/{controller_id}").json()
    else:
        board = client.get(f"{API}/projects/{project['id']}/board").json()
        controller = next(c for c in board if c["type"] == "epic" and c["epic_id"] == epic["id"])
    assert controller["repository"] is None and controller["issue"] is None


def test_dispatch_uses_the_card_repository_and_needs_only_its_clone(client: TestClient) -> None:
    from tests.conftest import RUNNER_REPOS, issue_token, machine_online, make_chain, sync_runner
    from tests.test_dispatch_requester import _dispatches, _move

    project = make_project(
        client,
        repositories=[
            {
                "repo_url": "https://github.com/acme/api",
                "default_branch": "develop",
                "worktree_setup_command": "uv sync",
            },
            {
                "repo_url": "https://github.com/acme/web",
                "default_branch": "trunk",
                "worktree_setup_command": "npm ci",
            },
        ],
    )
    make_chain(client, project["id"], ("Dev",))
    api_link, web_link = project["repositories"]
    web_card = _post_card(client, project["id"], repository_id=web_link["id"], github_issue_number=11).json()
    api_card = _post_card(client, project["id"], repository_id=api_link["id"]).json()

    token = issue_token(client, name=f"web-only-{uuid.uuid4().hex[:8]}")["token"]
    RUNNER_REPOS[token] = ["acme/web"]
    with machine_online(client, token, "web-only") as runner:
        sync_runner(runner)
        _move(client, web_card, "doing")
        jobs = _dispatches(sync_runner(runner))
        assert len(jobs) == 1
        job = jobs[0]
        assert job["repository_id"] == web_link["id"]
        assert job["repo_url"] == "https://github.com/acme/web"
        assert job["base_branch"] == "trunk"
        assert job["setup_command"] == "npm ci"
        assert job["github_issue_number"] == 11

        _move(client, api_card, "doing")
        assert _dispatches(sync_runner(runner)) == []
        assert client.get(f"{API}/cards/{api_card['id']}").json()["status"] == "waiting_clone"
