"""Repository provisioning from a template (RF-06 to RF-09, D4, D10, D11, D18, D20, D22).

GitHub is mocked with respx: these tests assert the REST calls, the atomic Git Data commit, the project
registration and every partial-failure warning. The offline simulator flow lives in
`test_repo_provisioning_mock.py`.
"""

from __future__ import annotations

import json
import logging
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
from app.models import ProjectRepository, KanbanBoard, PipelineStep, Project, UserGitHubPat
from app.models.mixins import utcnow
from app.schemas.repo_template import TemplateProjectDefaults
from app.services import github_auth, projects, repo_access, repo_provisioning
from app.services.errors import (
    GitHubAppPermissionError,
    GitHubPatPermissionError,
    GitHubPatRequiredError,
    GitHubUnavailableError,
    ProvisioningFailedError,
    RepoAlreadyExistsError,
    ValidationFailed,
)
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


def repo_payload(
    full_name: str,
    *,
    default_branch: str = "main",
    created_at: str | None = None,
    omit_created_at: bool = False,
) -> dict[str, Any]:
    owner = full_name.split("/")[0]
    payload: dict[str, Any] = {
        "full_name": full_name,
        "html_url": f"https://github.com/{full_name}",
        "default_branch": default_branch,
        "private": True,
        "owner": {"login": owner},
    }
    if not omit_created_at:
        # A freshly created repository by default: the lost-creation probe only deletes what it can date.
        payload["created_at"] = created_at or utcnow().isoformat()
    return payload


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


def repository_of(project_id: uuid.UUID) -> ProjectRepository:
    async def work(session: AsyncSession) -> ProjectRepository:
        link = await session.scalar(
            select(ProjectRepository).where(
                ProjectRepository.project_id == project_id, ProjectRepository.unlinked_at.is_(None)
            )
        )
        assert link is not None
        return link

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
    assert result.registered.name == "Widgets"
    assert result.registered.description == "Widgets project"
    link = repository_of(result.registered.id)
    assert link.repo_url == "https://github.com/admin/widgets"
    assert link.default_branch == "main"
    assert link.worktree_setup_command == "npm ci"
    assert link.adr_dir == "docs/decisions"

    boards, steps, _ = project_state(result.registered.id)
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
    assert repository_of(result.registered.id).default_branch == "main"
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
        # A datetime would make the JSONResponse fail; the error payload must stay serializable (R1).
        assert isinstance(error.extra["existing_repo"]["created_at"], str)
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
    """A stored Classic token without `delete_repo` cannot compensate: the orphan reaches the caller (#338)."""
    store_pat()
    create_route(github, "/user/repos", "admin/widgets")
    git_routes(github, "admin/widgets")
    deleted = github.delete(f"{API}/repos/admin/widgets").mock(
        return_value=httpx.Response(403, json={"message": "Forbidden"})
    )
    fail_project_creation(monkeypatch)

    with caplog.at_level("WARNING"):
        with pytest.raises(ProvisioningFailedError) as raised:
            provision(request(owner=None))

    # The non-domain database failure is wrapped, but the leftover repository is not hidden (R3).
    assert isinstance(raised.value.__cause__, RuntimeError)
    leftover = raised.value.extra["repository_leftover"]
    assert leftover["code"] == "repository_leftover"
    assert "admin/widgets" in leftover["detail"]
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
    deleted = github.delete(f"{API}/repos/acme/widgets").mock(return_value=httpx.Response(500))

    with pytest.raises(GitHubAppPermissionError) as raised:
        provision(request(owner="acme"))

    # The cleanup is best effort: GitHub refusing the deletion never replaces the original failure.
    assert raised.value.code == "github_app_permission_missing"
    assert deleted.called  # the repository created before the fatal failure is not left orphan
    assert deleted.calls.last.request.headers["authorization"] == f"Bearer {APP_TOKEN}"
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
    assert repository_of(result.registered.id).repo_url == "https://github.com/admin/widgets"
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
    assert repository_of(result.registered.id).default_branch == "main"
    assert result.repository.default_branch == "main"
    assert git["new_commit"].calls.call_count == 1


