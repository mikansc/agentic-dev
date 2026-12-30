"""POST /api/v1/projects/from-template end to end against GitHub mocked with respx (RF-06 to RF-09, D5)."""

from __future__ import annotations

import json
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
from app.models import Project, UserGitHubPat
from app.models.mixins import utcnow
from app.services import github_auth, github_client, projects
from app.services.github_client import GitHubTokens
from tests.conftest import fail_project_creation, get_user, provisioning_leftovers, run_db

pytestmark = pytest.mark.real_github

API = "https://api.github.com"
PAT = "ghp_fromTemplate123"
APP_TOKEN = "ghu_app_token"
FROM_TEMPLATE = "/api/v1/projects/from-template"


@pytest.fixture
def github() -> Iterator[respx.MockRouter]:
    with respx.mock(assert_all_called=False) as router:
        yield router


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
            GitHubTokens(APP_TOKEN, now + timedelta(hours=8), "ghr_app", now + timedelta(days=180)),
        )

    run_db(work)


def repo_payload(full_name: str, *, default_branch: str = "main") -> dict[str, Any]:
    owner = full_name.split("/")[0]
    return {
        "full_name": full_name,
        "html_url": f"https://github.com/{full_name}",
        "default_branch": default_branch,
        "private": True,
        "owner": {"login": owner},
        # The 409's `existing_repo` must stay JSON-serializable even though GitHub sends a timestamp (R1).
        "created_at": "2026-12-17T15:46:46+00:00",
    }


def create_route(
    github: respx.MockRouter, path: str, full_name: str, *, default_branch: str = "main"
) -> respx.Route:
    return github.post(f"{API}{path}").mock(
        return_value=httpx.Response(201, json=repo_payload(full_name, default_branch=default_branch))
    )


def access_route(github: respx.MockRouter, full_name: str) -> respx.Route:
    return github.get(f"{API}/repos/{full_name}").mock(
        return_value=httpx.Response(200, json=repo_payload(full_name))
    )


def git_routes(
    github: respx.MockRouter,
    full_name: str,
    *,
    branch: str = "main",
    base_commit: str = "commit-base",
    base_tree: str = "tree-base",
    new_tree: str = "tree-template",
    new_commit: str = "commit-template",
) -> dict[str, respx.Route]:
    routes = {
        "ref": github.get(f"{API}/repos/{full_name}/git/ref/heads/{branch}").mock(
            return_value=httpx.Response(200, json={"object": {"sha": base_commit}})
        ),
        "commit": github.get(f"{API}/repos/{full_name}/git/commits/{base_commit}").mock(
            return_value=httpx.Response(200, json={"sha": base_commit, "tree": {"sha": base_tree}})
        ),
        "tree": github.post(f"{API}/repos/{full_name}/git/trees").mock(
            return_value=httpx.Response(201, json={"sha": new_tree, "tree": []})
        ),
        "new_commit": github.post(f"{API}/repos/{full_name}/git/commits").mock(
            return_value=httpx.Response(201, json={"sha": new_commit, "tree": {"sha": new_tree}})
        ),
        "patch": github.patch(f"{API}/repos/{full_name}/git/refs/heads/{branch}").mock(
            return_value=httpx.Response(200, json={"ref": f"refs/heads/{branch}"})
        ),
    }
    return routes


def body_of(route: respx.Route) -> dict[str, Any]:
    payload: dict[str, Any] = json.loads(route.calls.last.request.content)
    return payload


def tree_entries(route: respx.Route) -> dict[str, str]:
    payload = body_of(route)
    return {entry["path"]: entry["content"] for entry in payload["tree"]}


