"""Open issues of a project's repository, read through GitHub's search (ADRs D1, D2 and D3).

The repository always comes from the project: the client only picks the page and the filters, and
what it sends goes between quotes, after the project's own scope.
"""

from collections.abc import Sequence
from dataclasses import asdict

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.current_user import CurrentUser
from app.schemas.github import GitHubIssueList, GitHubIssueRead
from app.services import github_auth
from app.services.github_client import ISSUES_PAGE_SIZE, SearchOrder, get_github_client
from app.services.repo_access import parse_repo_url

# GitHub's search serves at most this many results, whatever `total_count` says.
SEARCH_LIMIT = 1000
MAX_PAGE = -(-SEARCH_LIMIT // ISSUES_PAGE_SIZE)
# GitHub refuses search text of 256 characters or more; qualifiers such as `label:` do not count.
MAX_TERM_LENGTH = 128
MAX_FILTER_LABELS = 10
MAX_LABEL_LENGTH = 100


def _unquoted(value: str) -> str:
    """Drops what could close the quotes around a value and turn the rest of it into qualifiers."""
    return value.replace('"', "").replace("\\", "").strip()


def build_query(owner: str, repo: str, term: str = "", labels: Sequence[str] = ()) -> str:
    parts = [f"repo:{owner}/{repo} is:issue is:open"]
    if title := _unquoted(term):
        parts.append(f'"{title}" in:title')
    if names := [f'"{name}"' for name in map(_unquoted, labels) if name]:
        parts.append(f"label:{','.join(names)}")
    return " ".join(parts)


def next_page(page: int, item_count: int, total_count: int) -> int | None:
    if item_count > 0 and page * ISSUES_PAGE_SIZE < min(total_count, SEARCH_LIMIT):
        return page + 1
    return None


async def list_issues(
    session: AsyncSession,
    user: CurrentUser,
    repo_url: str,
    page: int,
    term: str = "",
    labels: Sequence[str] = (),
    order: SearchOrder = "desc",
) -> GitHubIssueList:
    owner, repo = parse_repo_url(repo_url)
    client = get_github_client()
    query = build_query(owner, repo, term, labels)
    found = await github_auth.call_as(session, user.id, lambda token: client.search_issues(token, query, page, order))
    return GitHubIssueList(
        items=[GitHubIssueRead(**asdict(issue)) for issue in found.items],
        next_page=next_page(page, len(found.items), found.total_count),
        truncated=found.total_count > SEARCH_LIMIT or found.incomplete_results,
    )
