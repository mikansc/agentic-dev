"""Repository provisioning from a template (RF-06 to RF-09, D4, D10, D11, D18, D20, D22).

GitHub is mocked with respx: these tests assert the REST calls, the atomic Git Data commit, the project
registration and every partial-failure warning. The offline simulator flow lives in
`test_repo_provisioning_mock.py`.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Iterator
from datetime import timedelta
from typing import Any

import httpx
import pytest
import respx
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import crypto
from app.core.current_user import CurrentUser
from app.models import KanbanBoard, PipelineStep, Project, UserGitHubPat
from app.models.mixins import utcnow
from app.schemas.repo_template import TemplateProjectDefaults
from app.services import github_auth, repo_provisioning
from app.services.errors import GitHubAppPermissionError, GitHubPatRequiredError, RepoAlreadyExistsError
from app.services.github_client import GitHubTokens
from app.services.repo_provisioning import ProvisionRequest, ProvisionResult
from tests.conftest import fail_project_creation, get_user, provisioning_leftovers, run_db

pytestmark = pytest.mark.real_github

API = "https://api.github.com"
PAT = "ghp_provisioningSecret123"
APP_TOKEN = "ghu_app_token"
INSTALL_URL = "https://github.com/apps/agentic-dev-test/installations/new"
FILES = {
    "README.md": "# Widgets\n\nTemplate README\n",
    "AGENTS.md": "# Guidelines\n",
    ".agents/rules/rtk.md": "# RTK\n",
}


@pytest.fixture
def github() -> Iterator[respx.MockRouter]:
    with respx.mock(assert_all_called=False) as router:
        yield router


def current_user() -> CurrentUser:
    return CurrentUser.from_user(get_user(), auth_method="session")


def store_pat(token: str = PAT) -> uuid.UUID:
    """Stores a personal token for the fixture's admin without going through GitHub validation."""
    user = get_user()

    async def work(session: AsyncSession) -> None:
        row = await session.get(UserGitHubPat, user.id)
        if row is None:
            row = UserGitHubPat(user_id=user.id)
            session.add(row)
        row.token_enc = crypto.encrypt(token)
        row.token_type = "classic"
        row.github_login = user.github_login
        row.scopes = "repo"

    run_db(work)
    return user.id


def authorize_app(token: str = APP_TOKEN) -> uuid.UUID:
    user = get_user()
    now = utcnow()

    async def work(session: AsyncSession) -> None:
        await github_auth.save(
            session,
            user.id,
            GitHubTokens(token, now + timedelta(hours=8), "ghr_app", now + timedelta(days=180)),
        )

    run_db(work)
    return user.id


def repo_payload(full_name: str, *, default_branch: str = "main") -> dict[str, Any]:
    owner = full_name.split("/")[0]
    return {
        "full_name": full_name,
        "html_url": f"https://github.com/{full_name}",
        "default_branch": default_branch,
        "private": True,
        "owner": {"login": owner},
    }


def create_route(
    github: respx.MockRouter, path: str, full_name: str, *, default_branch: str = "main"
) -> respx.Route:
    return github.post(f"{API}{path}").mock(
        return_value=httpx.Response(201, json=repo_payload(full_name, default_branch=default_branch))
    )


def access_route(github: respx.MockRouter, full_name: str, status_code: int = 200) -> respx.Route:
    return github.get(f"{API}/repos/{full_name}").mock(
        return_value=httpx.Response(
            status_code,
            json=repo_payload(full_name) if status_code == 200 else {"message": "Not Found"},
        )
    )


def git_routes(
    github: respx.MockRouter,
    full_name: str,
    branch: str = "main",
    *,
    base_commit: str = "commit-base",
    base_tree: str = "tree-base",
    new_tree: str = "tree-template",
    new_commit: str = "commit-template",
) -> dict[str, respx.Route]:
    ref = github.get(f"{API}/repos/{full_name}/git/ref/heads/{branch}").mock(
        return_value=httpx.Response(200, json={"object": {"sha": base_commit}})
    )
    commit = github.get(f"{API}/repos/{full_name}/git/commits/{base_commit}").mock(
        return_value=httpx.Response(200, json={"sha": base_commit, "tree": {"sha": base_tree}})
    )
    tree = github.post(f"{API}/repos/{full_name}/git/trees").mock(
        return_value=httpx.Response(201, json={"sha": new_tree, "tree": []})
    )
    new = github.post(f"{API}/repos/{full_name}/git/commits").mock(
        return_value=httpx.Response(201, json={"sha": new_commit, "tree": {"sha": new_tree}})
    )
    patched = github.patch(f"{API}/repos/{full_name}/git/refs/heads/{branch}").mock(
        return_value=httpx.Response(200, json={"ref": f"refs/heads/{branch}"})
    )
    return {"ref": ref, "commit": commit, "tree": tree, "new_commit": new, "patch": patched}