def test_defaults_to_the_blank_template_repo_name_and_personal_account(
    client: TestClient, github: respx.MockRouter
) -> None:
    store_pat()
    authorize_app()
    created = create_route(github, "/user/repos", "admin/widgets")
    access_route(github, "admin/widgets")
    git = git_routes(github, "admin/widgets")

    response = client.post(FROM_TEMPLATE, json={"repo_name": "widgets"})

    assert response.status_code == 201, response.text
    body = response.json()
    assert set(body) == {"project", "repository", "warnings"}
    assert body["warnings"] == []
    assert body["repository"] == {
        "full_name": "admin/widgets",
        "html_url": "https://github.com/admin/widgets",
        "default_branch": "main",
        "private": True,
        "owner": "admin",
    }
    assert body["project"]["name"] == "widgets"  # project_name defaults to repo_name
    link = body["project"]["repositories"][0]
    assert link["repo_url"] == "https://github.com/admin/widgets"
    assert link["default_branch"] == "main"
    assert link["adr_dir"] == "docs/adr"
    assert link["worktree_setup_command"] is None

    payload = body_of(created)
    assert payload["name"] == "widgets"
    assert payload["private"] is True and payload["auto_init"] is True
    assert "gitignore_template" not in payload and "license_template" not in payload
    assert created.calls.last.request.headers["authorization"] == f"Bearer {PAT}"
    # No rename warning: the template's default branch is main.
    assert body["warnings"] == []

    files = tree_entries(git["tree"])
    assert set(files) == {"README.md", "AGENTS.md", ".agents/rules/graphify.md", ".agents/rules/rtk.md"}
    assert files["README.md"].startswith("# widgets")


def test_renders_parameters_and_merges_project_default_overrides(
    client: TestClient, github: respx.MockRouter
) -> None:
    store_pat()
    authorize_app()
    created_template = client.post(
        "/api/v1/repo-templates",
        json={
            "name": "service-template",
            "definition": {
                "parameters": [
                    {"name": "service", "type": "string", "required": True},
                    {"name": "with_docker", "type": "boolean", "default": True},
                ],
                "files": {
                    "README.md": (
                        "# {{project_name}}\n\n{{description}}\n\n"
                        "Service {{service}} | docker {{with_docker}} | branch {{default_branch}}\n"
                    )
                },
                "project_defaults": {
                    "default_branch": "trunk",
                    "worktree_setup_command": "npm ci",
                    "adr_dir": "docs/adr",
                },
            },
        },
    )
    assert created_template.status_code == 201, created_template.text

    created = create_route(github, "/user/repos", "admin/orders", default_branch="main")
    renamed = github.post(f"{API}/repos/admin/orders/branches/main/rename").mock(
        return_value=httpx.Response(200, json={"name": "trunk"})
    )
    access_route(github, "admin/orders")
    git = git_routes(github, "admin/orders", branch="trunk")

    response = client.post(
        FROM_TEMPLATE,
        json={
            "template_id": created_template.json()["id"],
            "repo_name": "orders",
            "project_name": "Orders API",
            "description": "Core orders service",
            "gitignore_template": "Node",
            "license_template": "mit",
            "parameters": {"service": "orders"},
            "project_defaults": {"worktree_setup_command": None},
        },
    )

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["project"]["name"] == "Orders API"
    assert body["project"]["description"] == "Core orders service"
    link = body["project"]["repositories"][0]
    assert link["default_branch"] == "trunk"
    assert link["worktree_setup_command"] is None  # explicit null cleared the template's value
    assert link["adr_dir"] == "docs/adr"  # omitted override kept the template's value

    payload = body_of(created)
    assert payload == {
        "name": "orders",
        "private": True,
        "auto_init": True,
        "description": "Core orders service",
        "gitignore_template": "Node",
        "license_template": "mit",
    }
    assert json.loads(renamed.calls.last.request.content) == {"new_name": "trunk"}
    assert tree_entries(git["tree"])["README.md"] == (
        "# Orders API\n\nCore orders service\n\nService orders | docker true | branch trunk\n"
    )


@pytest.mark.parametrize(
    ("payload", "detail"),
    [
        ({"repo_name": "widgets", "template_name": "missing"}, "not found"),
        ({"repo_name": "widgets", "template_id": "00000000-0000-0000-0000-000000000001"}, "not found"),
        (
            {
                "repo_name": "widgets",
                "template_id": "00000000-0000-0000-0000-000000000001",
                "template_name": "em branco",
            },
            "not both",
        ),
    ],
)
def test_invalid_template_requests_are_422(client: TestClient, payload: dict[str, Any], detail: str) -> None:
    response = client.post(FROM_TEMPLATE, json=payload)

    assert response.status_code == 422, response.text
    assert response.json()["code"] == "validation_error"
    assert detail in response.json()["detail"]


