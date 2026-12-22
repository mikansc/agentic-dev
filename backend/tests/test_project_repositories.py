import asyncio
import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import db
from app.models import Epic, EpicStatus, Project, ProjectRepository, TaskCard
from app.schemas.project import ProjectRepositoryCreate, ProjectRepositoryUpdate
from app.services import project_repositories as repository_service
from app.services.errors import (
    DuplicateAliasError,
    DuplicateRepositoryError,
    LastRepositoryError,
    RepoAccessDeniedError,
)
from app.services.github_client import GitHubRepo
from tests.conftest import default_board, get_user, make_project, run_db


def _post_project(client: TestClient, repositories: list[dict[str, Any]], name: str = "Demo") -> dict[str, Any]:
    response = client.post("/api/v1/projects", json={"name": name, "repositories": repositories})
    assert response.status_code == 201, response.text
    return response.json()


def _repo_url(owner: str, repo: str) -> str:
    return f"https://github.com/{owner}/{repo}"


def test_create_project_with_multiple_repositories_canonicalizes_urls_and_orders_links(
    client: TestClient,
) -> None:
    body = _post_project(
        client,
        [
            {
                "repo_url": "git@github.com:acme/api.git",
                "alias": "  API  ",
                "default_branch": "develop",
                "worktree_setup_command": "uv sync",
                "adr_dir": "/decisions/",
            },
            {"repo_url": "https://github.com/acme/web/", "alias": "   ", "default_branch": "main"},
        ],
    )
    first, second = body["repositories"]
    assert (first["repo_url"], first["repo_slug"], first["alias"], first["label"]) == (
        "https://github.com/acme/api",
        "acme/api",
        "API",
        "API",
    )
    assert (first["default_branch"], first["worktree_setup_command"], first["adr_dir"], first["position"]) == (
        "develop",
        "uv sync",
        "decisions",
        0,
    )
    assert (second["repo_url"], second["repo_slug"], second["alias"], second["label"]) == (
        "https://github.com/acme/web",
        "acme/web",
        None,
        "acme/web",
    )
    assert second["position"] == 1
    listed = client.get(f"/api/v1/projects/{body['id']}/repositories")
    assert [r["id"] for r in listed.json()] == [first["id"], second["id"]]


def test_creation_checks_github_access_for_every_repository(client: TestClient, monkeypatch: Any) -> None:
    from app.services import repo_access

    seen: list[str] = []

    async def access(session: AsyncSession, user: Any, repo_url: str) -> GitHubRepo:
        seen.append(repo_url)
        owner, repo = repo_access.parse_repo_url(repo_url)
        if repo == "private":
            raise RepoAccessDeniedError("no access")
        return GitHubRepo(
            full_name=f"{owner}/{repo}",
            html_url=f"https://github.com/{owner}/{repo}",
            default_branch="main",
            private=False,
            owner=owner,
        )

    monkeypatch.setattr(repo_access, "require_access", access)
    ok = client.post(
        "/api/v1/projects",
        json={"name": "OK", "repositories": [{"repo_url": _repo_url("acme", "one")}, {"repo_url": _repo_url("acme", "two")}]},
    )
    assert ok.status_code == 201, ok.text
    assert seen == [_repo_url("acme", "one"), _repo_url("acme", "two")]

    seen.clear()
    denied = client.post(
        "/api/v1/projects",
        json={
            "name": "Denied",
            "repositories": [
                {"repo_url": _repo_url("acme", "one"), "alias": "api"},
                {"repo_url": _repo_url("acme", "private")},
            ],
        },
    )
    assert denied.status_code == 403, denied.text
    bad = denied.json()
    assert bad["code"] == "repo_access_denied"
    assert bad["repositories"][0]["repo_url"] == _repo_url("acme", "private")
    # No partially created project.
    assert [p["name"] for p in client.get("/api/v1/projects").json()] == ["OK"]