@pytest.mark.parametrize(
    ("status", "body"),
    [(403, {"message": "Forbidden"}), (422, {"message": "Validation Failed"})],
    ids=["pat-permission", "invalid-branch"],
)
def test_rename_refusal_is_a_warning_and_never_deletes_the_repository(
    client: TestClient, github: respx.MockRouter, status: int, body: dict[str, str]
) -> None:
    """The new PAT-permission (403) and 422 mappings must not make the rename fatal (D15)."""
    store_pat()
    create_route(github, "/user/repos", "admin/widgets")
    github.post(f"{API}/repos/admin/widgets/branches/main/rename").mock(
        return_value=httpx.Response(status, json=body)
    )
    deleted = github.delete(f"{API}/repos/admin/widgets").mock(return_value=httpx.Response(204))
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
    assert repository_of(result.registered.id).default_branch == "main"
    assert not deleted.called  # a rename failure is reported, never destructive
    assert project_count() == 1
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
    assert repository_of(result.registered.id).default_branch == "trunk"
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
    assert repository_of(result.registered.id).repo_url == "https://github.com/admin/widgets"
    assert project_count() == 1


def test_personal_owner_without_a_pat_is_refused(client: TestClient, github: respx.MockRouter) -> None:
    with pytest.raises(GitHubPatRequiredError) as raised:
        provision(request(owner=None))

    assert raised.value.code == "github_pat_required"
    assert project_count() == 0


# ---------- local validation before any GitHub call (D11) ----------


@pytest.mark.parametrize(
    ("overrides", "loc"),
    [
        ({"project_name": "   "}, ["project_name"]),
        ({"project_name": "x" * 201}, ["project_name"]),
        ({"repo_name": "bad name"}, ["repo_name"]),
        ({"repo_name": "x" * 101}, ["repo_name"]),
        ({"owner": "not an owner!"}, ["owner"]),
    ],
    ids=["blank-project-name", "long-project-name", "invalid-repo-name", "long-repo-name", "invalid-owner"],
)
def test_invalid_request_is_rejected_before_github(
    client: TestClient,
    github: respx.MockRouter,
    overrides: dict[str, Any],
    loc: list[str],
) -> None:
    with pytest.raises(ValidationFailed) as raised:
        provision(request(**overrides))

    assert raised.value.status_code == 422
    assert any(error["loc"] == loc for error in raised.value.extra["errors"])
    assert not github.calls  # no repository was created for an invalid request
    assert project_count() == 0


def test_invalid_default_branch_is_rejected_before_github(
    client: TestClient, github: respx.MockRouter
) -> None:
    """The service is callable directly, so it validates the branch even when the schema was bypassed."""
    defaults = TemplateProjectDefaults.model_construct(default_branch="bad branch")

    with pytest.raises(ValidationFailed) as raised:
        provision(request(owner=None, project_defaults=defaults))

    assert raised.value.status_code == 422
    assert any(error["loc"] == ["project_defaults", "default_branch"] for error in raised.value.extra["errors"])
    assert not github.calls
    assert project_count() == 0


def test_request_is_normalized_before_the_remote_calls(client: TestClient, github: respx.MockRouter) -> None:
    store_pat()
    created = create_route(github, "/user/repos", "admin/widgets")
    access_route(github, "admin/widgets")
    git_routes(github, "admin/widgets")

    result = provision(request(repo_name=" widgets ", project_name="  Widgets  ", owner=" ADMIN "))

    assert body_of(created)["name"] == "widgets"
    assert result.repository.full_name == "admin/widgets"
    assert result.registered.name == "Widgets"


# ---------- rollback of a provisioning that failed (D12, D16) ----------