def request(**overrides: Any) -> ProvisionRequest:
    values: dict[str, Any] = {
        "repo_name": "widgets",
        "project_name": "Widgets",
        "description": "Widgets project",
        "files": FILES,
        "project_defaults": TemplateProjectDefaults(
            default_branch="main", worktree_setup_command="npm ci", adr_dir="docs/decisions"
        ),
    }
    values.update(overrides)
    return ProvisionRequest(**values)


def provision(values: ProvisionRequest) -> ProvisionResult:
    user = current_user()
    return run_db(lambda session: repo_provisioning.provision_repository(session, user, values))


def project_count() -> int:
    async def work(session: AsyncSession) -> int:
        return len((await session.scalars(select(Project.id))).all())

    return run_db(work)


def project_state(project_id: uuid.UUID) -> tuple[list[KanbanBoard], list[PipelineStep], Project]:
    async def work(session: AsyncSession) -> tuple[list[KanbanBoard], list[PipelineStep], Project]:
        boards = list(await session.scalars(select(KanbanBoard).where(KanbanBoard.project_id == project_id)))
        steps = list(
            await session.scalars(
                select(PipelineStep).where(
                    PipelineStep.project_id == project_id, PipelineStep.board_id.is_(None)
                )
            )
        )
        project = await session.get(Project, project_id)
        assert project is not None
        return boards, steps, project

    return run_db(work)


def body_of(route: respx.Route) -> dict[str, Any]:
    payload: dict[str, Any] = json.loads(route.calls.last.request.content)
    return payload


def test_personal_owner_creates_private_repo_and_commits_files_atomically(
    client: TestClient, github: respx.MockRouter
) -> None:
    store_pat()
    authorize_app()
    created = create_route(github, "/user/repos", "admin/widgets")
    access = access_route(github, "admin/widgets")
    git = git_routes(github, "admin/widgets")

    result = provision(request(owner="ADMIN"))  # the login is matched case-insensitively

    payload = body_of(created)
    assert payload["private"] is True
    assert payload["auto_init"] is True
    assert "gitignore_template" not in payload
    assert created.calls.last.request.headers["authorization"] == f"Bearer {PAT}"

    tree_payload = body_of(git["tree"])
    paths = [entry["path"] for entry in tree_payload["tree"]]
    assert paths == sorted(FILES)  # one tree, every template file
    assert tree_payload["base_tree"] == "tree-base"  # keeps auto_init's .gitignore and LICENSE
    assert ".gitignore" not in paths and "LICENSE" not in paths
    readme = next(entry for entry in tree_payload["tree"] if entry["path"] == "README.md")
    assert readme["content"] == FILES["README.md"]  # replaces the initial README
    assert git["new_commit"].calls.call_count == 1  # one atomic commit for all files
    assert body_of(git["patch"]) == {"sha": "commit-template", "force": False}

    assert result.warnings == []
    assert result.repository.full_name == "admin/widgets"
    assert result.project.name == "Widgets"
    assert result.project.description == "Widgets project"
    assert result.project.repo_url == "https://github.com/admin/widgets"
    assert result.project.default_branch == "main"
    assert result.project.worktree_setup_command == "npm ci"
    assert result.project.adr_dir == "docs/decisions"

    boards, steps, _ = project_state(result.project.id)
    assert len(boards) == 1 and boards[0].is_default is True
    assert len(steps) == 3  # the three project-level default agents

    # The App saw the repository during provisioning: the access answer is already cached.
    assert access.calls.call_count == 1


