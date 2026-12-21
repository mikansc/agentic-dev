"""Whether a user can see a project's repository through the GitHub App (research R7, FR-028, FR-029).

Creating a project (or pointing one at another repository) requires access and fails otherwise. Opening a
project only asks, never fails, and remembers the answer for a few minutes per user and repository.
"""

import asyncio
import logging
import time
import uuid
from collections.abc import Sequence
from typing import Literal

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.current_user import CurrentUser
from app.models import AuditEventType, Project, ProjectRepository
from app.schemas.github import RepositoryAccess, RepositoryAccessItem
from app.schemas.project import GITHUB_URL_RE
from app.services import audit, github_auth
from app.services.errors import (
    GitHubAuthorizationRequiredError,
    GitHubUnavailableError,
    NotFoundError,
    RepoAccessDeniedError,
)
from app.services.github_client import GitHubRepo, get_github_client

logger = logging.getLogger(__name__)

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


def remember_access(user_id: uuid.UUID, repo_url: str, access: Access = "granted") -> None:
    """Prefills the per-process cache when the App has just seen a newly created repository (D15, D21)."""
    _remember(user_id, repo_url, access)


async def _resolve_access(session: AsyncSession, user: CurrentUser, repo_url: str) -> Access:
    """`granted`/`denied` (remembered a few minutes) or `unknown` when GitHub cannot answer (down, rate limit).

    A user without a stored GitHub authorization raises GitHubAuthorizationRequiredError: it is the user's
    own, lasting state, not a GitHub outage, and it is never cached, so signing in again counts at once.
    """
    cached = _cache.get(_key(user.id, repo_url))
    if cached is not None and cached[1] > time.monotonic():
        return cached[0]
    try:
        access: Access = "granted" if await _lookup(session, user, repo_url) is not None else "denied"
    except GitHubUnavailableError:
        # Not cached: the next look should try again.
        return "unknown"
    _remember(user.id, repo_url, access)
    return access


async def check_access(session: AsyncSession, user: CurrentUser, repo_url: str) -> Access:
    """`unknown` whenever GitHub cannot answer for this user: the warning is only shown on `denied`."""
    try:
        return await _resolve_access(session, user, repo_url)
    except GitHubAuthorizationRequiredError:
        return "unknown"


async def check_project_access(
    session: AsyncSession, user: CurrentUser, repositories: Sequence[ProjectRepository]
) -> RepositoryAccess:
    """Checks all active repositories in parallel and returns the aggregate access and per-repo statuses."""
    accesses = list(await asyncio.gather(*(check_access(session, user, link.repo_url) for link in repositories)))
    items = [
        RepositoryAccessItem(repo_url=link.repo_url, label=link.label, access=access)
        for link, access in zip(repositories, accesses, strict=True)
    ]
    aggregate: Access = "denied" if "denied" in accesses else "unknown" if "unknown" in accesses else "granted"
    return RepositoryAccess(access=aggregate, repositories=items)


DISPATCH_DENIED = (
    "Você não tem acesso a este repositório no GitHub. Peça acesso ao repositório para disparar agentes neste projeto"
)
DISPATCH_SIGN_IN = "Sua autorização do GitHub não está mais válida. Entre com o GitHub de novo para disparar agentes"


async def _dispatch_access(session: AsyncSession, user: CurrentUser, repo_url: str) -> Access:
    """What GitHub says of the user and the repository at a dispatch; refuses a user without a GitHub
    authorization, even when an earlier `granted` is still cached (a 401 elsewhere may have dropped it)."""
    if not await github_auth.has_authorization(session, user.id):
        raise GitHubAuthorizationRequiredError(DISPATCH_SIGN_IN)
    try:
        return await _resolve_access(session, user, repo_url)
    except GitHubAuthorizationRequiredError:
        raise GitHubAuthorizationRequiredError(DISPATCH_SIGN_IN) from None


async def require_dispatch_access(
    session: AsyncSession, user: CurrentUser, project_id: uuid.UUID, *, action: str = "dispatch"
) -> None:
    """Refuses a dispatch by a user who cannot see all active repositories of the project on GitHub (D6):
    `denied`, or no GitHub authorization stored (revoked App, or a 401 that dropped it). Only a GitHub
    outage (`unknown`) lets the job go.

    Called by every route a person dispatches from (the MCP tools call the same routes). The steps that follow
    on their own (auto-advance, queue drain, epic jobs after an approval) keep `requested_by_id` and are not
    checked again: the access was checked when that person dispatched."""
    project = await session.get(Project, project_id)
    if project is None:
        raise NotFoundError("Project not found")
    from app.services import project_repositories as repository_service

    repositories = await repository_service.active_repositories(session, project_id)
    results = await asyncio.gather(
        *(_dispatch_access(session, user, repo.repo_url) for repo in repositories),
        return_exceptions=True,
    )
    for result in results:
        if isinstance(result, BaseException):
            raise result
    accesses = [result for result in results if not isinstance(result, BaseException)]
    denied = [
        {"repo_url": repo.repo_url, "label": repo.label}
        for repo, access in zip(repositories, accesses, strict=True)
        if access == "denied"
    ]
    if denied:
        labels = ", ".join(item["label"] for item in denied)
        details = {
            "project_id": str(project_id),
            "project_name": project.name,
            "action": action,
            "repositories": denied,
        }
        audit.record(
            session,
            AuditEventType.DISPATCH_ACCESS_DENIED,
            actor_id=user.id,
            details=details,
        )
        await session.commit()
        # Stable name first, then key=value fields, so the formatted line carries the project, actor, action
        # and denied repositories (the backend has no formatter that prints `extra`).
        logger.warning(
            "dispatch_access_denied project_id=%s project_name=%r actor_id=%s action=%s repositories=%s",
            project_id,
            project.name,
            user.id,
            action,
            ",".join(item["repo_url"] for item in denied),
            extra={
                "event": "dispatch_access_denied",
                "actor_id": str(user.id),
                **details,
            },
        )
        raise RepoAccessDeniedError(
            f"Você não tem acesso no GitHub a: {labels}. Peça acesso a esses repositórios para disparar agentes neste projeto",
            repositories=denied,
        )


def clear_cache() -> None:
    _cache.clear()
