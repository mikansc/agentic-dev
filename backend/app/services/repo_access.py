"""Whether a user can see a project's repository through the GitHub App (research R7, FR-028, FR-029).

Creating a project (or pointing one at another repository) requires access and fails otherwise. Opening a
project only asks, never fails, and remembers the answer for a few minutes per user and repository.
"""

import time
import uuid
from typing import Literal

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.current_user import CurrentUser
from app.models import Project
from app.schemas.project import GITHUB_URL_RE
from app.services import github_auth
from app.services.errors import (
    GitHubAuthorizationRequiredError,
    GitHubUnavailableError,
    NotFoundError,
    RepoAccessDeniedError,
)
from app.services.github_client import GitHubRepo, get_github_client

Access = Literal["granted", "denied", "unknown"]
CACHE_SECONDS = 300
# (user, "owner/repo") -> (answer, monotonic expiry). Per process: correct with the single worker (ADR-0009).
_cache: dict[tuple[uuid.UUID, str], tuple[Access, float]] = {}


def parse_repo_url(url: str) -> tuple[str, str]:
    """(owner, repo) of a GitHub URL already accepted by the project schemas."""
    match = GITHUB_URL_RE.match(url.strip())
    if match is None:
        raise ValueError("not a GitHub repository URL")
    path = url.strip()[match.end(1) :].rstrip("/")
    owner, _, repo = path.partition("/")
    return owner, repo.removesuffix(".git")


async def _lookup(session: AsyncSession, user: CurrentUser, repo_url: str) -> GitHubRepo | None:
    owner, repo = parse_repo_url(repo_url)
    client = get_github_client()
    return await github_auth.call_as(session, user.id, lambda token: client.get_repo(token, owner, repo))


async def require_access(session: AsyncSession, user: CurrentUser, repo_url: str) -> GitHubRepo:
    """The repository as GitHub describes it; refuses when the user cannot see it (FR-028)."""
    repo = await _lookup(session, user, repo_url)
    if repo is None:
        raise RepoAccessDeniedError("You do not have access to this repository on GitHub")
    _remember(user.id, repo_url, "granted")
    return repo


def _key(user_id: uuid.UUID, repo_url: str) -> tuple[uuid.UUID, str]:
    owner, repo = parse_repo_url(repo_url)
    return user_id, f"{owner}/{repo}".lower()


def _remember(user_id: uuid.UUID, repo_url: str, access: Access) -> None:
    _cache[_key(user_id, repo_url)] = (access, time.monotonic() + CACHE_SECONDS)


async def check_access(session: AsyncSession, user: CurrentUser, repo_url: str) -> Access:
    """`unknown` whenever GitHub cannot answer for this user: the warning is only shown on `denied`."""
    cached = _cache.get(_key(user.id, repo_url))
    if cached is not None and cached[1] > time.monotonic():
        return cached[0]
    try:
        access: Access = "granted" if await _lookup(session, user, repo_url) is not None else "denied"
    except (GitHubAuthorizationRequiredError, GitHubUnavailableError):
        # Not cached: the next look should try again.
        return "unknown"
    _remember(user.id, repo_url, access)
    return access


DISPATCH_DENIED = (
    "Você não tem acesso a este repositório no GitHub. Peça acesso ao repositório para disparar agentes neste projeto"
)


async def require_dispatch_access(session: AsyncSession, user: CurrentUser, project_id: uuid.UUID) -> None:
    """Refuses a dispatch by a user GitHub says cannot see the project's repository (D2). Only `denied`
    blocks: `unknown` (no GitHub authorization, GitHub down) lets the job go."""
    project = await session.get(Project, project_id)
    if project is None:
        raise NotFoundError("Project not found")
    if await check_access(session, user, project.repo_url) == "denied":
        raise RepoAccessDeniedError(DISPATCH_DENIED)


def clear_cache() -> None:
    _cache.clear()
