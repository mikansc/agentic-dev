"""Local-only GitHub OAuth and REST simulator mounted at /_mock/github (feature 036, ADR-0023).

Enabled explicitly via `AGENTIC_MOCK_GITHUB=true` and refused at startup unless `AGENTIC_PUBLIC_URL` points to a
loopback host (`localhost`, `127.0.0.1` or `::1`). Keeping the abstraction at the HTTP boundary lets AI browser
tools sign in with one click on `/login` and exercise the real `AuthMiddleware`, PKCE, session cookies, audit
trail and `repo_access` checks without touching production auth logic.
"""

from __future__ import annotations

import base64
import hashlib
import re
import secrets
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlencode

from fastapi import Depends, FastAPI, Request, Response
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator
from sqlalchemy import delete as sql_delete
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.cookies import OAUTH_TTL_SECONDS
from app.core.database import db
from app.models import GitHubAuthorization, Project, ProjectRepository, User
from app.services.repo_access import parse_repo_url

MOCK_MOUNT_PATH = "/_mock/github"
MOCK_BASE_URL = "http://mock-github.local"
MOCK_OAUTH_BASE = f"{MOCK_BASE_URL}/login/oauth"
MOCK_API_BASE = MOCK_BASE_URL

# Anonymous catalogs of the REST API, enough for the repository-options picker (RF-02, D5).
MOCK_GITIGNORE_TEMPLATES: tuple[str, ...] = (
    "C",
    "C++",
    "CSharp",
    "Go",
    "Java",
    "JavaScript",
    "Kotlin",
    "Node",
    "Python",
    "Ruby",
    "Rust",
    "Swift",
    "TypeScript",
    "Unity",
    "VisualStudio",
    "Vim",
    "macOS",
    "Windows",
)
MOCK_LICENSES: tuple[dict[str, str], ...] = (
    {"key": "mit", "name": "MIT License", "spdx_id": "MIT", "url": f"{MOCK_API_BASE}/licenses/mit"},
    {
        "key": "apache-2.0",
        "name": "Apache License 2.0",
        "spdx_id": "Apache-2.0",
        "url": f"{MOCK_API_BASE}/licenses/apache-2.0",
    },
    {
        "key": "gpl-3.0",
        "name": "GNU General Public License v3.0",
        "spdx_id": "GPL-3.0",
        "url": f"{MOCK_API_BASE}/licenses/gpl-3.0",
    },
    {
        "key": "bsd-3-clause",
        "name": "BSD 3-Clause \"New\" or \"Revised\" License",
        "spdx_id": "BSD-3-Clause",
        "url": f"{MOCK_API_BASE}/licenses/bsd-3-clause",
    },
    {"key": "unlicense", "name": "The Unlicense", "spdx_id": "Unlicense", "url": f"{MOCK_API_BASE}/licenses/unlicense"},
)

# Disjoint from synthetic user IDs in [-2_000_000_000, -1], so unknown emails never collide with a linked user.
UNKNOWN_MOCK_GITHUB_ID = -2_000_000_001

_FULL_NAME_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
_SEGMENT_RE = re.compile(r"^[A-Za-z0-9_.-]+$")
_REPO_QUALIFIER_RE = re.compile(r"\brepo:([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)")
_TITLE_QUALIFIER_RE = re.compile(r'"([^"]+)"\s+in:title')
_LABEL_QUALIFIER_RE = re.compile(r'\blabel:((?:"[^"]+",?)+)')
_QUOTED_VALUE_RE = re.compile(r'"([^"]+)"')


class MockRepoFixture(BaseModel):
    model_config = ConfigDict(extra="forbid")

    full_name: str
    default_branch: str = Field(default="main", min_length=1)
    private: bool = False
    html_url: str | None = None

    @field_validator("full_name")
    @classmethod
    def _check_full_name(cls, value: str) -> str:
        value = value.strip()
        if not _FULL_NAME_RE.match(value):
            raise ValueError("full_name must have the form '<owner>/<repo>'")
        return value


class MockIssueFixture(BaseModel):
    model_config = ConfigDict(extra="forbid")

    number: int = Field(ge=1)
    title: str = Field(min_length=1)
    labels: list[str] = Field(default_factory=list)
    created_at: str = "2026-01-01T00:00:00Z"
    comments: int = Field(default=0, ge=0)
    body: str | None = None
    html_url: str | None = None


