"""End-to-end tests for the local GitHub simulator mounted at /_mock/github (feature 036, ADR-0023)."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from datetime import timedelta
import json
import logging
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
import respx
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import crypto
from app.core.config import Settings, get_settings
from app.core.current_user import CurrentUser
from app.main import RedactOAuthCallback, create_app
from app.models import (
    AuditEvent,
    GitHubAuthorization,
    PersonalAccessToken,
    Project,
    ProjectRepository,
    ProjectRepository,
    Runner,
    TokenScope,
    User,
    UserRole,
    UserStatus,
)
from app.models.mixins import utcnow
from app.services import github_auth, repo_access
from app.services.github_client import GitHubTokens
from app.services.mock_github import (
    MOCK_API_BASE,
    MOCK_GITIGNORE_TEMPLATES,
    MOCK_LICENSES,
    _created_repos,
    reset_mock_state,
)
from tests.conftest import issue, make_session, make_user, other_client, reset_database, run_db
from tests.settings_env import ROOT_ADMIN_EMAIL

pytestmark = pytest.mark.real_github

LOCAL_URL = "http://localhost:5173"
LOCAL_ORIGIN = {"Origin": LOCAL_URL}


@pytest.fixture
def mock_env(database_url: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[Callable[..., TestClient]]:
    """Empty database + factory of anonymous TestClients against localhost with AGENTIC_MOCK_GITHUB=true."""
    reset_database(database_url)
    reset_mock_state()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("AGENTIC_DATABASE_URL", database_url)
    monkeypatch.setenv("AGENTIC_PUBLIC_URL", LOCAL_URL)
    monkeypatch.setenv("AGENTIC_MOCK_GITHUB", "true")
    monkeypatch.delenv("AGENTIC_MOCK_GITHUB_EMAIL", raising=False)
    monkeypatch.delenv("AGENTIC_MOCK_GITHUB_FIXTURE", raising=False)
    get_settings.cache_clear()
    clients: list[TestClient] = []

    def build_client(*, mock_enabled: bool = True, email: str | None = None, fixture_path: str | None = None) -> TestClient:
        monkeypatch.setenv("AGENTIC_MOCK_GITHUB", "true" if mock_enabled else "false")
        if email is None:
            monkeypatch.delenv("AGENTIC_MOCK_GITHUB_EMAIL", raising=False)
        else:
            monkeypatch.setenv("AGENTIC_MOCK_GITHUB_EMAIL", email)
        if fixture_path is None:
            monkeypatch.delenv("AGENTIC_MOCK_GITHUB_FIXTURE", raising=False)
        else:
            monkeypatch.setenv("AGENTIC_MOCK_GITHUB_FIXTURE", fixture_path)
        get_settings.cache_clear()
        client = TestClient(create_app(), base_url=LOCAL_URL)
        client.__enter__()
        clients.append(client)
        return client

    try:
        yield build_client
    finally:
        for client in reversed(clients):
            client.__exit__(None, None, None)
        reset_mock_state()
        get_settings.cache_clear()


def _db_user(email: str) -> User | None:
    async def work(session: AsyncSession) -> User | None:
        return await session.scalar(select(User).where(User.email == email))

    return run_db(work)


def _audit_events() -> list[tuple[str, str | None]]:
    async def work(session: AsyncSession) -> list[tuple[str, str | None]]:
        rows = await session.scalars(select(AuditEvent).order_by(AuditEvent.created_at, AuditEvent.id))
        return [(row.type.value, row.reason) for row in rows]

    return run_db(work)


# ---------------------------------------------------------------------------
# User Story 1: 1-click OAuth login for AI tools without external GitHub
# ---------------------------------------------------------------------------


def test_one_click_login_authenticates_pending_root_admin(mock_env: Callable[..., TestClient]) -> None:
    client = mock_env()
    # Unauthenticated before clicking "Entrar com GitHub"
    assert client.get("/api/v1/me").status_code == 401

    # Step-by-step check of the 1-click redirect chain: /auth/github/login -> /_mock/github/... -> /callback -> /runner
    step1 = client.get("/api/v1/auth/github/login", params={"next": "/runner"}, follow_redirects=False)
    assert step1.status_code == 302
    assert step1.headers["location"].startswith(f"{LOCAL_URL}/_mock/github/login/oauth/authorize?")

    step2 = client.get(step1.headers["location"], follow_redirects=False)
    assert step2.status_code == 302
    assert step2.headers["location"].startswith(f"{LOCAL_URL}/api/v1/auth/github/callback?")

    step3 = client.get(step2.headers["location"], follow_redirects=False)
    assert step3.status_code == 302
    assert step3.headers["location"] == "/runner"

    me = client.get("/api/v1/me")
    assert me.status_code == 200
    body = me.json()
    assert body["email"] == ROOT_ADMIN_EMAIL
    assert body["is_root"] is True
    assert body["is_admin"] is True
    assert body["auth_method"] == "session"

    root = _db_user(ROOT_ADMIN_EMAIL)
    assert root is not None
    assert root.status == UserStatus.ACTIVE
    assert root.github_id is not None and -2_000_000_000 <= root.github_id <= -1

    async def has_auth(session: AsyncSession) -> bool:
        assert root is not None
        return await session.get(GitHubAuthorization, root.id) is not None

    assert run_db(has_auth) is True
    assert ("account_linked", None) in _audit_events()
    assert ("login", None) in _audit_events()


def test_reuses_existing_positive_github_id_preserving_runners_and_tokens(
    mock_env: Callable[..., TestClient],
) -> None:
    existing = make_user(
        email=ROOT_ADMIN_EMAIL,
        role="admin",
        status="active",
        github_login="real-octocat",
        github_id=777888,
        is_root=True,
    )
    _, pat_value = issue(existing.id, scope="read", name="ai-read")
    _, runner_pat_value = issue(existing.id, scope="runner", name="macbook-runner")

    async def seed_runner(session: AsyncSession) -> None:
        token = await session.scalar(
            select(PersonalAccessToken).where(
                PersonalAccessToken.owner_id == existing.id, PersonalAccessToken.scope == TokenScope.RUNNER
            )
        )
        assert token is not None
        session.add(Runner(owner_id=existing.id, token_id=token.id, name="MacBook Local", online=False))

    run_db(seed_runner)

    client = mock_env()
    login_resp = client.get("/api/v1/auth/github/login", follow_redirects=False)
    auth_resp = client.get(login_resp.headers["location"], follow_redirects=False)
    cb_resp = client.get(auth_resp.headers["location"], follow_redirects=False)
    assert cb_resp.status_code == 302
    assert cb_resp.headers["location"] == "/"

    me = client.get("/api/v1/me").json()
    assert me["id"] == str(existing.id)
    assert me["github_login"] == "real-octocat"

    refreshed = _db_user(ROOT_ADMIN_EMAIL)
    assert refreshed is not None and refreshed.github_id == 777888

    runners = client.get("/api/v1/runners/me")
    assert runners.status_code == 200
    assert [r["name"] for r in runners.json()["runners"]] == ["MacBook Local"]

    # Existing PAT and runner token remain valid
    anon = other_client(client, base_url=LOCAL_URL)
    assert anon.get("/api/v1/me", headers={"Authorization": f"Bearer {pat_value}"}).status_code == 200
    assert anon.get("/api/v1/runner/whoami", headers={"Authorization": f"Bearer {runner_pat_value}"}).status_code == 200


def test_mock_github_email_signs_in_as_configured_member(mock_env: Callable[..., TestClient]) -> None:
    client = mock_env(email="member@example.com")
    make_user(email="member@example.com", role="member", status="pending", github_id=None)

    s1 = client.get("/api/v1/auth/github/login", follow_redirects=False)
    s2 = client.get(s1.headers["location"], follow_redirects=False)
    s3 = client.get(s2.headers["location"], follow_redirects=False)
    assert s3.headers["location"] == "/"

    me = client.get("/api/v1/me").json()
    assert me["email"] == "member@example.com"
    assert me["role"] == UserRole.MEMBER.value
    assert me["is_admin"] is False


def test_pkce_mismatch_and_code_reuse_are_refused(mock_env: Callable[..., TestClient]) -> None:
    client = mock_env()
    s1 = client.get("/api/v1/auth/github/login", follow_redirects=False)
    s2 = client.get(s1.headers["location"], follow_redirects=False)
    cb_query = parse_qs(urlsplit(s2.headers["location"]).query)
    code = cb_query["code"][0]
    state = cb_query["state"][0]

    # First exchange succeeds
    s3 = client.get("/api/v1/auth/github/callback", params={"code": code, "state": state}, follow_redirects=False)
    assert s3.headers["location"] == "/"

    # Reusing the same authorization code in a new flow is refused by the simulator
    other = other_client(client, base_url=LOCAL_URL)
    o1 = other.get("/api/v1/auth/github/login", follow_redirects=False)
    o_state = parse_qs(urlsplit(o1.headers["location"]).query)["state"][0]
    reused = other.get("/api/v1/auth/github/callback", params={"code": code, "state": o_state}, follow_redirects=False)
    assert reused.headers["location"] == "/login?error=github_error"

    # Tampered PKCE challenge (authorizing with wrong challenge vs cookie's verifier) is refused
    p1 = other.get("/api/v1/auth/github/login", follow_redirects=False)
    p_query = parse_qs(urlsplit(p1.headers["location"]).query)
    tampered_auth = other.get(
        "/_mock/github/login/oauth/authorize",
        params={
            "client_id": p_query["client_id"][0],
            "redirect_uri": p_query["redirect_uri"][0],
            "state": p_query["state"][0],
            "code_challenge": "wrong_challenge_value",
            "code_challenge_method": "S256",
        },
        follow_redirects=False,
    )
    tampered_code = parse_qs(urlsplit(tampered_auth.headers["location"]).query)["code"][0]
    tampered_cb = other.get(
        "/api/v1/auth/github/callback",
        params={"code": tampered_code, "state": p_query["state"][0]},
        follow_redirects=False,
    )
    assert tampered_cb.headers["location"] == "/login?error=github_error"


def test_authorize_rejects_mismatched_redirect_uri_or_missing_state(mock_env: Callable[..., TestClient]) -> None:
    client = mock_env()
    bad_redirect = client.get(
        "/_mock/github/login/oauth/authorize",
        params={"client_id": "Iv23", "redirect_uri": "https://evil.example/cb", "state": "abc"},
        follow_redirects=False,
    )
    assert bad_redirect.status_code == 400
    missing_state = client.get(
        "/_mock/github/login/oauth/authorize",
        params={"client_id": "Iv23", "redirect_uri": f"{LOCAL_URL}/api/v1/auth/github/callback", "state": ""},
        follow_redirects=False,
    )
    assert missing_state.status_code == 400


def test_disabled_and_unregistered_mock_emails_are_refused(mock_env: Callable[..., TestClient]) -> None:
    make_user(email="disabled@example.com", role="member", status="disabled", github_id=12345)

    disabled_client = mock_env(email="disabled@example.com")
    d1 = disabled_client.get("/api/v1/auth/github/login", follow_redirects=False)
    d2 = disabled_client.get(d1.headers["location"], follow_redirects=False)
    d3 = disabled_client.get(d2.headers["location"], follow_redirects=False)
    assert d3.headers["location"] == "/login?error=user_disabled"

    unknown_client = mock_env(email="stranger@example.com")
    u1 = unknown_client.get("/api/v1/auth/github/login", follow_redirects=False)
    u2 = unknown_client.get(u1.headers["location"], follow_redirects=False)
    u3 = unknown_client.get(u2.headers["location"], follow_redirects=False)
    assert u3.headers["location"] == "/login?error=email_not_authorized"
    assert _db_user("stranger@example.com") is None
    assert ("login_refused", "user_disabled") in _audit_events()
    assert ("login_refused", "email_not_authorized") in _audit_events()


def test_logout_ends_mock_session(mock_env: Callable[..., TestClient]) -> None:
    client = mock_env()
    s1 = client.get("/api/v1/auth/github/login", follow_redirects=False)
    s2 = client.get(s1.headers["location"], follow_redirects=False)
    client.get(s2.headers["location"], follow_redirects=False)
    assert client.get("/api/v1/me").status_code == 200

    out = client.post("/api/v1/auth/logout", headers=LOCAL_ORIGIN)
    assert out.status_code == 204
    assert client.get("/api/v1/me").status_code == 401


def _mock_sign_in(client: TestClient) -> None:
    s1 = client.get("/api/v1/auth/github/login", follow_redirects=False)
    s2 = client.get(s1.headers["location"], follow_redirects=False)
    s3 = client.get(s2.headers["location"], follow_redirects=False)
    assert s3.status_code == 302
    client.headers.update(LOCAL_ORIGIN)


# ---------------------------------------------------------------------------
# User Story 2: Offline repo_access, RepoPicker, token refresh, labels/issues
# ---------------------------------------------------------------------------


def test_repo_access_and_project_creation_work_offline_including_ssh_urls(
    mock_env: Callable[..., TestClient],
) -> None:
    client = mock_env()
    _mock_sign_in(client)

    created_https = client.post(
        "/api/v1/projects",
        json={"name": "Alpha", "repositories": [{"repo_url": "https://github.com/acme/alpha", "default_branch": "main"}]},
    )
    assert created_https.status_code == 201
    alpha_id = created_https.json()["id"]

    created_ssh = client.post(
        "/api/v1/projects",
        json={"name": "Beta", "repositories": [{"repo_url": "git@github.com:acme/beta.git", "default_branch": "develop"}]},
    )
    assert created_ssh.status_code == 201
    assert created_ssh.json()["repositories"][0]["repo_url"] == "https://github.com/acme/beta"

    access = client.get(f"/api/v1/projects/{alpha_id}/repository-access")
    assert access.status_code == 200
    assert access.json() == {
        "access": "granted",
        "repositories": [
            {"repo_url": "https://github.com/acme/alpha", "label": "acme/alpha", "access": "granted"}
        ],
    }

    root = _db_user(ROOT_ADMIN_EMAIL)
    assert root is not None

    async def check_dispatch(session: AsyncSession) -> None:
        assert root is not None
        actor = CurrentUser.from_user(root, auth_method="session")
        import uuid

        await repo_access.require_dispatch_access(session, actor, uuid.UUID(alpha_id))

    run_db(check_dispatch)


def test_pre_existing_real_github_tokens_work_and_refresh_transparently(
    mock_env: Callable[..., TestClient],
) -> None:
    existing = make_user(
        email=ROOT_ADMIN_EMAIL,
        role="admin",
        status="active",
        github_login="real-dev",
        github_id=998877,
        is_root=True,
    )
    now = utcnow()

    async def seed_real_tokens(session: AsyncSession) -> None:
        await github_auth.save(
            session,
            existing.id,
            GitHubTokens(
                access_token="ghu_real_token_before_mock",
                access_expires_at=now + timedelta(hours=2),
                refresh_token="ghr_real_refresh_before_mock",
                refresh_expires_at=now + timedelta(days=30),
            ),
        )

    run_db(seed_real_tokens)
    cookie = make_session(existing.id)

    client = mock_env()
    client.cookies.set("agd_session", cookie)
    client.headers.update(LOCAL_ORIGIN)

    # Pre-existing real ghu_* token is accepted without 401 deletion
    repos_resp = client.get("/api/v1/github/repositories")
    assert repos_resp.status_code == 200

    # Expire access_expires_at to trigger automatic refresh using the pre-existing ghr_* token
    async def expire_access(session: AsyncSession) -> None:
        row = await session.get(GitHubAuthorization, existing.id)
        assert row is not None
        row.access_expires_at = now - timedelta(minutes=10)

    run_db(expire_access)

    refreshed_resp = client.get("/api/v1/github/repositories")
    assert refreshed_resp.status_code == 200

    async def read_rotated_token(session: AsyncSession) -> str:
        row = await session.get(GitHubAuthorization, existing.id)
        assert row is not None
        return crypto.decrypt(row.access_token_enc)

    assert run_db(read_rotated_token).startswith("ghu_mock_")


def test_lists_repositories_derived_from_local_projects_and_empty_issues_by_default(
    mock_env: Callable[..., TestClient],
) -> None:
    async def seed_projects(session: AsyncSession) -> str:
        p1 = Project(name="Zeta")
        p2 = Project(name="Alpha")
        p3 = Project(name="Alpha Copy")
        session.add_all([p1, p2, p3])
        await session.flush()
        session.add_all(
            [
                ProjectRepository(
                    project_id=p1.id,
                    repo_url="git@github.com:org/zeta.git",
                    repo_slug="org/zeta",
                    default_branch="develop",
                    position=0,
                ),
                ProjectRepository(
                    project_id=p2.id,
                    repo_url="https://github.com/org/alpha",
                    repo_slug="org/alpha",
                    default_branch="main",
                    position=0,
                ),
                ProjectRepository(
                    project_id=p3.id,
                    repo_url="https://github.com/ORG/Alpha.git",
                    repo_slug="org/alpha",
                    default_branch="main",
                    position=0,
                ),
            ]
        )
        await session.commit()
        return str(p1.id)

    project_id = run_db(seed_projects)

    client = mock_env()
    _mock_sign_in(client)

    repos = client.get("/api/v1/github/repositories")
    assert repos.status_code == 200
    payload = repos.json()
    assert payload["truncated"] is False
    assert [(r["full_name"].lower(), r["default_branch"]) for r in payload["repositories"]] == [
        ("org/alpha", "main"),
        ("org/zeta", "develop"),
    ]

    labels = client.get(f"/api/v1/projects/{project_id}/github/labels")
    assert labels.status_code == 200
    assert labels.json() == {"items": [], "truncated": False}

    issues = client.get(f"/api/v1/projects/{project_id}/github/issues")
    assert issues.status_code == 200
    assert issues.json() == {"items": [], "next_page": None, "truncated": False}


def test_fixture_file_merges_repositories_labels_and_filters_issues(
    mock_env: Callable[..., TestClient], tmp_path: Path
) -> None:
    async def seed_project(session: AsyncSession) -> str:
        p = Project(name="WebApp")
        session.add(p)
        await session.flush()
        session.add(
            ProjectRepository(
                project_id=p.id,
                repo_url="https://github.com/acme/webapp",
                repo_slug="acme/webapp",
                default_branch="main",
                position=0,
            )
        )
        await session.commit()
        return str(p.id)

    project_id = run_db(seed_project)

    fixture_file = tmp_path / "mock-github.json"
    fixture_file.write_text(
        json.dumps(
            {
                "repositories": [
                    {"full_name": "acme/webapp", "default_branch": "release", "private": True},
                    {"full_name": "acme/extra-tool", "default_branch": "main", "private": False},
                ],
                "labels": {"acme/webapp": ["enhancement", "bug"]},
                "issues": {
                    "acme/webapp": [
                        {
                            "number": 10,
                            "title": "Fix login button alignment",
                            "labels": ["bug", "ui"],
                            "created_at": "2026-02-01T10:00:00Z",
                            "comments": 2,
                            "body": "Button shifts on mobile",
                        },
                        {
                            "number": 11,
                            "title": "Add dark mode toggle",
                            "labels": ["enhancement", "ui"],
                            "created_at": "2026-03-01T10:00:00Z",
                            "comments": 0,
                        },
                    ]
                },
            }
        ),
        encoding="utf-8",
    )

    client = mock_env(fixture_path=str(fixture_file))
    _mock_sign_in(client)

    repos = client.get("/api/v1/github/repositories").json()["repositories"]
    assert [(r["full_name"], r["default_branch"], r["private"]) for r in repos] == [
        ("acme/extra-tool", "main", False),
        ("acme/webapp", "release", True),
    ]

    labels = client.get(f"/api/v1/projects/{project_id}/github/labels").json()
    # Issue label "ui" + explicit labels ["enhancement", "bug"] merged and sorted
    assert labels["items"] == ["bug", "enhancement", "ui"]

    all_issues = client.get(f"/api/v1/projects/{project_id}/github/issues", params={"order": "desc"}).json()
    assert [i["number"] for i in all_issues["items"]] == [11, 10]

    asc_issues = client.get(f"/api/v1/projects/{project_id}/github/issues", params={"order": "asc"}).json()
    assert [i["number"] for i in asc_issues["items"]] == [10, 11]

    filtered = client.get(
        f"/api/v1/projects/{project_id}/github/issues",
        params=[("q", "login"), ("labels", "bug"), ("labels", "ui")],
    ).json()
    assert [i["number"] for i in filtered["items"]] == [10]


# ---------------------------------------------------------------------------
# Unified owners offline (D3, D8): default organization and fixture metadata
# ---------------------------------------------------------------------------


def test_owners_offline_returns_default_mock_org(mock_env: Callable[..., TestClient]) -> None:
    client = mock_env()
    _mock_sign_in(client)

    response = client.get("/api/v1/github/owners")

    assert response.status_code == 200
    body = response.json()
    assert body["personal"]["login"]
    assert body["personal"]["pat_configured"] is False
    assert body["personal"]["pat_updated_at"] is None
    assert body["organizations"] == [
        {
            "login": "mock-org",
            "avatar_url": None,
            "repository_selection": "all",
            "can_create_repositories": True,
        }
    ]
    assert body["install_url"] == "https://github.com/apps/agentic-dev-test/installations/new"
    assert body["github_authorization_required"] is False


def test_owners_offline_reads_organizations_and_pat_from_fixture(
    mock_env: Callable[..., TestClient], tmp_path: Path
) -> None:
    fixture_file = tmp_path / "mock-github-owners.json"
    fixture_file.write_text(
        json.dumps(
            {
                "installations": [
                    {
                        "id": 10,
                        "login": "acme",
                        "avatar_url": "https://avatars.githubusercontent.com/u/1",
                        "repository_selection": "selected",
                        "permissions": {"administration": "write", "contents": "write"},
                    },
                    {
                        "login": "beta",
                        "permissions": {"administration": "read", "contents": "write"},
                    },
                    {"login": "gamma"},
                    {
                        "login": "personal-account",
                        "target_type": "User",
                        "permissions": {"administration": "write", "contents": "write"},
                    },
                ]
            }
        ),
        encoding="utf-8",
    )

    client = mock_env(fixture_path=str(fixture_file))
    _mock_sign_in(client)
    pat_response = client.put("/api/v1/me/github-pat", json={"token": "github_pat_mock_local"})
    assert pat_response.status_code == 200

    response = client.get("/api/v1/github/owners")

    assert response.status_code == 200
    body = response.json()
    assert body["personal"]["pat_configured"] is True
    assert body["personal"]["pat_updated_at"] is not None
    assert body["organizations"] == [
        {
            "login": "acme",
            "avatar_url": "https://avatars.githubusercontent.com/u/1",
            "repository_selection": "selected",
            "can_create_repositories": True,
        },
        {
            "login": "beta",
            "avatar_url": None,
            "repository_selection": "all",
            "can_create_repositories": False,
        },
        {
            "login": "gamma",
            "avatar_url": None,
            "repository_selection": "all",
            "can_create_repositories": None,
        },
    ]
    assert body["github_authorization_required"] is False


# ---------------------------------------------------------------------------
# User Story 3: Loopback startup guard, log redaction, Mock <-> Real cleanup
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "bad_url",
    [
        "https://agentic-dev.onrender.com",
        "http://192.168.1.10:5173",
        "http://0.0.0.0:8000",
        "http://testserver",
    ],
)
def test_mock_github_refuses_non_loopback_public_urls(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, bad_url: str
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("AGENTIC_MOCK_GITHUB", "true")
    monkeypatch.setenv("AGENTIC_PUBLIC_URL", bad_url)
    with pytest.raises(ValidationError, match="localhost, 127.0.0.1 or ::1"):
        Settings()


@pytest.mark.parametrize("good_url", ["http://localhost:5173", "http://127.0.0.1:8000", "http://[::1]:5173"])
def test_mock_github_accepts_loopback_public_urls(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, good_url: str
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("AGENTIC_MOCK_GITHUB", "true")
    monkeypatch.setenv("AGENTIC_PUBLIC_URL", good_url)
    assert Settings().mock_github is True


def test_mock_github_validates_fixture_and_preserves_required_settings(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("AGENTIC_PUBLIC_URL", LOCAL_URL)
    monkeypatch.setenv("AGENTIC_MOCK_GITHUB", "true")

    # Missing fixture file fails startup validation when mock_github=True
    monkeypatch.setenv("AGENTIC_MOCK_GITHUB_FIXTURE", str(tmp_path / "does-not-exist.json"))
    with pytest.raises(ValidationError, match="Cannot read mock_github_fixture"):
        Settings()

    # Malformed fixture schema fails startup validation
    bad_fixture = tmp_path / "bad.json"
    bad_fixture.write_text('{"repositories": [{"full_name": "invalid_name_no_slash"}]}', encoding="utf-8")
    monkeypatch.setenv("AGENTIC_MOCK_GITHUB_FIXTURE", str(bad_fixture))
    with pytest.raises(ValidationError, match="Invalid mock_github_fixture"):
        Settings()

    # Ignored when mock_github=False
    monkeypatch.setenv("AGENTIC_MOCK_GITHUB", "false")
    assert Settings().mock_github is False

    # FR-004: mandatory settings remain mandatory even with mock_github=True
    monkeypatch.setenv("AGENTIC_MOCK_GITHUB", "true")
    monkeypatch.delenv("AGENTIC_MOCK_GITHUB_FIXTURE", raising=False)
    monkeypatch.delenv("AGENTIC_GITHUB_CLIENT_ID")
    with pytest.raises(ValidationError, match="github_client_id"):
        Settings()


class _RecordCollector(logging.Handler):
    """Collects the records of the logger it is attached to, whatever the root logger looks like.

    `caplog` depends on propagation to the root logger, whose handler/level another test in the same
    worker can have changed; a handler on the emitting logger isolates this assertion from that state.
    """

    def __init__(self) -> None:
        super().__init__(logging.WARNING)
        self.records: list[logging.LogRecord] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.records.append(record)


def test_mock_routes_absent_when_disabled_and_warning_logged_when_enabled(
    mock_env: Callable[..., TestClient],
) -> None:
    disabled = mock_env(mock_enabled=False)
    assert disabled.get("/_mock/github/login/oauth/authorize").status_code == 404
    real_redirect = disabled.get("/api/v1/auth/github/login", follow_redirects=False)
    assert real_redirect.headers["location"].startswith("https://github.com/login/oauth/authorize?")

    main_logger = logging.getLogger("app.main")
    collector = _RecordCollector()
    previous_level, previous_disabled = main_logger.level, main_logger.disabled
    main_logger.addHandler(collector)
    main_logger.setLevel(logging.WARNING)
    main_logger.disabled = False
    try:
        enabled = mock_env(mock_enabled=True)
    finally:
        main_logger.removeHandler(collector)
        main_logger.setLevel(previous_level)
        main_logger.disabled = previous_disabled
    assert any("/_mock/github" in rec.getMessage() for rec in collector.records)

    openapi_paths = enabled.get("/openapi.json").json()["paths"]
    assert not any(path.startswith("/_mock") for path in openapi_paths)

    log_filter = RedactOAuthCallback()
    record = logging.LogRecord(
        name="uvicorn.access",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg='%s - "%s %s HTTP/%s" %d',
        args=("127.0.0.1:50000", "GET", "/_mock/github/login/oauth/authorize?state=secret&code_challenge=xyz", "1.1", 302),
        exc_info=None,
    )
    log_filter.filter(record)
    assert record.args[2] == "/_mock/github/login/oauth/authorize?[redacted]"  # type: ignore[index]


def test_mock_to_real_github_transition_clears_negative_github_id_and_keeps_runner_tokens_active(
    mock_env: Callable[..., TestClient],
) -> None:
    # 1. Fresh DB: sign in via mock (links negative github_id < 0) and issue a runner token
    mock_client = mock_env(mock_enabled=True)
    _mock_sign_in(mock_client)

    root_after_mock = _db_user(ROOT_ADMIN_EMAIL)
    assert root_after_mock is not None
    assert root_after_mock.github_id is not None and root_after_mock.github_id < 0
    _, runner_token = issue(root_after_mock.id, scope="runner", name="local-runner")

    # 2. Restart instance with AGENTIC_MOCK_GITHUB=false
    real_client = mock_env(mock_enabled=False)

    root_after_restart = _db_user(ROOT_ADMIN_EMAIL)
    assert root_after_restart is not None
    assert root_after_restart.github_id is None
    assert root_after_restart.status == UserStatus.ACTIVE

    async def has_auth(session: AsyncSession) -> bool:
        assert root_after_restart is not None
        return await session.get(GitHubAuthorization, root_after_restart.id) is not None

    assert run_db(has_auth) is False

    # Runner token created during mock mode continues working without disconnection
    whoami = real_client.get("/api/v1/runner/whoami", headers={"Authorization": f"Bearer {runner_token}"})
    assert whoami.status_code == 200

    # 3. Sign in with official GitHub (mocked via respx) links positive github_id without mismatch
    with respx.mock(assert_all_called=True) as router:
        router.post("https://github.com/login/oauth/access_token").mock(
            return_value=httpx.Response(
                200,
                json={
                    "access_token": "ghu_official",
                    "expires_in": 28800,
                    "refresh_token": "ghr_official",
                    "refresh_token_expires_in": 15897600,
                },
            )
        )
        router.get("https://api.github.com/user").mock(
            return_value=httpx.Response(
                200,
                json={"id": 424242, "login": "official-admin", "name": "Official Admin", "avatar_url": None},
            )
        )
        router.get("https://api.github.com/user/emails").mock(
            return_value=httpx.Response(
                200,
                json=[{"email": ROOT_ADMIN_EMAIL, "verified": True, "primary": True}],
            )
        )

        start_resp = real_client.get("/api/v1/auth/github/login", follow_redirects=False)
        assert start_resp.headers["location"].startswith("https://github.com/login/oauth/authorize?")
        state = parse_qs(urlsplit(start_resp.headers["location"]).query)["state"][0]
        cb_resp = real_client.get(
            "/api/v1/auth/github/callback", params={"code": "real-code", "state": state}, follow_redirects=False
        )
        assert cb_resp.status_code == 302
        assert cb_resp.headers["location"] == "/"

    final_root = _db_user(ROOT_ADMIN_EMAIL)
    assert final_root is not None
    assert final_root.github_id == 424242
    assert final_root.github_login == "official-admin"




def test_mock_catalog_endpoints_are_anonymous(mock_env: Callable[..., TestClient]) -> None:
    """The simulator answers the two catalogs GitHub serves without a token (RF-02, D5)."""
    client = mock_env()

    templates = client.get("/_mock/github/gitignore/templates")
    assert templates.status_code == 200
    assert templates.json() == list(MOCK_GITIGNORE_TEMPLATES)
    assert "Node" in templates.json()

    licenses = client.get("/_mock/github/licenses")
    assert licenses.status_code == 200
    body = licenses.json()
    assert [item["key"] for item in body] == [item["key"] for item in MOCK_LICENSES]
    assert body[0] == {"key": "mit", "name": "MIT License", "spdx_id": "MIT", "url": f"{MOCK_API_BASE}/licenses/mit"}

    # No Authorization header was required.
    assert "authorization" not in templates.request.headers
    assert "authorization" not in licenses.request.headers


def test_mock_delete_repo_removes_a_repository_created_in_the_process(
    mock_env: Callable[..., TestClient],
) -> None:
    """The simulator accepts DELETE /repos/{owner}/{repo}; provisioning rollback relies on it (D15)."""
    client = mock_env()
    headers = {"Authorization": "Bearer ghu_mock"}

    created = client.post("/_mock/github/user/repos", json={"name": "widgets", "private": True}, headers=headers)
    assert created.status_code == 201
    full_name = created.json()["full_name"]
    assert full_name.lower() in _created_repos

    deleted = client.delete(f"/_mock/github/repos/{full_name}", headers=headers)

    assert deleted.status_code == 204
    assert deleted.content == b""
    assert full_name.lower() not in _created_repos

    # Deleting again reports the repository as gone; the client treats 404 as an idempotent success.
    assert client.delete(f"/_mock/github/repos/{full_name}", headers=headers).status_code == 404
    assert client.delete(f"/_mock/github/repos/{full_name}").status_code == 401
