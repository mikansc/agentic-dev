"""Repositories the user can pick for a project (contracts/github-repos-api.md)."""

from dataclasses import asdict

from fastapi import APIRouter

from app.api.deps import SessionDep
from app.core.current_user import CurrentUserDep
from app.schemas.github import GitHubRepositoryList, GitHubRepositoryRead
from app.services import github_auth
from app.services.github_client import GitHubRepo, get_github_client, install_url

router = APIRouter(prefix="/github", tags=["github"])

# More than this is cut and flagged; a search on GitHub's side can come later (research R7).
MAX_REPOSITORIES = 1000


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