def test_parameter_errors_are_422(client: TestClient) -> None:
    unknown = client.post(FROM_TEMPLATE, json={"repo_name": "widgets", "parameters": {"nope": "x"}})
    assert unknown.status_code == 422, unknown.text
    assert "Unknown template parameter" in unknown.json()["detail"]
    assert unknown.json()["errors"] == [{"loc": ["parameters", "nope"], "msg": "unknown template parameter"}]

    created_template = client.post(
        "/api/v1/repo-templates",
        json={
            "name": "required-param-template",
            "definition": {"parameters": [{"name": "service", "type": "string", "required": True}]},
        },
    )
    assert created_template.status_code == 201
    missing = client.post(
        FROM_TEMPLATE,
        json={"repo_name": "widgets", "template_id": created_template.json()["id"]},
    )
    assert missing.status_code == 422, missing.text
    assert "Invalid template parameter values" in missing.json()["detail"]
    assert missing.json()["errors"] == [
        {"loc": ["parameters", "service"], "msg": "required template parameter is missing"}
    ]


def test_existing_repository_is_409_with_the_visible_existing_repo(
    client: TestClient, github: respx.MockRouter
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
    access_route(github, "admin/widgets")

    response = client.post(FROM_TEMPLATE, json={"repo_name": "widgets"})

    assert response.status_code == 409, response.text
    body = response.json()
    assert body["code"] == "repo_already_exists"
    assert body["existing_repo"]["full_name"] == "admin/widgets"
    # `created_at` is a datetime in GitHubRepo: it must be serialized, not blow the JSONResponse up (R1).
    assert body["existing_repo"]["created_at"] == "2026-12-17T15:46:46+00:00"
    assert client.get("/api/v1/projects").json() == []


def test_failed_project_registration_with_failed_cleanup_reports_the_leftover(
    client: TestClient, github: respx.MockRouter, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A non-domain failure must still return JSON naming the repository that stayed on GitHub (R3)."""
    store_pat()
    create_route(github, "/user/repos", "admin/widgets")
    git_routes(github, "admin/widgets")
    github.delete(f"{API}/repos/admin/widgets").mock(
        return_value=httpx.Response(403, json={"message": "Forbidden"})
    )

    async def failing_create(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("database unavailable")

    monkeypatch.setattr(projects, "create_project", failing_create)

    response = client.post(FROM_TEMPLATE, json={"repo_name": "widgets"})

    assert response.status_code == 500, response.text
    body = response.json()
    assert body["code"] == "provisioning_failed"
    assert body["repository_leftover"]["code"] == "repository_leftover"
    assert "admin/widgets" in body["repository_leftover"]["detail"]
    assert client.get("/api/v1/projects").json() == []


def test_other_github_422_is_a_validation_error(
    client: TestClient, github: respx.MockRouter
) -> None:
    store_pat()
    github.post(f"{API}/user/repos").mock(
        return_value=httpx.Response(
            422,
            json={
                "message": "Validation Failed",
                "errors": [{"resource": "Repository", "field": "name", "code": "invalid", "message": "name is too long"}],
            },
        )
    )

    response = client.post(FROM_TEMPLATE, json={"repo_name": "widgets"})

    assert response.status_code == 422, response.text
    body = response.json()
    assert body["code"] == "validation_error"
    assert "name is too long" in body["detail"]
    assert client.get("/api/v1/projects").json() == []


def test_commit_failure_still_returns_201_and_its_warning(
    client: TestClient, github: respx.MockRouter
) -> None:
    store_pat()
    authorize_app()
    create_route(github, "/user/repos", "admin/widgets")
    access_route(github, "admin/widgets")
    git = git_routes(github, "admin/widgets")
    git["tree"].mock(return_value=httpx.Response(500, json={"message": "Server Error"}))

    response = client.post(FROM_TEMPLATE, json={"repo_name": "widgets"})

    assert response.status_code == 201, response.text
    body = response.json()
    assert [warning["code"] for warning in body["warnings"]] == ["template_files_commit_failed"]
    assert body["warnings"][0]["detail"]
    assert body["project"]["repositories"][0]["repo_url"] == "https://github.com/admin/widgets"
    assert len(client.get("/api/v1/projects").json()) == 1


def test_org_permission_error_on_commit_removes_the_created_repository(
    client: TestClient, github: respx.MockRouter
) -> None:
    authorize_app()
    create_route(github, "/orgs/acme/repos", "acme/widgets")
    git = git_routes(github, "acme/widgets")
    git["tree"].mock(return_value=httpx.Response(403, json={"message": "Forbidden"}))
    deleted = github.delete(f"{API}/repos/acme/widgets").mock(return_value=httpx.Response(204))

    response = client.post(FROM_TEMPLATE, json={"repo_name": "widgets", "owner": "acme"})

    assert response.status_code == 403, response.text
    body = response.json()
    assert body["code"] == "github_app_permission_missing"
    assert body["install_url"]
    assert deleted.calls.call_count == 1
    assert deleted.calls.last.request.headers["authorization"] == f"Bearer {APP_TOKEN}"
    assert client.get("/api/v1/projects").json() == []


def test_persistence_failure_removes_the_created_repository(
    client: TestClient, github: respx.MockRouter, monkeypatch: pytest.MonkeyPatch
) -> None:
    store_pat()
    create_route(github, "/user/repos", "admin/widgets")
    git_routes(github, "admin/widgets")
    deleted = github.delete(f"{API}/repos/admin/widgets").mock(return_value=httpx.Response(204))
    # Fails at the end of the real create_project, after the project, board and default agents were written.
    fail_project_creation(monkeypatch)

    # TestClient re-raises the server error: the compensation has already run when it does.
    with pytest.raises(RuntimeError):
        client.post(FROM_TEMPLATE, json={"repo_name": "widgets"})

    assert deleted.calls.call_count == 1
    assert deleted.calls.last.request.headers["authorization"] == f"Bearer {PAT}"
    assert client.get("/api/v1/projects").json() == []
    assert provisioning_leftovers() == (0, 0, 0, 0)


def test_repo_options_endpoint_uses_the_catalog(client: TestClient, github: respx.MockRouter) -> None:
    from app.services import repo_options

    repo_options.clear_cache()
    try:
        templates = github.get(f"{API}/gitignore/templates").mock(
            return_value=httpx.Response(200, json=["Node", "Python"])
        )
        github.get(f"{API}/licenses").mock(
            return_value=httpx.Response(
                200, json=[{"key": "mit", "name": "MIT License", "spdx_id": "MIT", "url": f"{API}/licenses/mit"}]
            )
        )

        first = client.get("/api/v1/github/repo-options")
        assert first.status_code == 200, first.text
        body = first.json()
        assert body["gitignore_templates"] == ["Node", "Python"]
        assert body["licenses"] == [
            {"key": "mit", "name": "MIT License", "spdx_id": "MIT", "url": f"{API}/licenses/mit"}
        ]
        assert body["source"] == "github"
        assert templates.calls.call_count == 1

        # Cached: the second request does not reach GitHub.
        assert client.get("/api/v1/github/repo-options").status_code == 200
        assert templates.calls.call_count == 1
    finally:
        repo_options.clear_cache()


def test_project_created_by_template_has_the_default_agents(
    client: TestClient, github: respx.MockRouter
) -> None:
    store_pat()
    authorize_app()
    create_route(github, "/user/repos", "admin/widgets")
    access_route(github, "admin/widgets")
    git_routes(github, "admin/widgets")

    body = client.post(FROM_TEMPLATE, json={"repo_name": "widgets"}).json()

    agents = client.get(f"/api/v1/projects/{body['project']['id']}/agents").json()
    assert {agent["name"] for agent in agents} >= {"Discover", "Arquiteto técnico", "Gerador de cards"}

    async def project_count(session: AsyncSession) -> int:
        return len((await session.scalars(select(Project.id))).all())

    assert run_db(project_count) == 1


def _repo_from_template_url(project_id: str) -> str:
    return f"/api/v1/projects/{project_id}/repositories/from-template"


def _seed_existing_project() -> str:
    from app.schemas.project import ProjectCreate, ProjectRepositoryCreate

    async def create(session: AsyncSession) -> str:
        project = await projects.create_project(
            session,
            ProjectCreate(
                name="Plataforma Existente",
                description="Descricao preservada",
                repositories=[
                    ProjectRepositoryCreate(
                        repo_url="https://github.com/acme/core",
                        alias="core",
                        default_branch="main",
                        worktree_setup_command="make setup",
                        adr_dir="docs/adr",
                    )
                ],
            ),
        )
        return str(project.id)

    return run_db(create)


def test_create_repo_from_template_in_existing_project_blank_and_parametrized(
    client: TestClient, github: respx.MockRouter
) -> None:
    pid = _seed_existing_project()
    store_pat()
    authorize_app()

    # 1. Blank template + WS PROJECT_UPDATED
    create_route(github, "/user/repos", "admin/billing")
    access_route(github, "admin/billing")
    git_routes(github, "admin/billing")

    def receive_project_updated(browser: Any) -> dict[str, Any]:
        for _ in range(20):
            message = browser.receive_json()
            if message["type"] == "PROJECT_UPDATED":
                return message
        raise AssertionError("PROJECT_UPDATED not received")

    with client.websocket_connect(f"/ws/clients?project_id={pid}") as browser:
        resp = client.post(
            _repo_from_template_url(pid),
            json={
                "repo_name": "billing",
                "alias": "  Billing  ",
                "description": "Servico de cobranca",
                "project_defaults": {
                    "worktree_setup_command": "uv sync",
                    "adr_dir": "docs/decisions",
                },
            },
        )
        assert resp.status_code == 201, resp.text
        body = resp.json()
        assert body["warnings"] == []
        assert body["github"]["full_name"] == "admin/billing"
        assert body["repository"]["alias"] == "Billing"
        assert body["repository"]["worktree_setup_command"] == "uv sync"
        assert body["repository"]["adr_dir"] == "docs/decisions"
        assert receive_project_updated(browser) == {"type": "PROJECT_UPDATED", "project_id": pid}

    # 2. Parametrized template interpolates {{project_name}} with the existing project's name
    template = client.post(
        "/api/v1/repo-templates",
        json={
            "name": "service-py",
            "definition": {
                "parameters": [{"name": "port", "label": "Port", "type": "string", "required": True}],
                "files": {"README.md": "# {{project_name}} / {{repo_name}} :{{port}}"},
                "project_defaults": {"default_branch": "trunk"},
            },
        },
    ).json()
    create_route(github, "/user/repos", "admin/orders", default_branch="main")
    github.post(f"{API}/repos/admin/orders/branches/main/rename").mock(
        return_value=httpx.Response(201, json={"name": "trunk"})
    )
    access_route(github, "admin/orders")
    orders_git = git_routes(github, "admin/orders", branch="trunk")

    resp2 = client.post(
        _repo_from_template_url(pid),
        json={
            "template_id": template["id"],
            "repo_name": "orders",
            "alias": "orders",
            "parameters": {"port": "8080"},
        },
    )
    assert resp2.status_code == 201, resp2.text
    assert tree_entries(orders_git["tree"])["README.md"] == "# Plataforma Existente / orders :8080"

    # Original project metadata and previous link stay intact
    project_after = client.get(f"/api/v1/projects/{pid}").json()
    assert project_after["name"] == "Plataforma Existente"
    assert project_after["description"] == "Descricao preservada"
    links = client.get(f"/api/v1/projects/{pid}/repositories").json()
    assert [
        (l["repo_slug"], l["alias"], l["default_branch"], l["worktree_setup_command"], l["adr_dir"])
        for l in links
    ] == [
        ("acme/core", "core", "main", "make setup", "docs/adr"),
        ("admin/billing", "Billing", "main", "uv sync", "docs/decisions"),
        ("admin/orders", "orders", "trunk", None, "docs/adr"),
    ]


def test_create_repo_from_template_existing_project_prevalidation_errors(
    client: TestClient, github: respx.MockRouter
) -> None:
    pid = _seed_existing_project()
    store_pat()
    create_called = github.post(f"{API}/user/repos").mock(return_value=httpx.Response(201))

    # 404 project not found
    r404 = client.post(
        _repo_from_template_url("00000000-0000-0000-0000-000000000000"),
        json={"repo_name": "billing"},
    )
    assert r404.status_code == 404 and r404.json()["code"] == "not_found"

    # 409 duplicate alias (case-insensitive)
    r_alias = client.post(_repo_from_template_url(pid), json={"repo_name": "billing", "alias": "CORE"})
    assert r_alias.status_code == 409 and r_alias.json()["code"] == "duplicate_alias"

    # 422 extra="forbid" when project_name is sent
    r_extra = client.post(_repo_from_template_url(pid), json={"repo_name": "billing", "project_name": "X"})
    assert r_extra.status_code == 422

    # 422 missing template / mutually exclusive template_id and template_name
    r_missing = client.post(_repo_from_template_url(pid), json={"repo_name": "billing", "template_name": "nope"})
    assert r_missing.status_code == 422
    r_both = client.post(
        _repo_from_template_url(pid),
        json={
            "repo_name": "billing",
            "template_id": "00000000-0000-0000-0000-000000000001",
            "template_name": "em branco",
        },
    )
    assert r_both.status_code == 422

    # 422 invalid parameters
    tpl = client.post(
        "/api/v1/repo-templates",
        json={
            "name": "strict-tpl",
            "definition": {"parameters": [{"name": "env", "label": "Env", "type": "string", "required": True}]},
        },
    ).json()
    r_param = client.post(
        _repo_from_template_url(pid),
        json={"template_id": tpl["id"], "repo_name": "billing"},
    )
    assert r_param.status_code == 422

    # 409 duplicate_repository when repo slug is already active on the project
    r_dup_repo = client.post(
        _repo_from_template_url(pid),
        json={"owner": "acme", "repo_name": "core"},
    )
    assert r_dup_repo.status_code == 409 and r_dup_repo.json()["code"] == "duplicate_repository"

    assert create_called.calls.call_count == 0
    assert len(client.get(f"/api/v1/projects/{pid}/repositories").json()) == 1


def test_create_repo_from_template_existing_project_repo_already_exists(
    client: TestClient, github: respx.MockRouter
) -> None:
    pid = _seed_existing_project()
    store_pat()
    github.post(f"{API}/user/repos").mock(
        return_value=httpx.Response(422, json={"message": "Repository creation failed.", "errors": [{"message": "name already exists"}]})
    )
    github.get(f"{API}/repos/admin/billing").mock(
        return_value=httpx.Response(
            200,
            json={
                "id": 99,
                "name": "billing",
                "full_name": "admin/billing",
                "html_url": "https://github.com/admin/billing",
                "default_branch": "main",
                "private": True,
                "owner": {"login": "admin"},
            },
        )
    )

    resp = client.post(_repo_from_template_url(pid), json={"repo_name": "billing"})
    assert resp.status_code == 409, resp.text
    assert resp.json()["code"] == "repo_already_exists"
    assert resp.json()["existing_repo"]["full_name"] == "admin/billing"
    assert len(client.get(f"/api/v1/projects/{pid}/repositories").json()) == 1


def test_create_repo_from_template_existing_project_org_app_permission_missing_compensates(
    client: TestClient, github: respx.MockRouter
) -> None:
    pid = _seed_existing_project()
    authorize_app()
    create_route(github, "/orgs/acme-org/repos", "acme-org/billing")
    github.get(f"{API}/repos/acme-org/billing/git/ref/heads/main").mock(
        return_value=httpx.Response(403, json={"message": "Resource not accessible by integration"})
    )
    deleted = github.delete(f"{API}/repos/acme-org/billing").mock(return_value=httpx.Response(204))

    resp = client.post(
        _repo_from_template_url(pid),
        json={"owner": "acme-org", "repo_name": "billing"},
    )
    assert resp.status_code == 403, resp.text
    assert resp.json()["code"] == "github_app_permission_missing"
    assert deleted.calls.call_count == 1
    assert len(client.get(f"/api/v1/projects/{pid}/repositories").json()) == 1


def test_create_repo_from_template_existing_project_org_branch_not_ready_keeps_the_repository(
    client: TestClient, github: respx.MockRouter, monkeypatch: pytest.MonkeyPatch
) -> None:
    # #489: `auto_init` had not published `main` yet. That is a repository that is not ready, not a missing
    # App permission: the repository and its link stay, and the template is reported as a warning.
    no_waits = (0.0,) * len(github_client.REF_RETRY_DELAYS_SECONDS)
    monkeypatch.setattr(github_client, "REF_RETRY_DELAYS_SECONDS", no_waits)
    pid = _seed_existing_project()
    authorize_app()
    create_route(github, "/orgs/acme-org/repos", "acme-org/billing")
    github.get(f"{API}/repos/acme-org/billing/git/ref/heads/main").mock(
        return_value=httpx.Response(404, json={"message": "Not Found"})
    )
    access_route(github, "acme-org/billing")
    deleted = github.delete(f"{API}/repos/acme-org/billing").mock(return_value=httpx.Response(204))

    resp = client.post(
        _repo_from_template_url(pid),
        json={"owner": "acme-org", "repo_name": "billing"},
    )
    assert resp.status_code == 201, resp.text
    assert [warning["code"] for warning in resp.json()["warnings"]] == ["template_files_commit_failed"]
    assert deleted.calls.call_count == 0
    linked = client.get(f"/api/v1/projects/{pid}/repositories").json()
    assert "acme-org/billing" in [repository["repo_slug"] for repository in linked]


def test_create_repo_from_template_existing_project_link_failure_compensates_and_reports_leftover(
    client: TestClient, github: respx.MockRouter, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.services import project_repositories

    pid = _seed_existing_project()
    store_pat()
    create_route(github, "/user/repos", "admin/billing")
    git_routes(github, "admin/billing")
    deleted = github.delete(f"{API}/repos/admin/billing").mock(return_value=httpx.Response(204))

    async def failing_add(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("link persistence failed")

    monkeypatch.setattr(project_repositories, "add_repository", failing_add)

    with pytest.raises(RuntimeError, match="link persistence failed"):
        client.post(_repo_from_template_url(pid), json={"repo_name": "billing"})

    assert deleted.calls.call_count == 1
    assert len(client.get(f"/api/v1/projects/{pid}/repositories").json()) == 1

    # Now with DELETE returning 403: 500 provisioning_failed with repository_leftover
    github.delete(f"{API}/repos/admin/billing").mock(
        return_value=httpx.Response(403, json={"message": "Forbidden"})
    )
    resp = client.post(_repo_from_template_url(pid), json={"repo_name": "billing"})
    assert resp.status_code == 500, resp.text
    body = resp.json()
    assert body["code"] == "provisioning_failed"
    assert body["repository_leftover"]["code"] == "repository_leftover"
    assert "admin/billing" in body["repository_leftover"]["detail"]
    assert len(client.get(f"/api/v1/projects/{pid}/repositories").json()) == 1


def test_create_repo_from_template_existing_project_nonfatal_warnings(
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

    resp = client.post(
        _repo_from_template_url(pid),
        json={
            "repo_name": "billing",
            "alias": "billing",
            "project_defaults": {"default_branch": "trunk"},
        },
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert [w["code"] for w in body["warnings"]] == [
        "branch_rename_failed",
        "template_files_commit_failed",
        "github_app_access_missing",
    ]
    assert body["repository"]["alias"] == "billing"
    assert len(client.get(f"/api/v1/projects/{pid}/repositories").json()) == 2
