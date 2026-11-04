"""Open issues of a project's repository (ADRs D1, D2 and D3). GitHub is mocked with respx."""

import uuid
from collections.abc import Iterator
from typing import Any

import httpx
import pytest
import respx
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Project
from app.services.github_issues import MAX_PAGE, build_query, next_page
from tests.conftest import run_db
from tests.test_github_repos import authorize

pytestmark = pytest.mark.real_github

SEARCH = "https://api.github.com/search/issues"


def issue_json(number: int = 7, **overrides: Any) -> dict[str, Any]:
    return {
        "number": number,
        "title": f"Issue {number}",
        "html_url": f"https://github.com/acme/demo/issues/{number}",
        "labels": [{"id": 1, "name": "bug", "color": "d73a4a"}, {"id": 2, "name": "ui", "color": "ffffff"}],
        "created_at": "2026-10-28T10:00:00Z",
        "comments": 3,
        "body": "Corpo da issue",
        "state": "open",
        **overrides,
    }


def search_json(items: list[dict[str, Any]], total: int | None = None, incomplete: bool = False) -> dict[str, Any]:
    return {"total_count": len(items) if total is None else total, "incomplete_results": incomplete, "items": items}


def project(repo_url: str = "https://github.com/acme/demo") -> str:
    async def work(session: AsyncSession) -> str:
        row = Project(name="Demo", repo_url=repo_url, default_branch="main")
        session.add(row)
        await session.flush()
        return str(row.id)

    return run_db(work)


def url(pid: str) -> str:
    return f"/api/v1/projects/{pid}/github/issues"


@pytest.fixture
def github() -> Iterator[respx.MockRouter]:
    with respx.mock(assert_all_called=False) as router:
        yield router


# ---------- query and pagination rules ----------


def test_query_asks_for_open_issues_of_the_repository() -> None:
    assert build_query("acme", "demo") == "repo:acme/demo is:issue is:open"


@pytest.mark.parametrize(
    ("page", "items", "total", "expected"),
    [
        (1, 30, 31, 2),
        (1, 30, 30, None),
        (1, 5, 5, None),
        (2, 0, 100, None),
        (33, 30, 5000, 34),
        (34, 10, 5000, None),
        (34, 10, 1000, None),
    ],
    ids=["more", "exact-page", "short", "empty-page", "before-the-cap", "at-the-cap", "cap-exact"],
)
def test_next_page(page: int, items: int, total: int, expected: int | None) -> None:
    assert next_page(page, items, total) == expected


# ---------- route ----------


def test_lists_a_page_of_issues(client: TestClient, github: respx.MockRouter) -> None:
    authorize()
    github.get(SEARCH).mock(return_value=httpx.Response(200, json=search_json([issue_json()])))
    response = client.get(url(project()))
    assert response.status_code == 200
    assert response.json() == {
        "items": [
            {
                "number": 7,
                "title": "Issue 7",
                "html_url": "https://github.com/acme/demo/issues/7",
                "labels": ["bug", "ui"],
                "created_at": "2026-10-28T10:00:00Z",
                "comments": 3,
                "body": "Corpo da issue",
            }
        ],
        "next_page": None,
        "truncated": False,
    }


def test_issue_without_body_keeps_it_null(client: TestClient, github: respx.MockRouter) -> None:
    authorize()
    github.get(SEARCH).mock(return_value=httpx.Response(200, json=search_json([issue_json(body=None)])))
    assert client.get(url(project())).json()["items"][0]["body"] is None


def test_searches_the_project_repository_newest_first(client: TestClient, github: respx.MockRouter) -> None:
    authorize()
    route = github.get(SEARCH).mock(return_value=httpx.Response(200, json=search_json([])))
    assert client.get(url(project()), params={"page": 3}).status_code == 200
    request = route.calls.last.request
    assert dict(request.url.params) == {
        "q": "repo:acme/demo is:issue is:open",
        "sort": "created",
        "order": "desc",
        "per_page": "30",
        "page": "3",
    }
    assert request.headers["authorization"] == "Bearer ghu_old"


def test_reads_the_repository_from_an_ssh_url(client: TestClient, github: respx.MockRouter) -> None:
    authorize()
    route = github.get(SEARCH).mock(return_value=httpx.Response(200, json=search_json([])))
    assert client.get(url(project("git@github.com:acme/demo.git"))).status_code == 200
    assert route.calls.last.request.url.params["q"] == "repo:acme/demo is:issue is:open"


def test_the_client_cannot_pick_another_repository(client: TestClient, github: respx.MockRouter) -> None:
    authorize()
    route = github.get(SEARCH).mock(return_value=httpx.Response(200, json=search_json([])))
    params = {"repo": "acme/secret", "q": "repo:acme/secret", "owner": "acme"}
    assert client.get(url(project()), params=params).status_code == 200
    assert route.calls.last.request.url.params["q"] == "repo:acme/demo is:issue is:open"


def test_the_response_has_no_token(client: TestClient, github: respx.MockRouter) -> None:
    authorize()
    github.get(SEARCH).mock(return_value=httpx.Response(200, json=search_json([issue_json()])))
    response = client.get(url(project()))
    assert "ghu_old" not in response.text
    assert "ghr_old" not in response.text


def test_next_page_when_there_are_more_issues(client: TestClient, github: respx.MockRouter) -> None:
    authorize()
    items = [issue_json(n) for n in range(30)]
    github.get(SEARCH).mock(return_value=httpx.Response(200, json=search_json(items, total=45)))
    body = client.get(url(project())).json()
    assert (len(body["items"]), body["next_page"], body["truncated"]) == (30, 2, False)


def test_stops_at_the_search_limit(client: TestClient, github: respx.MockRouter) -> None:
    authorize()
    items = [issue_json(n) for n in range(10)]
    github.get(SEARCH).mock(return_value=httpx.Response(200, json=search_json(items, total=2500)))
    body = client.get(url(project()), params={"page": MAX_PAGE}).json()
    assert (body["next_page"], body["truncated"]) == (None, True)


@pytest.mark.parametrize(
    ("total", "incomplete", "truncated"),
    [(1000, False, False), (1001, False, True), (10, True, True)],
    ids=["at-the-limit", "over-the-limit", "incomplete"],
)
def test_truncated(
    client: TestClient, github: respx.MockRouter, total: int, incomplete: bool, truncated: bool
) -> None:
    authorize()
    github.get(SEARCH).mock(
        return_value=httpx.Response(200, json=search_json([issue_json()], total=total, incomplete=incomplete))
    )
    assert client.get(url(project())).json()["truncated"] is truncated


@pytest.mark.parametrize("page", [0, MAX_PAGE + 1, -1])
def test_page_out_of_range_never_reaches_github(client: TestClient, github: respx.MockRouter, page: int) -> None:
    authorize()
    assert client.get(url(project()), params={"page": page}).status_code == 422
    assert not github.calls


def test_unknown_project_is_404(client: TestClient) -> None:
    assert client.get(url(str(uuid.uuid4()))).status_code == 404


def test_without_authorization_asks_to_reauthorize(client: TestClient) -> None:
    response = client.get(url(project()))
    assert (response.status_code, response.json()["code"]) == (409, "github_authorization_required")


@pytest.mark.parametrize("status", [403, 502])
def test_github_refusal_is_503_for_now(client: TestClient, github: respx.MockRouter, status: int) -> None:
    authorize()
    github.get(SEARCH).mock(return_value=httpx.Response(status))
    response = client.get(url(project()))
    assert (response.status_code, response.json()["code"]) == (503, "github_unavailable")