class MockInstallationFixture(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Defaults to the entry's 1-based position when omitted.
    id: int | None = Field(default=None, ge=1)
    login: str = Field(min_length=1)
    avatar_url: str | None = None
    repository_selection: Literal["all", "selected"] = "all"
    target_type: Literal["Organization", "User"] = "Organization"
    # Omitted permissions make the owners endpoint report `can_create_repositories: null`.
    permissions: dict[str, str] | None = None


class MockCreateRepoBody(BaseModel):
    """Body of POST /user/repos and POST /orgs/{org}/repos, as the GitHub REST API accepts it."""

    model_config = ConfigDict(extra="ignore")

    name: str = Field(min_length=1)
    description: str | None = None
    private: bool = False
    auto_init: bool = False
    gitignore_template: str | None = None
    license_template: str | None = None


class MockGitHubFixture(BaseModel):
    model_config = ConfigDict(extra="forbid")

    repositories: list[MockRepoFixture] = Field(default_factory=list)
    labels: dict[str, list[str]] = Field(default_factory=dict)
    issues: dict[str, list[MockIssueFixture]] = Field(default_factory=dict)
    installations: list[MockInstallationFixture] = Field(default_factory=list)


class MockTreeEntry(BaseModel):
    model_config = ConfigDict(extra="ignore")

    path: str
    mode: str = "100644"
    type: str = "blob"
    content: str | None = None
    sha: str | None = None


class MockTreeBody(BaseModel):
    model_config = ConfigDict(extra="ignore")

    base_tree: str | None = None
    tree: list[MockTreeEntry] = Field(default_factory=list)


class MockCommitBody(BaseModel):
    model_config = ConfigDict(extra="ignore")

    message: str = ""
    tree: str
    parents: list[str] = Field(default_factory=list)


class MockRefBody(BaseModel):
    model_config = ConfigDict(extra="ignore")

    sha: str
    force: bool = False


class MockRenameBranchBody(BaseModel):
    model_config = ConfigDict(extra="ignore")

    new_name: str = Field(min_length=1)


@dataclass(frozen=True)
class PendingAuthCode:
    code: str
    code_challenge: str | None
    code_challenge_method: str
    redirect_uri: str
    expires_at: float


@dataclass(frozen=True)
class _MockIdentity:
    id: int
    login: str
    name: str | None
    avatar_url: str | None
    email: str


class _UnauthorizedError(Exception):
    """Raised when an API call to the simulator is missing a non-empty Bearer token."""


_pending_codes: dict[str, PendingAuthCode] = {}
_fixture_cache: dict[str, MockGitHubFixture] = {}
# Repositories created through POST /user/repos and POST /orgs/{org}/repos during this process.
_created_repos: dict[str, dict[str, Any]] = {}
# Simulated Git Data API state per "owner/repo": branch, head commit, tree and committed objects.
_repo_git: dict[str, dict[str, Any]] = {}


def parse_mock_fixture_file(path: str) -> MockGitHubFixture:
    """Reads and validates a JSON fixture file; raises ValueError with a clear message on any failure."""
    file_path = Path(path)
    try:
        raw = file_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ValueError(f"Cannot read mock_github_fixture '{path}': {exc}") from exc
    try:
        return MockGitHubFixture.model_validate_json(raw)
    except ValidationError as exc:
        raise ValueError(f"Invalid mock_github_fixture '{path}': {exc}") from exc


def load_mock_fixture() -> MockGitHubFixture:
    """Loads the active fixture configured in Settings (or an empty fixture when unset)."""
    path = get_settings().mock_github_fixture
    if not path:
        return MockGitHubFixture()
    cached = _fixture_cache.get(path)
    if cached is None:
        cached = parse_mock_fixture_file(path)
        _fixture_cache[path] = cached
    return cached


def reset_mock_state() -> None:
    """Clears in-memory OAuth codes, cached fixtures and repositories created during the process."""
    _pending_codes.clear()
    _fixture_cache.clear()
    _created_repos.clear()
    _repo_git.clear()


async def clear_mock_github_links(session_factory: Callable[[], AsyncSession]) -> int:
    """Drops temporary negative `github_id` links and mock authorizations when booting without the simulator.

    Preserves `User.status == ACTIVE` so Local Runners and PATs created during local simulation keep working,
    while allowing the next official GitHub sign-in to link the real positive `github_id` (FR-008, SC-004).
    """
    async with session_factory() as session:
        mock_users = list(await session.scalars(select(User).where(User.github_id < 0)))
        if not mock_users:
            return 0
        ids = [u.id for u in mock_users]
        await session.execute(sql_delete(GitHubAuthorization).where(GitHubAuthorization.user_id.in_(ids)))
        for user in mock_users:
            user.github_id = None
        await session.commit()
        return len(mock_users)


def _prune_expired_codes(now: float) -> None:
    expired = [key for key, item in _pending_codes.items() if item.expires_at <= now]
    for key in expired:
        _pending_codes.pop(key, None)


def _pkce_s256(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode("ascii", errors="ignore")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def _new_token_payload() -> dict[str, Any]:
    return {
        "access_token": f"ghu_mock_{secrets.token_urlsafe(18)}",
        "expires_in": 28800,
        "refresh_token": f"ghr_mock_{secrets.token_urlsafe(18)}",
        "refresh_token_expires_in": 15897600,
        "token_type": "bearer",
        "scope": "",
    }


def _require_bearer(request: Request) -> str:
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise _UnauthorizedError()
    return token.strip()


def _paginate[T](items: list[T], page: int, per_page: int) -> list[T]:
    safe_page = max(1, page)
    safe_size = max(1, per_page)
    start = (safe_page - 1) * safe_size
    return items[start : start + safe_size]


def _repo_dict(full_name: str, *, default_branch: str = "main", private: bool = False, html_url: str | None = None) -> dict[str, Any]:
    owner, _, _ = full_name.partition("/")
    return {
        "full_name": full_name,
        "html_url": html_url or f"https://github.com/{full_name}",
        "default_branch": default_branch or "main",
        "private": private,
        "owner": {"login": owner},
    }


async def _collect_repositories() -> dict[str, dict[str, Any]]:
    repos: dict[str, dict[str, Any]] = {}
    async with db.session() as session:
        links = list(
            await session.scalars(
                select(ProjectRepository)
                .join(Project, Project.id == ProjectRepository.project_id)
                .where(ProjectRepository.unlinked_at.is_(None))
                .order_by(Project.created_at.asc(), ProjectRepository.position, ProjectRepository.created_at)
            )
        )
    for link in links:
        try:
            owner, repo = parse_repo_url(link.repo_url)
        except ValueError:
            continue
        full_name = f"{owner}/{repo}"
        key = full_name.lower()
        if key not in repos:
            repos[key] = _repo_dict(full_name, default_branch=link.default_branch)

    fixture = load_mock_fixture()
    for entry in fixture.repositories:
        repos[entry.full_name.lower()] = _repo_dict(
            entry.full_name,
            default_branch=entry.default_branch,
            private=entry.private,
            html_url=entry.html_url,
        )
    # Created last: a repository created during this process shadows a fixture with the same name.
    repos.update(_created_repos)
    return repos


def _git_state(full_name: str) -> dict[str, Any]:
    """Simulated branch/commit state, created lazily for repositories that only exist as fixtures."""
    key = full_name.lower()
    state = _repo_git.get(key)
    if state is None:
        state = {
            "branch": "main",
            "head_sha": f"mock-commit-{secrets.token_hex(8)}",
            "tree_sha": f"mock-tree-{secrets.token_hex(8)}",
            "commits": {},
            "trees": {},
        }
        _repo_git[key] = state
    return state


def _known_repository(full_name: str) -> dict[str, Any] | None:
    return _created_repos.get(full_name.lower())


def _created_repository(owner: str, name: str, body: MockCreateRepoBody) -> dict[str, Any]:
    full_name = f"{owner}/{name}"
    return _repo_dict(full_name, private=body.private)


DEFAULT_MOCK_ORGANIZATION = "mock-org"
DEFAULT_MOCK_INSTALLATION_PERMISSIONS: dict[str, str] = {
    "administration": "write",
    "contents": "write",
    "issues": "read",
    "metadata": "read",
}


def _fixture_installation_payloads() -> list[dict[str, Any]]:
    fixture = load_mock_fixture()
    if not fixture.installations:
        return [
            {
                "id": 1,
                "account": {"login": DEFAULT_MOCK_ORGANIZATION, "avatar_url": None, "type": "Organization"},
                "target_type": "Organization",
                "repository_selection": "all",
                "permissions": dict(DEFAULT_MOCK_INSTALLATION_PERMISSIONS),
            }
        ]
    payloads: list[dict[str, Any]] = []
    for index, entry in enumerate(fixture.installations):
        payload: dict[str, Any] = {
            "id": entry.id if entry.id is not None else index + 1,
            "account": {
                "login": entry.login,
                "avatar_url": entry.avatar_url,
                "type": entry.target_type,
            },
            "target_type": entry.target_type,
            "repository_selection": entry.repository_selection,
        }
        if entry.permissions is not None:
            payload["permissions"] = dict(entry.permissions)
        payloads.append(payload)
    return payloads


def _mock_installation_logins() -> set[str]:
    return {
        str(payload["account"]["login"]).lower()
        for payload in _fixture_installation_payloads()
        if payload["target_type"] == "Organization"
    }


async def _create_mock_repo(owner: str, body: MockCreateRepoBody) -> Response:
    """Answer POST /user/repos or POST /orgs/{org}/repos with GitHub's status codes and duplicate body."""
    name = body.name.strip()
    if not _SEGMENT_RE.match(name):
        return JSONResponse(
            {"message": "Repository creation failed.", "errors": [{"field": "name", "code": "invalid"}]},
            status_code=422,
        )
    known = await _collect_repositories()
    full_name = f"{owner}/{name}"
    if full_name.lower() in known:
        return JSONResponse(
            {
                "message": "Repository creation failed.",
                "errors": [
                    {
                        "resource": "Repository",
                        "field": "name",
                        "code": "custom",
                        "message": "name already exists on this account",
                    }
                ],
            },
            status_code=422,
        )
    repo = _created_repository(owner, name, body)
    _created_repos[full_name.lower()] = repo
    _git_state(full_name)
    return JSONResponse(repo, status_code=201)


def _fixture_labels_for(full_name_lower: str) -> list[str]:
    fixture = load_mock_fixture()
    seen: set[str] = set()
    ordered: list[str] = []
    for key, names in fixture.labels.items():
        if key.strip().lower() == full_name_lower:
            for name in names:
                if name not in seen:
                    seen.add(name)
                    ordered.append(name)
    for key, issues in fixture.issues.items():
        if key.strip().lower() == full_name_lower:
            for issue in issues:
                for label in issue.labels:
                    if label not in seen:
                        seen.add(label)
                        ordered.append(label)
    return ordered


def _fixture_issues_for(full_name_lower: str | None) -> list[tuple[str, MockIssueFixture]]:
    fixture = load_mock_fixture()
    collected: list[tuple[str, MockIssueFixture]] = []
    for key, issues in fixture.issues.items():
        normalized = key.strip()
        if full_name_lower is None or normalized.lower() == full_name_lower:
            for issue in issues:
                collected.append((normalized, issue))
    return collected


async def _resolve_identity() -> _MockIdentity:
    settings = get_settings()
    async with db.session() as session:
        if settings.mock_github_email is not None:
            target_email = settings.mock_github_email
            user = await session.scalar(select(User).where(User.email == target_email))
        else:
            target_email = settings.root_admin_email
            user = await session.scalar(select(User).where(User.is_root.is_(True)))
            if user is None:
                user = await session.scalar(select(User).where(User.email == target_email))

        if user is None:
            local_part = target_email.split("@", 1)[0] or "unknown"
            return _MockIdentity(
                id=UNKNOWN_MOCK_GITHUB_ID,
                login=local_part,
                name=None,
                avatar_url=None,
                email=target_email,
            )

        github_id = user.github_id if user.github_id is not None else -(user.id.int % 2_000_000_000 + 1)
        login = user.github_login or (user.email.split("@", 1)[0] or "local-user")
        name = user.name if (user.github_id is not None and user.github_id > 0) else (user.name or "Local User")
        return _MockIdentity(
            id=github_id,
            login=login,
            name=name,
            avatar_url=user.avatar_url,
            email=user.email,
        )


def _build_app() -> FastAPI:
    app = FastAPI(openapi_url=None, docs_url=None, redoc_url=None)

    @app.exception_handler(_UnauthorizedError)
    async def _unauthorized_handler(_: Request, __: _UnauthorizedError) -> JSONResponse:
        return JSONResponse({"message": "Requires authentication"}, status_code=401)

    # GitHub answers these without a token; the repository-options catalog reads them anonymously (D5).
    @app.get("/gitignore/templates")
    async def list_gitignore_templates() -> list[str]:
        return list(MOCK_GITIGNORE_TEMPLATES)

    @app.get("/licenses")
    async def list_licenses() -> list[dict[str, str]]:
        return [dict(item) for item in MOCK_LICENSES]

    @app.get("/login/oauth/authorize")
    async def authorize(
        client_id: str = "",
        redirect_uri: str = "",
        state: str = "",
        code_challenge: str | None = None,
        code_challenge_method: str = "S256",
    ) -> Response:
        settings = get_settings()
        if not client_id.strip() or not state.strip() or redirect_uri != settings.github_redirect_uri:
            return JSONResponse({"error": "invalid_request"}, status_code=400)
        if code_challenge is not None and code_challenge_method != "S256":
            return JSONResponse({"error": "invalid_request"}, status_code=400)

        now = time.monotonic()
        _prune_expired_codes(now)
        code = f"gho_mock_code_{secrets.token_urlsafe(18)}"
        _pending_codes[code] = PendingAuthCode(
            code=code,
            code_challenge=code_challenge,
            code_challenge_method=code_challenge_method,
            redirect_uri=redirect_uri,
            expires_at=now + OAUTH_TTL_SECONDS,
        )
        query = urlencode({"code": code, "state": state})
        return RedirectResponse(f"{redirect_uri}?{query}", status_code=302)

    @app.post("/login/oauth/access_token")
    async def access_token(request: Request) -> JSONResponse:
        form = await request.form()
        grant_type = str(form.get("grant_type") or "").strip()
        if grant_type == "refresh_token":
            refresh_token = str(form.get("refresh_token") or "").strip()
            if not refresh_token:
                return JSONResponse({"error": "bad_verification_code"}, status_code=200)
            return JSONResponse(_new_token_payload(), status_code=200)

        code = str(form.get("code") or "").strip()
        if not code:
            return JSONResponse({"error": "bad_verification_code"}, status_code=200)

        now = time.monotonic()
        _prune_expired_codes(now)
        pending = _pending_codes.pop(code, None)
        if pending is None or pending.expires_at <= now:
            return JSONResponse({"error": "bad_verification_code"}, status_code=200)

        redirect_uri = str(form.get("redirect_uri") or "")
        if redirect_uri != pending.redirect_uri:
            return JSONResponse({"error": "bad_verification_code"}, status_code=200)

        if pending.code_challenge:
            verifier = str(form.get("code_verifier") or "")
            if not verifier or not secrets.compare_digest(_pkce_s256(verifier), pending.code_challenge):
                return JSONResponse({"error": "bad_verification_code"}, status_code=200)

        return JSONResponse(_new_token_payload(), status_code=200)

    @app.get("/user", dependencies=[Depends(_require_bearer)])
    async def get_user() -> dict[str, Any]:
        identity = await _resolve_identity()
        return {
            "id": identity.id,
            "login": identity.login,
            "name": identity.name,
            "avatar_url": identity.avatar_url,
        }

    @app.get("/user/emails", dependencies=[Depends(_require_bearer)])
    async def get_emails() -> list[dict[str, Any]]:
        identity = await _resolve_identity()
        return [{"email": identity.email, "verified": True, "primary": True}]

    @app.get("/user/installations", dependencies=[Depends(_require_bearer)])
    async def list_installations(page: int = 1, per_page: int = 100) -> dict[str, Any]:
        all_items = _fixture_installation_payloads()
        items = _paginate(all_items, page, per_page)
        return {"total_count": len(all_items), "installations": items}

    @app.get("/user/installations/{installation_id}/repositories", dependencies=[Depends(_require_bearer)])
    async def list_installation_repositories(
        installation_id: int, page: int = 1, per_page: int = 100
    ) -> dict[str, Any]:
        _ = installation_id
        repos = sorted((await _collect_repositories()).values(), key=lambda r: str(r["full_name"]).lower())
        return {"total_count": len(repos), "repositories": _paginate(repos, page, per_page)}

    @app.get("/repos/{owner}/{repo}", dependencies=[Depends(_require_bearer)])
    async def get_repo(owner: str, repo: str) -> Response:
        clean_repo = repo.removesuffix(".git")
        if not _SEGMENT_RE.match(owner) or not clean_repo or not _SEGMENT_RE.match(clean_repo):
            return JSONResponse({"message": "Not Found"}, status_code=404)
        known = await _collect_repositories()
        full_name = f"{owner}/{clean_repo}"
        found = known.get(full_name.lower())
        return JSONResponse(found if found is not None else _repo_dict(full_name), status_code=200)

    @app.delete("/repos/{owner}/{repo}", dependencies=[Depends(_require_bearer)])
    async def delete_repo(owner: str, repo: str) -> Response:
        """Deletes a repository created during this process, compensating a failed provisioning (#338).

        A fixture/DB repository is never touched (D15): only repositories created by the simulator are removed.
        """
        clean_repo = repo.removesuffix(".git")
        if not _SEGMENT_RE.match(owner) or not clean_repo or not _SEGMENT_RE.match(clean_repo):
            return JSONResponse({"message": "Not Found"}, status_code=404)
        key = f"{owner}/{clean_repo}".lower()
        if key not in _created_repos:
            return JSONResponse({"message": "Not Found"}, status_code=404)
        _created_repos.pop(key, None)
        _repo_git.pop(key, None)
        return Response(status_code=204)

    @app.get("/repos/{owner}/{repo}/labels", dependencies=[Depends(_require_bearer)])
    async def list_labels(owner: str, repo: str, page: int = 1, per_page: int = 100) -> list[dict[str, str]]:
        clean_repo = repo.removesuffix(".git")
        labels = [{"name": name} for name in _fixture_labels_for(f"{owner}/{clean_repo}".lower())]
        return _paginate(labels, page, per_page)

    @app.get("/search/issues", dependencies=[Depends(_require_bearer)])
    async def search_issues(
        q: str = "",
        sort: str = "created",
        order: str = "desc",
        per_page: int = 30,
        page: int = 1,
    ) -> dict[str, Any]:
        _ = sort
        repo_match = _REPO_QUALIFIER_RE.search(q)
        repo_key = repo_match.group(1).lower() if repo_match else None
        title_match = _TITLE_QUALIFIER_RE.search(q)
        term = title_match.group(1).lower() if title_match else ""
        label_match = _LABEL_QUALIFIER_RE.search(q)
        required_labels = (
            {m.lower() for m in _QUOTED_VALUE_RE.findall(label_match.group(1))} if label_match else set()
        )

        matched: list[tuple[str, MockIssueFixture]] = []
        for repo_name, issue in _fixture_issues_for(repo_key):
            if term and term not in issue.title.lower():
                continue
            if required_labels and not required_labels.issubset({lbl.lower() for lbl in issue.labels}):
                continue
            matched.append((repo_name, issue))

        matched.sort(key=lambda pair: (pair[1].created_at, pair[1].number), reverse=(order != "asc"))
        page_slice = _paginate(matched, page, per_page)
        items = [
            {
                "number": issue.number,
                "title": issue.title,
                "html_url": issue.html_url or f"https://github.com/{repo_name}/issues/{issue.number}",
                "labels": [{"name": lbl} for lbl in issue.labels],
                "created_at": issue.created_at,
                "comments": issue.comments,
                "body": issue.body,
            }
            for repo_name, issue in page_slice
        ]
        return {"total_count": len(matched), "incomplete_results": False, "items": items}

    @app.post("/user/repos", dependencies=[Depends(_require_bearer)])
    async def create_user_repo(body: MockCreateRepoBody) -> Response:
        identity = await _resolve_identity()
        return await _create_mock_repo(identity.login, body)

    @app.post("/orgs/{org}/repos", dependencies=[Depends(_require_bearer)])
    async def create_org_repo(org: str, body: MockCreateRepoBody) -> Response:
        if org.lower() not in _mock_installation_logins():
            return JSONResponse({"message": "Resource not accessible by integration"}, status_code=403)
        return await _create_mock_repo(org, body)

    @app.get("/repos/{owner}/{repo}/git/ref/heads/{branch:path}", dependencies=[Depends(_require_bearer)])
    async def get_git_ref(owner: str, repo: str, branch: str) -> Response:
        clean_repo = repo.removesuffix(".git")
        if not _SEGMENT_RE.match(owner) or not _SEGMENT_RE.match(clean_repo):
            return JSONResponse({"message": "Not Found"}, status_code=404)
        state = _git_state(f"{owner}/{clean_repo}")
        if branch != state["branch"]:
            return JSONResponse({"message": "Not Found"}, status_code=404)
        return JSONResponse(
            {
                "ref": f"refs/heads/{branch}",
                "object": {"sha": state["head_sha"], "type": "commit"},
            }
        )

    @app.get("/repos/{owner}/{repo}/git/commits/{sha}", dependencies=[Depends(_require_bearer)])
    async def get_git_commit(owner: str, repo: str, sha: str) -> Response:
        state = _git_state(f"{owner}/{repo.removesuffix('.git')}")
        commit = state["commits"].get(sha)
        tree = commit["tree"] if commit is not None else (state["tree_sha"] if sha == state["head_sha"] else None)
        if tree is None:
            return JSONResponse({"message": "Not Found"}, status_code=404)
        return JSONResponse({"sha": sha, "tree": {"sha": tree}, "message": commit["message"] if commit else ""})

    @app.post("/repos/{owner}/{repo}/git/trees", dependencies=[Depends(_require_bearer)])
    async def create_git_tree(owner: str, repo: str, body: MockTreeBody) -> Response:
        state = _git_state(f"{owner}/{repo.removesuffix('.git')}")
        entries = [entry.model_dump(exclude_none=True) for entry in body.tree]
        sha = f"mock-tree-{secrets.token_hex(8)}"
        state["trees"][sha] = entries
        return JSONResponse({"sha": sha, "tree": entries}, status_code=201)

    @app.get("/repos/{owner}/{repo}/git/trees/{sha}", dependencies=[Depends(_require_bearer)])
    async def get_git_tree(owner: str, repo: str, sha: str) -> Response:
        state = _git_state(f"{owner}/{repo.removesuffix('.git')}")
        entries = state["trees"].get(sha)
        if entries is None:
            if sha != state["tree_sha"]:
                return JSONResponse({"message": "Not Found"}, status_code=404)
            entries = []
        return JSONResponse({"sha": sha, "tree": entries})

    @app.post("/repos/{owner}/{repo}/git/commits", dependencies=[Depends(_require_bearer)])
    async def create_git_commit(owner: str, repo: str, body: MockCommitBody) -> Response:
        state = _git_state(f"{owner}/{repo.removesuffix('.git')}")
        sha = f"mock-commit-{secrets.token_hex(8)}"
        state["commits"][sha] = {"tree": body.tree, "message": body.message, "parents": body.parents}
        return JSONResponse(
            {
                "sha": sha,
                "tree": {"sha": body.tree},
                "parents": [{"sha": parent} for parent in body.parents],
            },
            status_code=201,
        )

    @app.patch("/repos/{owner}/{repo}/git/refs/heads/{branch:path}", dependencies=[Depends(_require_bearer)])
    async def update_git_ref(owner: str, repo: str, branch: str, body: MockRefBody) -> Response:
        state = _git_state(f"{owner}/{repo.removesuffix('.git')}")
        if branch != state["branch"]:
            return JSONResponse({"message": "Not Found"}, status_code=404)
        commit = state["commits"].get(body.sha)
        if commit is None and body.sha != state["head_sha"]:
            return JSONResponse({"message": "Object does not exist"}, status_code=422)
        state["head_sha"] = body.sha
        if commit is not None:
            state["tree_sha"] = commit["tree"]
        return JSONResponse(
            {"ref": f"refs/heads/{branch}", "object": {"sha": body.sha, "type": "commit"}}
        )

    @app.post("/repos/{owner}/{repo}/branches/{branch:path}/rename", dependencies=[Depends(_require_bearer)])
    async def rename_branch(owner: str, repo: str, branch: str, body: MockRenameBranchBody) -> Response:
        state = _git_state(f"{owner}/{repo.removesuffix('.git')}")
        if branch != state["branch"]:
            return JSONResponse({"message": "Branch not found"}, status_code=404)
        new_name = body.new_name.strip()
        if not new_name:
            return JSONResponse({"message": "Validation Failed"}, status_code=422)
        state["branch"] = new_name
        return JSONResponse({"name": new_name, "commit": {"sha": state["head_sha"]}})

    return app


_mock_app = _build_app()


def get_mock_github_app() -> FastAPI:
    return _mock_app