def test_failed_project_registration_deletes_the_remote_repository(
    client: TestClient, github: respx.MockRouter, monkeypatch: pytest.MonkeyPatch
) -> None:
    store_pat()
    create_route(github, "/user/repos", "admin/widgets")
    git_routes(github, "admin/widgets")
    deleted = github.delete(f"{API}/repos/admin/widgets").mock(return_value=httpx.Response(204))

    async def failing_create(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("database unavailable")

    monkeypatch.setattr(projects, "create_project", failing_create)

    with pytest.raises(RuntimeError):
        provision(request(owner=None))

    assert deleted.called
    assert deleted.calls.last.request.headers["authorization"] == f"Bearer {PAT}"
    assert project_count() == 0


def test_rollback_delete_404_is_not_reported_as_a_leftover(
    client: TestClient, github: respx.MockRouter, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A repository already removed by a concurrent attempt is not a leftover: the 404 DELETE succeeds (S1)."""
    store_pat()
    create_route(github, "/user/repos", "admin/widgets")
    deleted = github.delete(f"{API}/repos/admin/widgets").mock(
        return_value=httpx.Response(404, json={"message": "Not Found"})
    )

    async def failing_create(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("database unavailable")

    monkeypatch.setattr(projects, "create_project", failing_create)

    with pytest.raises(RuntimeError) as raised:
        provision(request(owner=None, files={}))

    assert deleted.called
    # The original error stays unwrapped: `_note_leftover` had no warning to attach (R3, S1).
    assert not isinstance(raised.value, ProvisioningFailedError)
    assert project_count() == 0


def test_validation_failure_while_committing_deletes_the_remote_repository(
    client: TestClient, github: respx.MockRouter
) -> None:
    store_pat()
    create_route(github, "/user/repos", "admin/widgets")
    git = git_routes(github, "admin/widgets")
    git["tree"].mock(return_value=httpx.Response(422, json={"message": "Validation Failed"}))
    deleted = github.delete(f"{API}/repos/admin/widgets").mock(return_value=httpx.Response(204))

    with pytest.raises(ValidationFailed):
        provision(request(owner=None))

    assert deleted.called
    assert project_count() == 0


def test_rollback_keeps_the_repository_when_the_project_was_saved(
    client: TestClient, github: respx.MockRouter, monkeypatch: pytest.MonkeyPatch
) -> None:
    store_pat()
    create_route(github, "/user/repos", "admin/widgets")
    deleted = github.delete(f"{API}/repos/admin/widgets").mock(return_value=httpx.Response(204))

    async def saved_then_raised(session: AsyncSession, data: Any, **kwargs: Any) -> Any:
        project = Project(name=data.name, description=data.description)
        session.add(project)
        await session.flush()
        item = data.repositories[0]
        slug = item.repo_url.removeprefix("https://github.com/").removesuffix(".git")
        session.add(
            ProjectRepository(
                project_id=project.id,
                repo_url=item.repo_url,
                repo_slug=slug,
                default_branch=item.default_branch,
                position=0,
            )
        )
        await session.commit()
        raise RuntimeError("after the commit")

    monkeypatch.setattr(projects, "create_project", saved_then_raised)

    with pytest.raises(RuntimeError):
        provision(request(owner=None, files={}))

    assert not deleted.called  # the project is saved: deleting would orphan it
    assert project_count() == 1


def test_access_check_failure_after_registration_keeps_the_repository(
    client: TestClient, github: respx.MockRouter, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The rollback boundary ends at create_project; check_access is outside it (D16)."""
    store_pat()
    create_route(github, "/user/repos", "admin/widgets")
    deleted = github.delete(f"{API}/repos/admin/widgets").mock(return_value=httpx.Response(204))

    async def broken_check(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("access check broke")

    monkeypatch.setattr(repo_access, "check_access", broken_check)

    with pytest.raises(RuntimeError):
        provision(request(owner=None, files={}))

    assert not deleted.called
    assert project_count() == 1


# ---------- lost answer on the creation POST (D12) ----------


@pytest.mark.parametrize(
    ("owner", "create_path", "full_name", "token"),
    [
        (None, "/user/repos", "admin/widgets", PAT),
        ("acme", "/orgs/acme/repos", "acme/widgets", APP_TOKEN),
    ],
    ids=["personal", "organization"],
)
def test_lost_creation_answer_deletes_the_repository_github_may_have_created(
    client: TestClient,
    github: respx.MockRouter,
    owner: str | None,
    create_path: str,
    full_name: str,
    token: str,
) -> None:
    """A timeout on the creation POST can hide a repository GitHub created: it must not become an orphan."""
    if owner is None:
        store_pat()
    else:
        authorize_app()
    github.post(f"{API}{create_path}").mock(side_effect=httpx.ReadTimeout("timed out"))
    github.get(f"{API}/repos/{full_name}").mock(return_value=httpx.Response(200, json=repo_payload(full_name)))
    deleted = github.delete(f"{API}/repos/{full_name}").mock(return_value=httpx.Response(204))

    with pytest.raises(GitHubUnavailableError):
        provision(request(owner=owner))

    assert deleted.called
    assert deleted.calls.last.request.headers["authorization"] == f"Bearer {token}"
    assert project_count() == 0


def test_lost_creation_answer_without_a_repository_does_not_delete(
    client: TestClient, github: respx.MockRouter
) -> None:
    store_pat()
    github.post(f"{API}/user/repos").mock(side_effect=httpx.ReadTimeout("timed out"))
    github.get(f"{API}/repos/admin/widgets").mock(return_value=httpx.Response(404, json={"message": "Not Found"}))
    deleted = github.delete(f"{API}/repos/admin/widgets").mock(return_value=httpx.Response(204))

    with pytest.raises(GitHubUnavailableError):
        provision(request(owner=None))

    assert not deleted.called
    assert project_count() == 0


def test_lost_creation_probe_keeps_a_repository_older_than_the_attempt(
    client: TestClient, github: respx.MockRouter
) -> None:
    """A lost answer may hide a duplicate-name 422: the repository found is not necessarily ours (N1)."""
    store_pat()
    github.post(f"{API}/user/repos").mock(side_effect=httpx.ReadTimeout("timed out"))
    older = (utcnow() - timedelta(hours=1)).isoformat()
    github.get(f"{API}/repos/admin/widgets").mock(
        return_value=httpx.Response(200, json=repo_payload("admin/widgets", created_at=older))
    )
    deleted = github.delete(f"{API}/repos/admin/widgets").mock(return_value=httpx.Response(204))

    with pytest.raises(GitHubUnavailableError):
        provision(request(owner=None))

    assert not deleted.called  # a repository created before this attempt must never be destroyed
    assert project_count() == 0


def test_lost_creation_probe_keeps_a_repository_a_saved_project_points_at(
    client: TestClient, github: respx.MockRouter
) -> None:
    """Without GitHub's created_at the saved-project guard decides: never delete what a Project uses (N1)."""

    def save_project() -> None:
        async def work(session: AsyncSession) -> None:
            project = Project(name="Widgets")
            session.add(project)
            await session.flush()
            session.add(
                ProjectRepository(
                    project_id=project.id,
                    repo_url="https://github.com/admin/widgets",
                    repo_slug="admin/widgets",
                    default_branch="main",
                    position=0,
                )
            )
            await session.commit()

        run_db(work)

    store_pat()
    save_project()
    github.post(f"{API}/user/repos").mock(side_effect=httpx.ReadTimeout("timed out"))
    github.get(f"{API}/repos/admin/widgets").mock(
        return_value=httpx.Response(200, json=repo_payload("admin/widgets", omit_created_at=True))
    )
    deleted = github.delete(f"{API}/repos/admin/widgets").mock(return_value=httpx.Response(204))

    with pytest.raises(GitHubUnavailableError):
        provision(request(owner=None))

    assert not deleted.called
    assert project_count() == 1


def test_lost_creation_probe_keeps_a_recent_repository_a_saved_project_points_at(
    client: TestClient, github: respx.MockRouter
) -> None:
    """A recent `created_at` is evidence, not permission: a saved Project must still win (N1, R2).

    A concurrent attempt can create a repository and commit its project inside the clock-skew window;
    this request's probe then sees a repository that is recent but is not its own to delete.
    """

    def save_project() -> None:
        async def work(session: AsyncSession) -> None:
            project = Project(name="Widgets")
            session.add(project)
            await session.flush()
            session.add(
                ProjectRepository(
                    project_id=project.id,
                    repo_url="https://github.com/admin/widgets",
                    repo_slug="admin/widgets",
                    default_branch="main",
                    position=0,
                )
            )
            await session.commit()

        run_db(work)

    store_pat()
    save_project()
    github.post(f"{API}/user/repos").mock(side_effect=httpx.ReadTimeout("timed out"))
    github.get(f"{API}/repos/admin/widgets").mock(
        return_value=httpx.Response(200, json=repo_payload("admin/widgets"))  # created_at is now
    )
    deleted = github.delete(f"{API}/repos/admin/widgets").mock(return_value=httpx.Response(204))

    with pytest.raises(GitHubUnavailableError):
        provision(request(owner=None))

    assert not deleted.called
    assert project_count() == 1


def test_failed_cleanup_after_a_lost_creation_keeps_the_original_error(
    client: TestClient, github: respx.MockRouter
) -> None:
    store_pat()
    github.post(f"{API}/user/repos").mock(side_effect=httpx.ReadTimeout("timed out"))
    github.get(f"{API}/repos/admin/widgets").mock(
        return_value=httpx.Response(200, json=repo_payload("admin/widgets"))
    )
    deleted = github.delete(f"{API}/repos/admin/widgets").mock(
        return_value=httpx.Response(500, json={"message": "Server Error"})
    )

    with pytest.raises(GitHubUnavailableError) as raised:  # the cleanup failure does not replace the error
        provision(request(owner=None))

    assert deleted.called
    assert raised.value.extra["repository_leftover"]["code"] == "repository_leftover"
    assert "admin/widgets" in raised.value.extra["repository_leftover"]["detail"]
    assert project_count() == 0


# ---------- best-effort rollback failures (D12) ----------


@pytest.mark.parametrize(
    ("status", "body"),
    [(403, {"message": "Forbidden"}), (500, {"message": "Server Error"})],
    ids=["forbidden", "server-error"],
)
def test_failed_rollback_delete_does_not_hide_the_original_error(
    client: TestClient,
    github: respx.MockRouter,
    monkeypatch: pytest.MonkeyPatch,
    status: int,
    body: dict[str, str],
) -> None:
    store_pat()
    create_route(github, "/user/repos", "admin/widgets")
    git_routes(github, "admin/widgets")
    deleted = github.delete(f"{API}/repos/admin/widgets").mock(return_value=httpx.Response(status, json=body))

    async def failing_create(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("database unavailable")

    monkeypatch.setattr(projects, "create_project", failing_create)

    # A non-domain failure would become an opaque 500: it is wrapped so the orphan reaches the caller (R3).
    with pytest.raises(ProvisioningFailedError) as raised:
        provision(request(owner=None))

    error = raised.value
    assert error.code == "provisioning_failed"
    assert isinstance(error.__cause__, RuntimeError)
    assert "admin/widgets" in error.extra["repository_leftover"]["detail"]
    assert deleted.called
    assert project_count() == 0


def test_classic_token_without_delete_repo_reports_the_leftover_repository(
    client: TestClient, github: respx.MockRouter, caplog: pytest.LogCaptureFixture
) -> None:
    """A classic PAT with only 'repo' cannot delete: the orphan reaches the caller, not only the log (N2)."""
    store_pat()  # a classic token with scopes == "repo", without delete_repo
    create_route(github, "/user/repos", "admin/widgets")
    git = git_routes(github, "admin/widgets")
    git["tree"].mock(return_value=httpx.Response(422, json={"message": "Validation Failed"}))
    github.delete(f"{API}/repos/admin/widgets").mock(
        return_value=httpx.Response(403, json={"message": "Forbidden"})
    )

    with caplog.at_level(logging.WARNING):
        with pytest.raises(ValidationFailed) as raised:
            provision(request(owner=None))

    leftover = raised.value.extra["repository_leftover"]
    assert leftover["code"] == "repository_leftover"
    assert "admin/widgets" in leftover["detail"]
    assert "delete_repo" in leftover["detail"]
    assert any("Could not delete the orphan repository admin/widgets" in message for message in caplog.messages)
    assert project_count() == 0


def test_failed_save_check_keeps_the_repository(
    client: TestClient, github: respx.MockRouter, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Without a trustworthy answer about the saved project, deleting could orphan a project (D12)."""
    store_pat()
    create_route(github, "/user/repos", "admin/widgets")
    deleted = github.delete(f"{API}/repos/admin/widgets").mock(return_value=httpx.Response(204))

    async def failing_check(*args: Any, **kwargs: Any) -> bool:
        raise RuntimeError("database unavailable")

    async def failing_create(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("original failure")

    monkeypatch.setattr(repo_provisioning, "_project_is_saved", failing_check)
    monkeypatch.setattr(projects, "create_project", failing_create)

    with pytest.raises(RuntimeError, match="original failure"):
        provision(request(owner=None, files={}))

    assert not deleted.called


def _seed_existing_project() -> uuid.UUID:
    from app.schemas.project import ProjectCreate, ProjectRepositoryCreate

    async def create(session: AsyncSession) -> uuid.UUID:
        project = await projects.create_project(
            session,
            ProjectCreate(
                name="Existing Platform",
                description="Preserved description",
                repositories=[ProjectRepositoryCreate(repo_url="https://github.com/acme/core", alias="core")],
            ),
        )
        return project.id

    return run_db(create)


def _link_register(project_id: uuid.UUID, *, alias: str | None = None, defaults: TemplateProjectDefaults | None = None):
    from app.schemas.project import ProjectRepositoryCreate
    from app.services import project_repositories

    resolved_defaults = defaults or TemplateProjectDefaults()

    async def register(session: AsyncSession, repository: Any) -> ProjectRepository:
        project = await projects.get_project(session, project_id)
        return await project_repositories.add_repository(
            session,
            project,
            ProjectRepositoryCreate(
                repo_url=repository.html_url,
                alias=alias,
                default_branch=repository.default_branch,
                worktree_setup_command=resolved_defaults.worktree_setup_command,
                adr_dir=resolved_defaults.adr_dir,
            ),
        )

    return register


def _active_links_for(project_id: uuid.UUID) -> list[tuple[str, str | None, str, str | None, str]]:
    async def load(session: AsyncSession) -> list[tuple[str, str | None, str, str | None, str]]:
        rows = (
            await session.scalars(
                select(ProjectRepository)
                .where(ProjectRepository.project_id == project_id, ProjectRepository.unlinked_at.is_(None))
                .order_by(ProjectRepository.position)
            )
        ).all()
        return [(r.repo_url, r.alias, r.default_branch, r.worktree_setup_command, r.adr_dir) for r in rows]

    return run_db(load)


def test_provision_for_existing_project_keeps_existing_links_and_applies_defaults(
    client: TestClient, github: respx.MockRouter
) -> None:
    pid = _seed_existing_project()
    store_pat()
    authorize_app()
    create_route(github, "/user/repos", "admin/billing", default_branch="main")
    git_routes(github, "admin/billing", branch="trunk")
    github.post(f"{API}/repos/admin/billing/branches/main/rename").mock(
        return_value=httpx.Response(201, json={"name": "trunk"})
    )
    access_route(github, "admin/billing")

    defaults = TemplateProjectDefaults(
        default_branch="trunk",
        worktree_setup_command="uv sync",
        adr_dir="docs/decisions",
    )

    user = current_user()

    async def work(session: AsyncSession) -> ProvisionResult[ProjectRepository]:
        return await repo_provisioning.provision_repository(
            session,
            user,
            ProvisionRequest(
                repo_name="billing",
                project_name=None,
                owner=None,
                files=FILES,
                project_defaults=defaults,
            ),
            register=_link_register(pid, alias="billing", defaults=defaults),
        )

    result = run_db(work)
    assert result.registered.alias == "billing"
    assert result.warnings == []
    assert _active_links_for(pid) == [
        ("https://github.com/acme/core", "core", "main", None, "docs/adr"),
        ("https://github.com/admin/billing", "billing", "trunk", "uv sync", "docs/decisions"),
    ]


@pytest.mark.parametrize("failure", ["duplicate_alias", "runtime_error"])
def test_failed_link_registration_deletes_the_remote_repository(
    client: TestClient, github: respx.MockRouter, failure: str
) -> None:
    from app.services.errors import DuplicateAliasError

    pid = _seed_existing_project()
    store_pat()
    create_route(github, "/user/repos", "admin/billing")
    deleted = github.delete(f"{API}/repos/admin/billing").mock(return_value=httpx.Response(204))

    async def failing_register(session: AsyncSession, repository: Any) -> ProjectRepository:
        if failure == "duplicate_alias":
            return await _link_register(pid, alias="core")(session, repository)
        raise RuntimeError("link insert failed")

    user = current_user()

    async def work(session: AsyncSession) -> ProvisionResult[ProjectRepository]:
        return await repo_provisioning.provision_repository(
            session,
            user,
            ProvisionRequest(repo_name="billing", project_name=None, owner=None, files={}),
            register=failing_register,
        )

    expected_exc = DuplicateAliasError if failure == "duplicate_alias" else RuntimeError
    with pytest.raises(expected_exc):
        run_db(work)

    assert deleted.calls.call_count == 1
    assert _active_links_for(pid) == [
        ("https://github.com/acme/core", "core", "main", None, "docs/adr"),
    ]


def test_failed_link_registration_with_delete_403_reports_leftover_and_keeps_project_intact(
    client: TestClient, github: respx.MockRouter
) -> None:
    pid = _seed_existing_project()
    store_pat()
    create_route(github, "/user/repos", "admin/billing")
    github.delete(f"{API}/repos/admin/billing").mock(
        return_value=httpx.Response(403, json={"message": "Forbidden"})
    )

    async def failing_register(session: AsyncSession, repository: Any) -> ProjectRepository:
        raise RuntimeError("db failure")

    user = current_user()

    async def work(session: AsyncSession) -> ProvisionResult[ProjectRepository]:
        return await repo_provisioning.provision_repository(
            session,
            user,
            ProvisionRequest(repo_name="billing", project_name=None, owner=None, files={}),
            register=failing_register,
        )

    with pytest.raises(ProvisioningFailedError) as raised:
        run_db(work)

    leftover = raised.value.extra["repository_leftover"]
    assert leftover["code"] == "repository_leftover"
    assert "admin/billing" in leftover["detail"]
    assert _active_links_for(pid) == [
        ("https://github.com/acme/core", "core", "main", None, "docs/adr"),
    ]


def test_nonfatal_warnings_still_link_repository_to_existing_project(
    client: TestClient, github: respx.MockRouter
) -> None:
    pid = _seed_existing_project()
    store_pat()
    authorize_app()
    create_route(github, "/user/repos", "admin/billing", default_branch="main")
    github.post(f"{API}/repos/admin/billing/branches/main/rename").mock(
        return_value=httpx.Response(502, json={"message": "Bad Gateway"})
    )
    github.get(f"{API}/repos/admin/billing/git/ref/heads/main").mock(
        return_value=httpx.Response(502, json={"message": "Bad Gateway"})
    )
    github.get(f"{API}/repos/admin/billing").mock(return_value=httpx.Response(404))

    defaults = TemplateProjectDefaults(default_branch="trunk")

    user = current_user()

    async def work(session: AsyncSession) -> ProvisionResult[ProjectRepository]:
        return await repo_provisioning.provision_repository(
            session,
            user,
            ProvisionRequest(
                repo_name="billing",
                project_name=None,
                owner=None,
                files=FILES,
                project_defaults=defaults,
            ),
            register=_link_register(pid, alias="billing", defaults=defaults),
        )

    result = run_db(work)
    assert [w.code for w in result.warnings] == [
        "branch_rename_failed",
        "template_files_commit_failed",
        "github_app_access_missing",
    ]
    assert len(_active_links_for(pid)) == 2
    assert result.registered.repo_url == "https://github.com/admin/billing"