def test_creation_rejects_duplicate_repository_and_aliases_before_github(
    client: TestClient, monkeypatch: Any
) -> None:
    from app.services import repo_access

    async def must_not_be_called(*args: Any, **kwargs: Any) -> GitHubRepo:
        raise AssertionError("GitHub access must not be checked for an invalid request")

    monkeypatch.setattr(repo_access, "require_access", must_not_be_called)
    duplicate = client.post(
        "/api/v1/projects",
        json={
            "name": "Dup",
            "repositories": [
                {"repo_url": _repo_url("acme", "api")},
                {"repo_url": "git@github.com:acme/api.git"},
            ],
        },
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["code"] == "duplicate_repository"

    alias = client.post(
        "/api/v1/projects",
        json={
            "name": "Alias",
            "repositories": [
                {"repo_url": _repo_url("acme", "api"), "alias": "Backend"},
                {"repo_url": _repo_url("acme", "web"), "alias": "backend"},
            ],
        },
    )
    assert alias.status_code == 409
    assert alias.json()["code"] == "duplicate_alias"


def test_add_and_update_repository_links(client: TestClient) -> None:
    project = _post_project(client, [{"repo_url": _repo_url("acme", "api"), "alias": "API"}])
    pid = project["id"]
    first_id = project["repositories"][0]["id"]

    added = client.post(
        f"/api/v1/projects/{pid}/repositories",
        json={
            "repo_url": "git@github.com:acme/web.git",
            "alias": "Web",
            "default_branch": "develop",
            "worktree_setup_command": "npm ci",
            "adr_dir": "docs/decisions",
        },
    )
    assert added.status_code == 201, added.text
    link = added.json()
    assert (link["repo_slug"], link["alias"], link["label"], link["default_branch"]) == (
        "acme/web",
        "Web",
        "Web",
        "develop",
    )
    assert link["position"] == 1

    updated = client.patch(
        f"/api/v1/projects/{pid}/repositories/{first_id}",
        json={
            "alias": "Backend",
            "default_branch": "trunk",
            "worktree_setup_command": "make setup",
            "adr_dir": "/adr/",
        },
    )
    assert updated.status_code == 200, updated.text
    body = updated.json()
    assert (body["alias"], body["label"], body["default_branch"], body["worktree_setup_command"], body["adr_dir"]) == (
        "Backend",
        "Backend",
        "trunk",
        "make setup",
        "adr",
    )
    assert body["repo_url"] == _repo_url("acme", "api")

    cleared = client.patch(
        f"/api/v1/projects/{pid}/repositories/{first_id}",
        json={"alias": None, "worktree_setup_command": "  "},
    ).json()
    assert cleared["alias"] is None and cleared["label"] == "acme/api"
    assert cleared["worktree_setup_command"] is None

    # Repository URL is immutable: sending it is a validation error, even with the same value.
    immutable = client.patch(
        f"/api/v1/projects/{pid}/repositories/{first_id}",
        json={"repo_url": _repo_url("acme", "other")},
    )
    assert immutable.status_code == 422
    # Explicit null for NOT NULL fields is refused.
    assert client.patch(
        f"/api/v1/projects/{pid}/repositories/{first_id}",
        json={"default_branch": None},
    ).status_code == 422


def test_duplicate_alias_case_insensitive_and_case_preserving_update(client: TestClient) -> None:
    project = _post_project(
        client,
        [
            {"repo_url": _repo_url("acme", "api"), "alias": "Backend"},
            {"repo_url": _repo_url("acme", "web"), "alias": "Frontend"},
        ],
    )
    pid = project["id"]
    second_id = project["repositories"][1]["id"]
    refused = client.patch(f"/api/v1/projects/{pid}/repositories/{second_id}", json={"alias": "backend"})
    assert refused.status_code == 409
    assert refused.json()["code"] == "duplicate_alias"
    # Changing only the case of its own alias is allowed.
    same = client.patch(f"/api/v1/projects/{pid}/repositories/{second_id}", json={"alias": "FRONTEND"})
    assert same.status_code == 200 and same.json()["alias"] == "FRONTEND"


def test_add_repository_rejects_active_duplicate_repository_and_alias(client: TestClient) -> None:
    project = _post_project(client, [{"repo_url": _repo_url("acme", "api"), "alias": "API"}])
    pid = project["id"]
    duplicate = client.post(
        f"/api/v1/projects/{pid}/repositories",
        json={"repo_url": "git@github.com:acme/api.git"},
    )
    assert duplicate.status_code == 409 and duplicate.json()["code"] == "duplicate_repository"

    alias = client.post(
        f"/api/v1/projects/{pid}/repositories",
        json={"repo_url": _repo_url("acme", "web"), "alias": "api"},
    )
    assert alias.status_code == 409 and alias.json()["code"] == "duplicate_alias"


def test_unlink_blocks_on_last_repository(client: TestClient) -> None:
    project = _post_project(client, [{"repo_url": _repo_url("acme", "api")}])
    link = project["repositories"][0]
    response = client.delete(f"/api/v1/projects/{project['id']}/repositories/{link['id']}")
    assert response.status_code == 409
    assert response.json()["code"] == "last_repository"
    assert client.get(f"/api/v1/projects/{project['id']}").json()["repositories"][0]["unlinked_at"] is None


def test_unlink_blocks_on_active_cards_and_epics(client: TestClient) -> None:
    project = _post_project(
        client,
        [{"repo_url": _repo_url("acme", "api")}, {"repo_url": _repo_url("acme", "web")}],
    )
    pid = project["id"]
    link = project["repositories"][0]
    card = client.post(f"/api/v1/projects/{pid}/cards", json={"title": "Card ativo", "repository_id": link["id"]}).json()
    epic = client.post(f"/api/v1/projects/{pid}/epics", json={"title": "Épico ativo"}).json()
    blocked = client.delete(f"/api/v1/projects/{pid}/repositories/{link['id']}")
    assert blocked.status_code == 409, blocked.text
    body = blocked.json()
    assert body["code"] == "repository_unlink_blocked"
    assert {"card_id": card["id"], "key": card["key"]} in body["blockers"]["cards"]
    assert body["blockers"]["epics"] == [{"epic_id": epic["id"], "title": "Épico ativo"}]
    assert client.get(f"/api/v1/projects/{pid}").json()["repositories"][0]["unlinked_at"] is None

    # Archived cards and completed/archived epics do not block (the epic's controller card is a card too).
    async def close_items(session: AsyncSession) -> None:
        stored_card = await session.get(TaskCard, uuid.UUID(card["id"]))
        assert stored_card is not None
        stored_card.is_archived = True
        from sqlalchemy import select

        for project_card in (await session.scalars(select(TaskCard).where(TaskCard.project_id == uuid.UUID(pid)))).all():
            project_card.is_archived = True
            project_card.archived_at = project_card.created_at
        stored_epic = await session.get(Epic, uuid.UUID(epic["id"]))
        assert stored_epic is not None
        stored_epic.status = EpicStatus.COMPLETED

    run_db(close_items)
    unlinked = client.delete(f"/api/v1/projects/{pid}/repositories/{link['id']}")
    assert unlinked.status_code == 204, unlinked.text
    assert client.get(f"/api/v1/projects/{pid}/repositories").json()[0]["id"] != link["id"]


def test_unlink_is_blocked_only_by_cards_of_that_repository_and_clears_board_defaults(client: TestClient) -> None:
    project = _post_project(
        client,
        [{"repo_url": _repo_url("acme", "api")}, {"repo_url": _repo_url("acme", "web")}],
    )
    pid = project["id"]
    api_link, web_link = project["repositories"]
    board = default_board(client, pid)

    async def target_and_default(session: AsyncSession) -> None:
        from app.models import KanbanBoard

        stored = await session.get(KanbanBoard, uuid.UUID(board["id"]))
        assert stored is not None
        stored.default_repository_id = uuid.UUID(web_link["id"])

    run_db(target_and_default)
    card = client.post(f"/api/v1/projects/{pid}/cards", json={"title": "Card da API", "repository_id": api_link["id"]})
    assert card.status_code == 201, card.text

    blocked = client.delete(f"/api/v1/projects/{pid}/repositories/{api_link['id']}")
    assert blocked.status_code == 409 and blocked.json()["code"] == "repository_unlink_blocked"
    assert blocked.json()["blockers"]["cards"] == [{"card_id": card.json()["id"], "key": card.json()["key"]}]

    unlinked = client.delete(f"/api/v1/projects/{pid}/repositories/{web_link['id']}")
    assert unlinked.status_code == 204, unlinked.text

    async def board_default(session: AsyncSession) -> uuid.UUID | None:
        from app.models import KanbanBoard

        stored = await session.get(KanbanBoard, uuid.UUID(board["id"]))
        assert stored is not None
        return stored.default_repository_id

    assert run_db(board_default) is None


def test_unlinked_link_is_read_only_and_readding_same_slug_reactivates_same_row(client: TestClient) -> None:
    project = _post_project(
        client,
        [
            {"repo_url": _repo_url("acme", "api"), "alias": "API", "default_branch": "develop"},
            {"repo_url": _repo_url("acme", "web"), "alias": "Web"},
        ],
    )
    pid = project["id"]
    first = project["repositories"][0]
    assert client.delete(f"/api/v1/projects/{pid}/repositories/{first['id']}").status_code == 204

    # The active list and project read exclude the unlinked link; `include_unlinked=true` keeps it read-only in order.
    assert [r["id"] for r in client.get(f"/api/v1/projects/{pid}/repositories").json()] == [
        project["repositories"][1]["id"]
    ]
    all_links = client.get(f"/api/v1/projects/{pid}/repositories", params={"include_unlinked": True}).json()
    assert [(r["id"], r["unlinked_at"] is not None) for r in all_links] == [
        (first["id"], True),
        (project["repositories"][1]["id"], False),
    ]
    assert [r["id"] for r in client.get(f"/api/v1/projects/{pid}").json()["repositories"]] == [
        project["repositories"][1]["id"]
    ]
    readonly = client.patch(f"/api/v1/projects/{pid}/repositories/{first['id']}", json={"alias": "Outro"})
    assert readonly.status_code == 409 and readonly.json()["code"] == "repository_unlinked"
    again = client.delete(f"/api/v1/projects/{pid}/repositories/{first['id']}")
    assert again.status_code == 409 and again.json()["code"] == "repository_unlinked"

    async def preserved(session: AsyncSession) -> tuple[Any, ...]:
        row = await session.get(ProjectRepository, uuid.UUID(first["id"]))
        assert row is not None
        return (row.alias, row.default_branch, row.unlinked_at, row.unlinked_by_id)

    alias, branch, unlinked_at, unlinked_by = run_db(preserved)
    assert (alias, branch) == ("API", "develop")
    assert unlinked_at is not None and unlinked_by is not None

    # A conflicting alias is validated again on reactivation.
    replacement = client.post(
        f"/api/v1/projects/{pid}/repositories",
        json={"repo_url": _repo_url("acme", "mobile"), "alias": "api"},
    )
    assert replacement.status_code == 201, replacement.text
    conflict = client.post(
        f"/api/v1/projects/{pid}/repositories",
        json={"repo_url": _repo_url("acme", "api"), "alias": "API"},
    )
    assert conflict.status_code == 409 and conflict.json()["code"] == "duplicate_alias"
    # The failed reactivation did not alter the unlinked row.
    async def still_unlinked(session: AsyncSession) -> bool:
        row = await session.get(ProjectRepository, uuid.UUID(first["id"]))
        assert row is not None
        return row.unlinked_at is not None

    assert run_db(still_unlinked)
    # Free the alias again, then reactivate the original row.
    assert client.delete(f"/api/v1/projects/{pid}/repositories/{replacement.json()['id']}").status_code == 204

    reactivated = client.post(
        f"/api/v1/projects/{pid}/repositories",
        json={
            "repo_url": "git@github.com:acme/api.git",
            "alias": "API",
            "default_branch": "main",
            "worktree_setup_command": "make",
            "adr_dir": "docs/adr",
        },
    )
    assert reactivated.status_code == 201, reactivated.text
    link = reactivated.json()
    assert link["id"] == first["id"]
    assert link["repo_slug"] == "acme/api"
    assert link["unlinked_at"] is None and link["unlinked_by_id"] is None
    assert link["default_branch"] == "main" and link["worktree_setup_command"] == "make"
    # The re-added link is active and editable again.
    assert [r["id"] for r in client.get(f"/api/v1/projects/{pid}/repositories").json()] == [
        first["id"],
        project["repositories"][1]["id"],
    ]
    assert client.patch(f"/api/v1/projects/{pid}/repositories/{first['id']}", json={"alias": "Core"}).status_code == 200


def test_project_and_repository_changes_broadcast_project_updated(client: TestClient) -> None:
    project = _post_project(client, [{"repo_url": _repo_url("acme", "api")}])
    pid = project["id"]
    link = project["repositories"][0]

    def receive_project_updated(browser: Any) -> dict[str, Any]:
        for _ in range(20):
            message = browser.receive_json()
            if message["type"] == "PROJECT_UPDATED":
                return message
        raise AssertionError("PROJECT_UPDATED not received")

    with client.websocket_connect(f"/ws/clients?project_id={pid}") as browser:
        assert client.patch(f"/api/v1/projects/{pid}", json={"name": "Renamed"}).status_code == 200
        assert receive_project_updated(browser) == {"type": "PROJECT_UPDATED", "project_id": pid}

        added = client.post(f"/api/v1/projects/{pid}/repositories", json={"repo_url": _repo_url("acme", "web")})
        assert added.status_code == 201
        assert receive_project_updated(browser) == {"type": "PROJECT_UPDATED", "project_id": pid}

        assert client.patch(
            f"/api/v1/projects/{pid}/repositories/{link['id']}", json={"alias": "API"}
        ).status_code == 200
        assert receive_project_updated(browser) == {"type": "PROJECT_UPDATED", "project_id": pid}

        assert client.delete(f"/api/v1/projects/{pid}/repositories/{added.json()['id']}").status_code == 204
        assert receive_project_updated(browser) == {"type": "PROJECT_UPDATED", "project_id": pid}


def test_repository_routes_validate_project_and_link_scope(client: TestClient) -> None:
    first = make_project(client, name="First")
    second = make_project(client, name="Second")
    link = first["repositories"][0]
    foreign = client.get(f"/api/v1/projects/{second['id']}/repositories").json()[0]

    wrong_scope = client.patch(
        f"/api/v1/projects/{first['id']}/repositories/{foreign['id']}", json={"alias": "X"}
    )
    assert wrong_scope.status_code == 404
    missing = client.get("/api/v1/projects/00000000-0000-0000-0000-000000000000/repositories")
    assert missing.status_code == 404
    assert client.get(f"/api/v1/projects/{first['id']}/repositories").status_code == 200
    assert link["project_id"] == first["id"]
    # The default board exists independently of repository links (legacy flows keep working).
    assert default_board(client, first["id"])["project_id"] == first["id"]


def test_default_branch_rejects_blank_and_whitespace_and_strips(client: TestClient) -> None:
    for invalid in ("   ", "\t\n", "main branch"):
        created = client.post(
            "/api/v1/projects",
            json={"name": "BlankBranch", "repositories": [{"repo_url": _repo_url("acme", "api"), "default_branch": invalid}]},
        )
        assert created.status_code == 422, (invalid, created.text)

    project = _post_project(client, [{"repo_url": _repo_url("acme", "api"), "default_branch": "  main  "}])
    pid = project["id"]
    link_id = project["repositories"][0]["id"]
    assert project["repositories"][0]["default_branch"] == "main"

    for invalid in ("   ", "feat branch"):
        added = client.post(
            f"/api/v1/projects/{pid}/repositories",
            json={"repo_url": _repo_url("acme", "web"), "default_branch": invalid},
        )
        assert added.status_code == 422, (invalid, added.text)
        updated = client.patch(
            f"/api/v1/projects/{pid}/repositories/{link_id}",
            json={"default_branch": invalid},
        )
        assert updated.status_code == 422, (invalid, updated.text)

    added_ok = client.post(
        f"/api/v1/projects/{pid}/repositories",
        json={"repo_url": _repo_url("acme", "web"), "default_branch": "  develop  "},
    )
    assert added_ok.status_code == 201 and added_ok.json()["default_branch"] == "develop"

    updated_ok = client.patch(
        f"/api/v1/projects/{pid}/repositories/{link_id}",
        json={"default_branch": "  trunk  "},
    )
    assert updated_ok.status_code == 200 and updated_ok.json()["default_branch"] == "trunk"


def test_add_and_update_repository_convert_integrity_errors_to_409(
    client: TestClient, monkeypatch: Any
) -> None:
    project = _post_project(client, [{"repo_url": _repo_url("acme", "api"), "alias": "API"}])
    pid = uuid.UUID(project["id"])

    async def noop_check_alias(*args: Any, **kwargs: Any) -> None:
        return None

    async def race_duplicate_slug() -> None:
        async def insert_concurrently(*args: Any, **kwargs: Any) -> None:
            monkeypatch.setattr(repository_service, "_check_alias", noop_check_alias)
            async with db.session() as other:
                proj = await other.get_one(Project, pid)
                await repository_service.add_repository(
                    other, proj, ProjectRepositoryCreate(repo_url=_repo_url("acme", "web"))
                )

        monkeypatch.setattr(repository_service, "_check_alias", insert_concurrently)
        async with db.session() as session:
            proj = await session.get_one(Project, pid)
            with pytest.raises(DuplicateRepositoryError):
                await repository_service.add_repository(
                    session, proj, ProjectRepositoryCreate(repo_url=_repo_url("acme", "web"))
                )

    asyncio.run(race_duplicate_slug())

    monkeypatch.setattr(repository_service, "_check_alias", noop_check_alias)

    async def race_duplicate_alias_on_add() -> None:
        async with db.session() as session:
            proj = await session.get_one(Project, pid)
            with pytest.raises(DuplicateAliasError):
                await repository_service.add_repository(
                    session, proj, ProjectRepositoryCreate(repo_url=_repo_url("acme", "other"), alias="api")
                )

    asyncio.run(race_duplicate_alias_on_add())

    async def race_duplicate_alias_on_update() -> None:
        async with db.session() as session:
            links = await repository_service.active_repositories(session, pid)
            web_link = next(item for item in links if item.repo_slug == "acme/web")
            with pytest.raises(DuplicateAliasError):
                await repository_service.update_repository(
                    session, pid, web_link, ProjectRepositoryUpdate(alias="api")
                )

    asyncio.run(race_duplicate_alias_on_update())


def test_concurrent_unlinks_cannot_leave_project_with_zero_active_repositories(
    client: TestClient, monkeypatch: Any
) -> None:
    project = _post_project(
        client,
        [{"repo_url": _repo_url("acme", "api")}, {"repo_url": _repo_url("acme", "web")}],
    )
    pid = uuid.UUID(project["id"])
    first_id = uuid.UUID(project["repositories"][0]["id"])
    second_id = uuid.UUID(project["repositories"][1]["id"])
    owner_id = get_user().id
    orig_blockers = repository_service._blockers
    raced = False

    async def race_during_blockers(
        session: AsyncSession, project_id: uuid.UUID, link_id: uuid.UUID
    ) -> dict[str, object]:
        nonlocal raced
        result = await orig_blockers(session, project_id, link_id)
        if not raced:
            raced = True
            async with db.session() as other:
                other_proj = await other.get_one(Project, pid)
                other_link = await repository_service.get_repository(other, pid, first_id)
                await repository_service.unlink_repository(other, other_proj, other_link, owner_id)
        return result

    monkeypatch.setattr(repository_service, "_blockers", race_during_blockers)

    async def run() -> None:
        async with db.session() as session:
            proj = await session.get_one(Project, pid)
            link = await repository_service.get_repository(session, pid, second_id)
            with pytest.raises(LastRepositoryError):
                await repository_service.unlink_repository(session, proj, link, owner_id)

    asyncio.run(run())
    remaining = client.get(f"/api/v1/projects/{pid}/repositories").json()
    assert [item["id"] for item in remaining] == [str(second_id)]


def test_workspace_folders_match_runner_folder_pattern() -> None:
    """R1: folders must match the runner's `^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$` pattern, including leading
    underscores, names longer than 100 chars, and collision suffixes on 100-char bases."""
    import re

    folder_pattern = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$")
    long_repo = "a" * 100
    links = [
        ProjectRepository(id=uuid.uuid4(), repo_slug="acme/_tools"),
        ProjectRepository(id=uuid.uuid4(), repo_slug="acme/.github"),
        ProjectRepository(id=uuid.uuid4(), repo_slug="acme/___"),
        ProjectRepository(id=uuid.uuid4(), repo_slug=f"owner-one/{long_repo}"),
        ProjectRepository(id=uuid.uuid4(), repo_slug=f"owner-two/{long_repo}"),
        ProjectRepository(id=uuid.uuid4(), repo_slug=f"{'o' * 39}/{'r' * 100}"),
        ProjectRepository(id=uuid.uuid4(), repo_slug=f"{'o' * 39}/{'r' * 99}x"),
        ProjectRepository(id=uuid.uuid4(), repo_slug=f"{'p' * 39}/{'z' * 60}"),
        ProjectRepository(id=uuid.uuid4(), repo_slug=f"{'p' * 39}/{'z' * 60}"),
    ]

    folders = repository_service.workspace_folders(links)

    assert folders[links[0].id] == "tools"
    assert folders[links[1].id] == "github"
    assert folders[links[2].id] == "repo"
    assert len(set(folders.values())) == len(links)
    for folder in folders.values():
        assert folder_pattern.match(folder), f"invalid folder: {folder!r} (len={len(folder)})"
