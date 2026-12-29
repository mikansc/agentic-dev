"""The GitHub client maps caller-side refusals to actionable errors instead of `503 github_unavailable`.

A 422 for a payload GitHub rejects and a 403 for a personal token without permission are the user's
configuration problem, not a GitHub outage (D13, D14). A 403/404 for an organization still means the App
installation lacks permissions (D22), except for the branch of a repository created a moment ago: `auto_init`
publishes it some seconds later, so a missing branch is a repository that is not ready (#489). GitHub is mocked
with respx.
"""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from typing import Any

import httpx
import pytest
import respx

from app.services.errors import (
    GitHubAppPermissionError,
    GitHubPatPermissionError,
    GitHubUnavailableError,
    ValidationFailed,
)
from app.services import github_client
from app.services.github_client import GitHubClient

pytestmark = pytest.mark.real_github

API = "https://api.github.com"
FILES = {"README.md": "# Widgets\n"}


@pytest.fixture
def github() -> Iterator[respx.MockRouter]:
    with respx.mock(assert_all_called=False) as router:
        yield router


@pytest.fixture
def recorded_waits(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """The client's waits between ref reads, recorded instead of slept."""
    waits: list[float] = []

    async def no_wait(delay: float) -> None:
        waits.append(delay)

    monkeypatch.setattr(github_client.asyncio, "sleep", no_wait)
    return waits


def git_write_routes(github: respx.MockRouter, full_name: str) -> None:
    github.get(f"{API}/repos/{full_name}/git/commits/commit-base").mock(
        return_value=httpx.Response(200, json={"sha": "commit-base", "tree": {"sha": "tree-base"}})
    )
    github.post(f"{API}/repos/{full_name}/git/trees").mock(
        return_value=httpx.Response(201, json={"sha": "tree-template", "tree": []})
    )
    github.post(f"{API}/repos/{full_name}/git/commits").mock(
        return_value=httpx.Response(201, json={"sha": "commit-template"})
    )
    github.patch(f"{API}/repos/{full_name}/git/refs/heads/main").mock(
        return_value=httpx.Response(200, json={"ref": "refs/heads/main"})
    )


def git_base_routes(github: respx.MockRouter, full_name: str) -> None:
    github.get(f"{API}/repos/{full_name}/git/ref/heads/main").mock(
        return_value=httpx.Response(200, json={"object": {"sha": "commit-base"}})
    )
    github.get(f"{API}/repos/{full_name}/git/commits/commit-base").mock(
        return_value=httpx.Response(200, json={"sha": "commit-base", "tree": {"sha": "tree-base"}})
    )


def test_personal_403_is_an_actionable_pat_permission_error(github: respx.MockRouter) -> None:
    github.post(f"{API}/user/repos").mock(return_value=httpx.Response(403, json={"message": "Forbidden"}))

    with pytest.raises(GitHubPatPermissionError) as raised:
        asyncio.run(GitHubClient().create_user_repo("ghp_token", "widgets", login="admin"))

    assert (raised.value.status_code, raised.value.code) == (403, "github_pat_permission_missing")
    assert "'repo' scope" in raised.value.detail
    # The rollback needs delete_repo: the message must tell the user how to make it work.
    assert "'delete_repo' scope" in raised.value.detail


def test_organization_403_still_means_the_app_lacks_permission(github: respx.MockRouter) -> None:
    github.post(f"{API}/orgs/acme/repos").mock(return_value=httpx.Response(403, json={"message": "Forbidden"}))

    with pytest.raises(GitHubAppPermissionError) as raised:
        asyncio.run(GitHubClient().create_org_repo("ghu_token", "acme", "widgets"))

    assert raised.value.code == "github_app_permission_missing"


def test_personal_404_is_not_blamed_on_the_token(github: respx.MockRouter) -> None:
    github.post(f"{API}/user/repos").mock(return_value=httpx.Response(404, json={"message": "Not Found"}))

    with pytest.raises(GitHubUnavailableError):
        asyncio.run(GitHubClient().create_user_repo("ghp_token", "widgets", login="admin"))


def test_rename_422_is_a_validation_error_at_the_default_branch(github: respx.MockRouter) -> None:
    github.post(f"{API}/repos/admin/widgets/branches/main/rename").mock(
        return_value=httpx.Response(422, json={"message": "Validation Failed"})
    )

    with pytest.raises(ValidationFailed) as raised:
        asyncio.run(GitHubClient().rename_branch("ghp_token", "admin", "widgets", "main", "invalid branch"))

    assert raised.value.status_code == 422
    assert raised.value.extra["errors"] == [
        {"loc": ["default_branch"], "msg": "rejected by GitHub as invalid"}
    ]


def test_commit_422_is_a_validation_error_at_the_files(github: respx.MockRouter) -> None:
    git_base_routes(github, "admin/widgets")
    github.post(f"{API}/repos/admin/widgets/git/trees").mock(
        return_value=httpx.Response(422, json={"message": "Validation Failed"})
    )

    with pytest.raises(ValidationFailed) as raised:
        asyncio.run(GitHubClient().commit_files("ghp_token", "admin", "widgets", "main", FILES, message="template"))

    assert raised.value.code == "validation_error"
    assert raised.value.extra["errors"] == [{"loc": ["files"], "msg": "rejected by GitHub as invalid"}]


@pytest.mark.parametrize("status", [200, 201])
def test_commit_keeps_following_its_write_flow(github: respx.MockRouter, status: int) -> None:
    """A guard against the new 422 branch swallowing a successful response (200/201)."""
    git_base_routes(github, "admin/widgets")
    payload: dict[str, Any] = {"sha": "tree-new", "tree": []}
    github.post(f"{API}/repos/admin/widgets/git/trees").mock(
        return_value=httpx.Response(status, json=payload)
    )
    github.post(f"{API}/repos/admin/widgets/git/commits").mock(
        return_value=httpx.Response(201, json={"sha": "commit-new", "tree": {"sha": "tree-new"}})
    )
    github.patch(f"{API}/repos/admin/widgets/git/refs/heads/main").mock(
        return_value=httpx.Response(200, json={"ref": "refs/heads/main"})
    )

    assert (
        asyncio.run(
            GitHubClient().commit_files("ghp_token", "admin", "widgets", "main", FILES, message="template")
        )
        == "commit-new"
    )


def test_delete_repo_sends_the_delete_and_accepts_204(github: respx.MockRouter) -> None:
    deleted = github.delete(f"{API}/repos/admin/widgets").mock(return_value=httpx.Response(204))

    asyncio.run(GitHubClient().delete_repo("ghp_token", "admin", "widgets"))

    assert deleted.calls.last.request.method == "DELETE"
    assert deleted.calls.last.request.headers["authorization"] == "Bearer ghp_token"


def test_delete_repo_403_for_a_personal_token_is_actionable(github: respx.MockRouter) -> None:
    github.delete(f"{API}/repos/admin/widgets").mock(return_value=httpx.Response(403, json={"message": "Forbidden"}))

    with pytest.raises(GitHubPatPermissionError):
        asyncio.run(GitHubClient().delete_repo("ghp_token", "admin", "widgets"))


@pytest.mark.parametrize(("owner", "token", "as_app"), [("admin", "ghp_token", False), ("acme", "ghu_token", True)])
def test_delete_repo_404_is_an_idempotent_success(
    github: respx.MockRouter, owner: str, token: str, as_app: bool
) -> None:
    """DELETE is idempotent: a repository already gone is success, never a leftover or a permission error (S1)."""
    github.delete(f"{API}/repos/{owner}/widgets").mock(
        return_value=httpx.Response(404, json={"message": "Not Found"})
    )

    assert asyncio.run(GitHubClient().delete_repo(token, owner, "widgets", as_app=as_app)) is None


def test_commit_waits_for_the_branch_that_auto_init_publishes_seconds_later(
    github: respx.MockRouter, recorded_waits: list[float]
) -> None:
    # #489: the repository was created at 00:15:31 and `auto_init` only published `main` at 00:15:33.
    not_ready = httpx.Response(404, json={"message": "Not Found"})
    ready = httpx.Response(200, json={"object": {"sha": "commit-base"}})
    ref = github.get(f"{API}/repos/acme/widgets/git/ref/heads/main").mock(side_effect=[*[not_ready] * 4, ready])
    git_write_routes(github, "acme/widgets")

    sha = asyncio.run(
        GitHubClient().commit_files("ghu_token", "acme", "widgets", "main", FILES, message="template", as_app=True)
    )

    assert sha == "commit-template"
    assert ref.calls.call_count == 5
    # It waited past the 2 s the branch took to appear.
    assert sum(recorded_waits) >= 2


def test_organization_branch_still_missing_is_not_ready_not_a_missing_app_permission(
    github: respx.MockRouter, recorded_waits: list[float]
) -> None:
    github.get(f"{API}/repos/acme/widgets/git/ref/heads/main").mock(
        return_value=httpx.Response(404, json={"message": "Not Found"})
    )

    with pytest.raises(GitHubUnavailableError, match="not ready"):
        asyncio.run(
            GitHubClient().commit_files("ghu_token", "acme", "widgets", "main", FILES, message="template", as_app=True)
        )

    # About 10 s in total (#489 asks for 8 to 10 s), so the request still ends in bounded time.
    assert 8 <= sum(recorded_waits) <= 12