def test_org_owner_uses_the_app_token(client: TestClient, github: respx.MockRouter) -> None:
    authorize_app()
    created = create_route(github, "/orgs/acme/repos", "acme/widgets")
    access_route(github, "acme/widgets")
    git = git_routes(github, "acme/widgets")

    result = provision(request(owner="acme"))

    assert body_of(created)["private"] is True
    assert body_of(created)["auto_init"] is True
    assert created.calls.last.request.headers["authorization"] == f"Bearer {APP_TOKEN}"
    assert git["tree"].calls.last.request.headers["authorization"] == f"Bearer {APP_TOKEN}"
    assert result.repository.owner == "acme"
    assert result.project.default_branch == "main"
    assert project_count() == 1


@pytest.mark.parametrize("visible", [True, False])
def test_existing_repository_returns_conflict_and_creates_no_project(
    client: TestClient, github: respx.MockRouter, visible: bool
) -> None:
    store_pat()
    github.post(f"{API}/user/repos").mock(
        return_value=httpx.Response(
            422,
            json={
                "message": "Repository creation failed.",
                "errors": [
                    {"resource": "Repository", "field": "name", "code": "custom", "message": "name already exists"}
                ],
            },
        )
    )
    access_route(github, "admin/widgets", status_code=200 if visible else 404)

    with pytest.raises(RepoAlreadyExistsError) as raised:
        provision(request(owner=None))

    error = raised.value
    assert error.status_code == 409
    assert error.code == "repo_already_exists"
    if visible:
        assert error.extra["existing_repo"]["full_name"] == "admin/widgets"
    else:
        assert "existing_repo" not in error.extra
    assert project_count() == 0


def test_org_permission_error_on_creation_is_reported(client: TestClient, github: respx.MockRouter) -> None:
    authorize_app()
    github.post(f"{API}/orgs/acme/repos").mock(return_value=httpx.Response(403, json={"message": "Forbidden"}))

    with pytest.raises(GitHubAppPermissionError) as raised:
        provision(request(owner="acme"))

    assert raised.value.status_code == 403
    assert raised.value.code == "github_app_permission_missing"
    assert raised.value.extra["install_url"] == INSTALL_URL
    assert project_count() == 0


@pytest.mark.parametrize("delete_status", [200, 204, 404])
def test_org_permission_error_while_committing_removes_the_created_repository(
    client: TestClient, github: respx.MockRouter, delete_status: int
) -> None:
    authorize_app()
    create_route(github, "/orgs/acme/repos", "acme/widgets")
    git = git_routes(github, "acme/widgets")
    git["tree"].mock(return_value=httpx.Response(403, json={"message": "Forbidden"}))
    # 200/204 removed the repository; 404 means it was already gone. All three are success (#338).
    deleted = github.delete(f"{API}/repos/acme/widgets").mock(
        return_value=httpx.Response(delete_status, json={})
    )

    with pytest.raises(GitHubAppPermissionError) as raised:
        provision(request(owner="acme"))

    assert raised.value.code == "github_app_permission_missing"
    assert deleted.calls.call_count == 1
    assert deleted.calls.last.request.headers["authorization"] == f"Bearer {APP_TOKEN}"
    assert project_count() == 0


def test_persistence_failure_removes_the_created_repository(
    client: TestClient, github: respx.MockRouter, monkeypatch: pytest.MonkeyPatch
) -> None:
    store_pat()
    create_route(github, "/user/repos", "admin/widgets")
    git_routes(github, "admin/widgets")
    deleted = github.delete(f"{API}/repos/admin/widgets").mock(return_value=httpx.Response(204))
    # Fails at the end of the real create_project, after the project, board and default agents were written.
    fail_project_creation(monkeypatch)

    with pytest.raises(RuntimeError):
        provision(request(owner=None))

    assert deleted.calls.call_count == 1
    assert deleted.calls.last.request.headers["authorization"] == f"Bearer {PAT}"
    # Rollback undid the real creation path, not a stand-in row.
    assert provisioning_leftovers() == (0, 0, 0, 0)


