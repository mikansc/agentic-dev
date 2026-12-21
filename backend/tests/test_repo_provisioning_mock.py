"""The whole provisioning flow against the in-process GitHub simulator (feature 036, RNF-04, D8).

No respx and no network: `GitHubClient` talks to the mock app through an ASGI transport while the OAuth
authorization and the personal token stay in the test database.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import crypto
from app.core.config import get_settings
from app.core.current_user import CurrentUser
from app.models import Project, ProjectRepository, UserGitHubPat
from app.models.mixins import utcnow
from app.schemas.repo_template import TemplateProjectDefaults
from app.services import github_auth, projects, repo_provisioning
from app.services.errors import GitHubAppPermissionError
from app.services.github_client import GitHubClient, GitHubTokens
from app.services.mock_github import _repo_git, _created_repos, reset_mock_state
from app.services.repo_provisioning import ProvisionRequest, ProvisionResult
from tests.conftest import get_user, run_db

pytestmark = pytest.mark.real_github

PAT = "ghp_offlineProvisioning123"
APP_TOKEN = "ghu_mock_offline"
FILES = {
    "README.md": "# Offline\n\nTemplate README\n",
    "AGENTS.md": "# Guidelines\n",
    ".agents/rules/rtk.md": "# RTK\n",
}


@pytest.fixture
def mock_github_enabled() -> Iterator[None]:
    """Turns the simulator on for the duration of one test and clears its in-memory state."""
    settings = get_settings()
    original = settings.mock_github
    reset_mock_state()
    settings.mock_github = True
    try:
        yield
    finally:
        settings.mock_github = original
        reset_mock_state()


def current_user() -> CurrentUser:
    return CurrentUser.from_user(get_user(), auth_method="session")


def store_pat(token: str = PAT) -> uuid.UUID:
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
            GitHubTokens(token, now + timedelta(hours=8), "ghr_offline", now + timedelta(days=180)),
        )

    run_db(work)
    return user.id


def request(owner: str | None, **overrides: Any) -> ProvisionRequest:
    values: dict[str, Any] = {
        "repo_name": "widgets",
        "project_name": "Widgets",
        "owner": owner,
        "description": "Offline project",
        "files": FILES,
        "project_defaults": TemplateProjectDefaults(
            default_branch="main", worktree_setup_command="npm ci", adr_dir="docs/adr"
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


def repository_of(project_id: Any) -> ProjectRepository:
    async def work(session: AsyncSession) -> ProjectRepository:
        link = await session.scalar(
            select(ProjectRepository).where(
                ProjectRepository.project_id == project_id, ProjectRepository.unlinked_at.is_(None)
            )
        )
        assert link is not None
        return link

    return run_db(work)


def commit_paths(full_name: str) -> list[str]:
    state = _repo_git[full_name.lower()]
    entries = state["trees"][state["tree_sha"]]
    return sorted(entry["path"] for entry in entries)


@pytest.mark.parametrize("owner", [None, "mock-org"])
def test_offline_provisioning_commits_the_template_and_creates_the_project(
    client: TestClient, mock_github_enabled: None, owner: str | None
) -> None:
    store_pat()
    authorize_app()

    result = provision(request(owner))

    full_name = result.repository.full_name
    assert full_name.lower().endswith("/widgets")
    assert _created_repos[full_name.lower()]["private"] is True
    assert commit_paths(full_name) == sorted(FILES)
    assert result.warnings == []
    link = repository_of(result.registered.id)
    assert link.default_branch == "main"
    assert link.worktree_setup_command == "npm ci"
    assert link.adr_dir == "docs/adr"
    assert project_count() == 1


def test_offline_hard_failure_removes_the_repository_and_allows_a_retry(
    client: TestClient, mock_github_enabled: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    store_pat()
    authorize_app()

    async def forbidden_commit(*args: Any, **kwargs: Any) -> None:
        raise GitHubAppPermissionError()

    monkeypatch.setattr(GitHubClient, "commit_files", forbidden_commit)

    with pytest.raises(GitHubAppPermissionError):
        provision(request(None))

    # The simulator honoured DELETE: the repository and its git state are gone, no project was registered.
    assert _created_repos == {}
    assert _repo_git == {}
    assert project_count() == 0

    monkeypatch.undo()

    result = provision(request(None))

    key = result.repository.full_name.lower()
    assert key.endswith("/widgets")
    assert key in _created_repos
    assert commit_paths(result.repository.full_name) == sorted(FILES)
    assert project_count() == 1


def test_offline_provisioning_is_idempotent_only_through_the_conflict(
    client: TestClient, mock_github_enabled: None
) -> None:
    store_pat()
    authorize_app()
    provision(request(None))

    from app.services.errors import RepoAlreadyExistsError

    with pytest.raises(RepoAlreadyExistsError):
        provision(request(None, project_name="Other"))

    assert project_count() == 1


def test_failed_project_registration_deletes_the_offline_repository(
    client: TestClient,
    mock_github_enabled: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The offline simulator also serves the rollback DELETE, leaving no created repository behind (D12)."""
    store_pat()

    async def failing_create(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("database unavailable")

    monkeypatch.setattr(projects, "create_project", failing_create)

    with pytest.raises(RuntimeError):
        provision(request(None, files={}))

    assert _created_repos == {}
    assert _repo_git == {}
    assert project_count() == 0


def _seed_existing_project_id() -> Any:
    from app.schemas.project import ProjectCreate, ProjectRepositoryCreate
    from app.services import projects

    async def create(session: AsyncSession) -> Any:
        project = await projects.create_project(
            session,
            ProjectCreate(
                name="Existing",
                repositories=[ProjectRepositoryCreate(repo_url="https://github.com/acme/core")],
            ),
        )
        return project.id

    return run_db(create)


def test_offline_existing_project_link_personal_and_org(
    client: TestClient, mock_github_enabled: None
) -> None:
    from app.models import ProjectRepository
    from app.schemas.project import ProjectRepositoryCreate
    from app.services import project_repositories, projects

    pid = _seed_existing_project_id()
    store_pat()
    authorize_app()

    def register_for(alias: str):
        async def _reg(session: AsyncSession, repository: Any) -> ProjectRepository:
            project = await projects.get_project(session, pid)
            return await project_repositories.add_repository(
                session,
                project,
                ProjectRepositoryCreate(
                    repo_url=repository.html_url,
                    alias=alias,
                    default_branch=repository.default_branch,
                ),
            )

        return _reg

    user = current_user()

    async def link_personal(session: AsyncSession) -> ProvisionResult[ProjectRepository]:
        return await repo_provisioning.provision_repository(
            session,
            user,
            ProvisionRequest(repo_name="billing", project_name=None, owner=None, files=FILES),
            register=register_for("billing"),
        )

    from app.services.mock_github import DEFAULT_MOCK_ORGANIZATION

    async def link_org(session: AsyncSession) -> ProvisionResult[ProjectRepository]:
        return await repo_provisioning.provision_repository(
            session,
            user,
            ProvisionRequest(repo_name="portal", project_name=None, owner=DEFAULT_MOCK_ORGANIZATION, files=FILES),
            register=register_for("portal"),
        )

    r1 = run_db(link_personal)
    r2 = run_db(link_org)
    assert r1.registered.alias == "billing"
    assert r2.registered.alias == "portal"
    assert r2.repository.full_name == f"{DEFAULT_MOCK_ORGANIZATION}/portal"
    assert project_count() == 1
    links = client.get(f"/api/v1/projects/{pid}/repositories").json()
    assert [l["alias"] for l in links] == [None, "billing", "portal"]


def test_offline_failed_link_registration_deletes_repository_and_allows_retry(
    client: TestClient, mock_github_enabled: None
) -> None:
    from app.models import ProjectRepository
    from app.schemas.project import ProjectRepositoryCreate
    from app.services import project_repositories, projects

    pid = _seed_existing_project_id()
    store_pat()
    authorize_app()

    async def failing_register(session: AsyncSession, repository: Any) -> ProjectRepository:
        raise RuntimeError("link insert failed")

    user = current_user()

    async def attempt_fail(session: AsyncSession) -> ProvisionResult[ProjectRepository]:
        return await repo_provisioning.provision_repository(
            session,
            user,
            ProvisionRequest(repo_name="billing", project_name=None, owner=None, files=FILES),
            register=failing_register,
        )

    with pytest.raises(RuntimeError, match="link insert failed"):
        run_db(attempt_fail)

    assert _created_repos == {}
    assert _repo_git == {}
    assert len(client.get(f"/api/v1/projects/{pid}/repositories").json()) == 1

    async def valid_register(session: AsyncSession, repository: Any) -> ProjectRepository:
        project = await projects.get_project(session, pid)
        return await project_repositories.add_repository(
            session,
            project,
            ProjectRepositoryCreate(
                repo_url=repository.html_url,
                alias="billing",
                default_branch=repository.default_branch,
            ),
        )

    async def attempt_retry(session: AsyncSession) -> ProvisionResult[ProjectRepository]:
        return await repo_provisioning.provision_repository(
            session,
            user,
            ProvisionRequest(repo_name="billing", project_name=None, owner=None, files=FILES),
            register=valid_register,
        )

    retried = run_db(attempt_retry)
    assert retried.registered.alias == "billing"
    assert len(client.get(f"/api/v1/projects/{pid}/repositories").json()) == 2
