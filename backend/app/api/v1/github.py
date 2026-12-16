"""Repositories the user can pick for a project (contracts/github-repos-api.md)."""

from dataclasses import asdict

from fastapi import APIRouter

from app.api.deps import SessionDep
from app.core.current_user import CurrentUserDep
from app.schemas.github import (
    GitHubOrganizationOwner,
    GitHubOwnerList,
    GitHubPersonalOwner,
    GitHubRepositoryList,
    GitHubRepositoryRead,
    GitHubRepoOptions,
)
from app.schemas.personal_token import as_utc
from app.services import github_auth, github_pat, repo_options
from app.services.errors import GitHubAuthorizationRequiredError
from app.services.github_client import GitHubInstallation, GitHubRepo, get_github_client, install_url

router = APIRouter(prefix="/github", tags=["github"])

# More than this is cut and flagged; a search on GitHub's side can come later (research R7).
MAX_REPOSITORIES = 1000


@router.get("/repo-options", response_model=GitHubRepoOptions)
async def list_repo_options() -> GitHubRepoOptions:
    """`.gitignore` templates and licenses accepted when creating a repository (RF-02, D5).

    The catalog comes from GitHub without a token, cached for 24h per process; when GitHub is unavailable
    or rate-limits the anonymous request, a curated fallback is returned with `source: "fallback"`.
    """
    return await repo_options.get_repo_options()


@router.get("/repositories", response_model=GitHubRepositoryList)
async def list_repositories(user: CurrentUserDep, session: SessionDep) -> GitHubRepositoryList:
    """Repositories of the App's installations that the user can access. Not cached: the picker's
    refresh button must show an installation made a moment ago."""
    client = get_github_client()

    async def collect(token: str) -> tuple[list[GitHubRepo], bool]:
        found: dict[str, GitHubRepo] = {}
        for installation in await client.list_installation_ids(token):
            left = MAX_REPOSITORIES + 1 - len(found)
            for repo in await client.list_installation_repos(token, installation, limit=left):
                found[repo.full_name.lower()] = repo
            if len(found) > MAX_REPOSITORIES:
                break
        repos = sorted(found.values(), key=lambda r: r.full_name.lower())
        return repos[:MAX_REPOSITORIES], len(repos) > MAX_REPOSITORIES

    repos, truncated = await github_auth.call_as(session, user.id, collect)
    return GitHubRepositoryList(
        repositories=[GitHubRepositoryRead(**asdict(repo)) for repo in repos],
        install_url=install_url(),
        truncated=truncated,
    )


@router.get("/owners", response_model=GitHubOwnerList)
async def list_owners(user: CurrentUserDep, session: SessionDep) -> GitHubOwnerList:
    """The personal account (with PAT status) and the organizations where the App is installed.

    Without a usable GitHub authorization the personal account stays visible and
    `github_authorization_required` asks the UI to reauthorize; GitHub 5xx stays 503.
    """
    pat = await github_pat.read(session, user.id)
    client = get_github_client()
    installations: list[GitHubInstallation] = []
    authorization_required = False
    try:
        installations = await github_auth.call_as(session, user.id, client.list_installations)
    except GitHubAuthorizationRequiredError:
        authorization_required = True

    organizations = sorted(
        (
            GitHubOrganizationOwner(
                login=installation.login,
                avatar_url=installation.avatar_url,
                repository_selection=installation.repository_selection,
                can_create_repositories=installation.can_create_repositories,
            )
            for installation in installations
            if installation.target_type == "Organization"
        ),
        key=lambda owner: owner.login.casefold(),
    )
    return GitHubOwnerList(
        personal=GitHubPersonalOwner(
            login=user.github_login,
            pat_configured=pat.configured,
            pat_updated_at=as_utc(pat.updated_at) if pat.updated_at is not None else None,
        ),
        organizations=organizations,
        install_url=install_url(),
        github_authorization_required=authorization_required,
    )