def test_personal_cleanup_forbidden_keeps_the_original_error(
    client: TestClient, github: respx.MockRouter, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """A stored Classic token without `delete_repo` cannot compensate: the orphan remains, logged (#338)."""
    store_pat()
    create_route(github, "/user/repos", "admin/widgets")
    git_routes(github, "admin/widgets")
    deleted = github.delete(f"{API}/repos/admin/widgets").mock(
        return_value=httpx.Response(403, json={"message": "Forbidden"})
    )
    fail_project_creation(monkeypatch)

    with caplog.at_level("WARNING"):
        with pytest.raises(RuntimeError):
            provision(request(owner=None))

    assert deleted.calls.call_count == 1
    assert deleted.calls.last.request.headers["authorization"] == f"Bearer {PAT}"
    assert "Could not delete the orphan repository admin/widgets" in caplog.text
    assert provisioning_leftovers() == (0, 0, 0, 0)


def test_failed_cleanup_keeps_the_original_error(
    client: TestClient, github: respx.MockRouter
) -> None:
    authorize_app()
    create_route(github, "/orgs/acme/repos", "acme/widgets")
    git = git_routes(github, "acme/widgets")
    git["tree"].mock(return_value=httpx.Response(403, json={"message": "Forbidden"}))
    github.delete(f"{API}/repos/acme/widgets").mock(return_value=httpx.Response(500))

    with pytest.raises(GitHubAppPermissionError) as raised:
        provision(request(owner="acme"))

    # The cleanup is best effort: GitHub refusing the deletion never replaces the original failure.
    assert raised.value.code == "github_app_permission_missing"
    assert project_count() == 0


def test_commit_failure_keeps_the_project_and_returns_a_warning(
    client: TestClient, github: respx.MockRouter
) -> None:
    store_pat()
    create_route(github, "/user/repos", "admin/widgets")
    git = git_routes(github, "admin/widgets")
    git["tree"].mock(return_value=httpx.Response(500, json={"message": "Server Error"}))

    result = provision(request(owner=None))

    assert [warning.code for warning in result.warnings] == ["template_files_commit_failed"]
    assert result.project.repo_url == "https://github.com/admin/widgets"
    assert project_count() == 1


def test_rename_failure_keeps_the_created_branch_and_returns_a_warning(
    client: TestClient, github: respx.MockRouter
) -> None:
    store_pat()
    create_route(github, "/user/repos", "admin/widgets")  # still on main
    github.post(f"{API}/repos/admin/widgets/branches/main/rename").mock(
        return_value=httpx.Response(500, json={"message": "Server Error"})
    )
    git = git_routes(github, "admin/widgets", branch="main")

    result = provision(
        request(
            owner=None,
            project_defaults=TemplateProjectDefaults(
                default_branch="trunk", worktree_setup_command=None, adr_dir="docs/adr"
            ),
        )
    )

    assert [warning.code for warning in result.warnings] == ["branch_rename_failed"]
    assert result.project.default_branch == "main"
    assert result.repository.default_branch == "main"
    assert git["new_commit"].calls.call_count == 1


def test_successful_rename_commits_on_the_new_branch(client: TestClient, github: respx.MockRouter) -> None:
    store_pat()
    create_route(github, "/user/repos", "admin/widgets")
    renamed = github.post(f"{API}/repos/admin/widgets/branches/main/rename").mock(
        return_value=httpx.Response(200, json={"name": "trunk"})
    )
    git = git_routes(github, "admin/widgets", branch="trunk")

    result = provision(
        request(
            owner=None,
            project_defaults=TemplateProjectDefaults(
                default_branch="trunk", worktree_setup_command=None, adr_dir="docs/adr"
            ),
        )
    )

    assert body_of(renamed) == {"new_name": "trunk"}
    assert result.project.default_branch == "trunk"
    assert git["new_commit"].calls.call_count == 1
    assert result.warnings == []


def test_pat_repository_invisible_to_the_app_warns_with_the_install_url(
    client: TestClient, github: respx.MockRouter
) -> None:
    store_pat()
    authorize_app()
    create_route(github, "/user/repos", "admin/widgets")
    access_route(github, "admin/widgets", status_code=404)

    result = provision(request(owner=None, files={}))

    warning = next(w for w in result.warnings if w.code == "github_app_access_missing")
    assert warning.install_url == INSTALL_URL
    assert warning.as_dict()["install_url"] == INSTALL_URL
    assert result.project.repo_url == "https://github.com/admin/widgets"
    assert project_count() == 1


def test_personal_owner_without_a_pat_is_refused(client: TestClient, github: respx.MockRouter) -> None:
    with pytest.raises(GitHubPatRequiredError) as raised:
        provision(request(owner=None))

    assert raised.value.code == "github_pat_required"
    assert project_count() == 0
