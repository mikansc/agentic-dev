"""The whole template-instantiation flow against the in-process GitHub simulator (feature 036, D8).

No respx and no network: `GitHubClient` talks to the mock app through an ASGI transport while the App
authorization and the personal token stay in the test database.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import crypto
from app.core.config import get_settings
from app.models import UserGitHubPat
from app.models.mixins import utcnow
from app.services import github_auth, repo_options
from app.services.github_client import GitHubTokens
from app.services.mock_github import _created_repos, _repo_git, reset_mock_state
from tests.conftest import get_user, run_db

pytestmark = pytest.mark.real_github

PAT = "ghp_offlineTemplate123"
APP_TOKEN = "ghu_mock_offline"
FROM_TEMPLATE = "/api/v1/projects/from-template"
BLANK_FILES = {
    "README.md",
    "AGENTS.md",
    ".agents/rules/graphify.md",
    ".agents/rules/rtk.md",
}


@pytest.fixture
def mock_github_enabled() -> Iterator[None]:
    """Turns the simulator on for one test, clears its state and the catalog cache around it."""
    settings = get_settings()
    original = settings.mock_github
    reset_mock_state()
    repo_options.clear_cache()
    settings.mock_github = True
    try:
        yield
    finally:
        settings.mock_github = original
        reset_mock_state()
        repo_options.clear_cache()


def store_pat() -> None:
    user = get_user()

    async def work(session: AsyncSession) -> None:
        row = await session.get(UserGitHubPat, user.id)
        if row is None:
            row = UserGitHubPat(user_id=user.id)
            session.add(row)
        row.token_enc = crypto.encrypt(PAT)
        row.token_type = "classic"
        row.github_login = user.github_login
        row.scopes = "repo"

    run_db(work)


def authorize_app() -> None:
    user = get_user()
    now = utcnow()

    async def work(session: AsyncSession) -> None:
        await github_auth.save(
            session,
            user.id,
            GitHubTokens(APP_TOKEN, now + timedelta(hours=8), "ghr_offline", now + timedelta(days=180)),
        )

    run_db(work)


def test_offline_instantiation_creates_the_repository_project_and_commit(
    client: TestClient, mock_github_enabled: None
) -> None:
    store_pat()
    authorize_app()

    response = client.post(
        FROM_TEMPLATE,
        json={"repo_name": "widgets", "gitignore_template": "Node", "license_template": "mit"},
    )

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["warnings"] == []
    full_name = body["repository"]["full_name"]
    assert full_name.endswith("/widgets")
    assert body["repository"]["private"] is True
    assert body["project"]["name"] == "widgets"
    link = body["project"]["repositories"][0]
    assert link["repo_url"] == body["repository"]["html_url"]
    assert link["default_branch"] == "main"

    created = _created_repos[full_name.lower()]
    assert created["private"] is True
    state = _repo_git[full_name.lower()]
    committed = sorted(entry["path"] for entry in state["trees"][state["tree_sha"]])
    assert committed == sorted(BLANK_FILES)

    assert len(client.get("/api/v1/projects").json()) == 1


def test_offline_repo_options_come_from_the_simulator(
    client: TestClient, mock_github_enabled: None
) -> None:
    response = client.get("/api/v1/github/repo-options")

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["source"] == "github"
    assert "Node" in body["gitignore_templates"]
    assert "mit" in [license["key"] for license in body["licenses"]]


def _seed_existing_project_id() -> str:
    from app.schemas.project import ProjectCreate, ProjectRepositoryCreate
    from app.services import projects

    async def create(session: AsyncSession) -> str:
        project = await projects.create_project(
            session,
            ProjectCreate(
                name="Existing App",
                repositories=[ProjectRepositoryCreate(repo_url="https://github.com/acme/core")],
            ),
        )
        return str(project.id)

    return run_db(create)


def test_offline_instantiation_in_existing_project_creates_commit_and_link(
    client: TestClient, mock_github_enabled: None
) -> None:
    pid = _seed_existing_project_id()
    store_pat()
    authorize_app()

    response = client.post(
        f"/api/v1/projects/{pid}/repositories/from-template",
        json={
            "repo_name": "billing",
            "alias": "billing",
            "gitignore_template": "Node",
            "license_template": "mit",
        },
    )

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["warnings"] == []
    assert body["repository"]["alias"] == "billing"
    full_name = body["github"]["full_name"]
    assert full_name.endswith("/billing")

    state = _repo_git[full_name.lower()]
    committed = sorted(entry["path"] for entry in state["trees"][state["tree_sha"]])
    assert committed == sorted(BLANK_FILES)
    links = client.get(f"/api/v1/projects/{pid}/repositories").json()
    assert [l["alias"] for l in links] == [None, "billing"]


def test_offline_existing_project_link_failure_rolls_back_repository_and_keeps_links(
    client: TestClient, mock_github_enabled: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.services import project_repositories

    pid = _seed_existing_project_id()
    store_pat()
    authorize_app()

    async def failing_add(*args: object, **kwargs: object) -> object:
        raise RuntimeError("link persistence failed")

    monkeypatch.setattr(project_repositories, "add_repository", failing_add)

    with pytest.raises(RuntimeError, match="link persistence failed"):
        client.post(
            f"/api/v1/projects/{pid}/repositories/from-template",
            json={"repo_name": "billing", "alias": "billing"},
        )

    assert _created_repos == {}
    assert _repo_git == {}
    assert len(client.get(f"/api/v1/projects/{pid}/repositories").json()) == 1
