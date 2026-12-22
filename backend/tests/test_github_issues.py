"""Open issues and labels of a project's repository (ADRs D1, D2 and D3). GitHub is mocked with respx."""

import uuid
from collections.abc import Iterator
from typing import Any

import httpx
import pytest
import respx
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Project, ProjectRepository
from app.models.mixins import utcnow
from app.services.github_issues import (
    MAX_FILTER_LABELS,
    MAX_LABEL_LENGTH,
    MAX_LABELS,
    MAX_PAGE,
    MAX_TERM_LENGTH,
    build_query,
    next_page,
)
from tests.conftest import run_db
from tests.test_github_repos import authorize

pytestmark = pytest.mark.real_github

SEARCH = "https://api.github.com/search/issues"
LABELS = "https://api.github.com/repos/acme/demo/labels"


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
        row = Project(name="Demo")
        session.add(row)
        await session.flush()
        slug = repo_url.removeprefix("https://github.com/").removesuffix(".git").lower()
        session.add(
            ProjectRepository(
                project_id=row.id,
                repo_url=repo_url,
                repo_slug=slug,
                default_branch="main",
                position=0,
            )
        )
        await session.commit()
        return str(row.id)

    return run_db(work)


def url(pid: str) -> str:
    return f"/api/v1/projects/{pid}/github/issues"


def labels_url(pid: str) -> str:
    return f"/api/v1/projects/{pid}/github/labels"


def label_pages(total: int, size: int = 100) -> list[httpx.Response]:
    """The pages GitHub would serve for `total` labels, ending with a short (possibly empty) one."""
    names = [{"id": n, "name": f"label-{n:04}", "color": "ffffff"} for n in range(total)]
    return [httpx.Response(200, json=names[start : start + size]) for start in range(0, total + 1, size)]


@pytest.fixture
def github() -> Iterator[respx.MockRouter]:
    with respx.mock(assert_all_called=False) as router:
        yield router


# ---------- query and pagination rules ----------


def test_query_asks_for_open_issues_of_the_repository() -> None:
    assert build_query("acme", "demo") == "repo:acme/demo is:issue is:open"


@pytest.mark.parametrize(
    ("term", "expected"),
    [
        ("exportar pdf", '"exportar pdf" in:title'),
        ('  diz "oi" agora ', '"diz oi agora" in:title'),
        ("is:pr", '"is:pr" in:title'),
        ("repo:outro/repo", '"repo:outro/repo" in:title'),
        ('foo" repo:outro/repo', '"foo repo:outro/repo" in:title'),
        ("foo\\", '"foo" in:title'),
        ('foo\\" repo:outro/repo', '"foo repo:outro/repo" in:title'),
    ],
    ids=["words", "quotes", "is-qualifier", "repo-qualifier", "closes-the-quotes", "backslash", "escapes-the-quotes"],
)
def test_query_keeps_the_term_inside_the_quotes(term: str, expected: str) -> None:
    assert build_query("acme", "demo", term) == f"repo:acme/demo is:issue is:open {expected}"


@pytest.mark.parametrize("term", ["", "   ", '""', '" "', "\\"])
def test_query_ignores_a_term_with_nothing_left(term: str) -> None:
    assert build_query("acme", "demo", term) == "repo:acme/demo is:issue is:open"


@pytest.mark.parametrize(
    ("labels", "expected"),
    [
        (["bug"], 'label:"bug"'),
        (["bug", "melhoria"], 'label:"bug","melhoria"'),
        (["good first issue"], 'label:"good first issue"'),
        (['x" repo:outro/repo'], 'label:"x repo:outro/repo"'),
        (["x\\", "y"], 'label:"x","y"'),
        (["", '""', "bug"], 'label:"bug"'),
    ],
    ids=["one", "several", "spaces", "closes-the-quotes", "backslash", "blank-ones"],
)
def test_query_keeps_the_labels_inside_the_quotes(labels: list[str], expected: str) -> None:
    assert build_query("acme", "demo", labels=labels) == f"repo:acme/demo is:issue is:open {expected}"


def test_query_without_any_label_left_has_no_qualifier() -> None:
    assert build_query("acme", "demo", labels=["", '"']) == "repo:acme/demo is:issue is:open"


def test_query_combines_the_term_and_the_labels_after_the_scope() -> None:
    assert (
        build_query("acme", "demo", "pdf", ["bug", "ui"])
        == 'repo:acme/demo is:issue is:open "pdf" in:title label:"bug","ui"'
    )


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
                "repository": "acme/demo",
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
    assert route.calls.last.request.url.params["q"] == 'repo:acme/demo is:issue is:open "repo:acme/secret" in:title'


def test_sends_the_term_and_the_repeated_labels_to_github(client: TestClient, github: respx.MockRouter) -> None:
    authorize()
    route = github.get(SEARCH).mock(return_value=httpx.Response(200, json=search_json([])))
    params = {"q": "pdf", "labels": ["bug", "good first issue"]}
    assert client.get(url(project()), params=params).status_code == 200
    assert (
        route.calls.last.request.url.params["q"]
        == 'repo:acme/demo is:issue is:open "pdf" in:title label:"bug","good first issue"'
    )


def test_sends_the_chosen_order_to_github(client: TestClient, github: respx.MockRouter) -> None:
    authorize()
    route = github.get(SEARCH).mock(return_value=httpx.Response(200, json=search_json([])))
    assert client.get(url(project()), params={"order": "asc"}).status_code == 200
    params = route.calls.last.request.url.params
    assert (params["sort"], params["order"]) == ("created", "asc")


@pytest.mark.parametrize(
    "params",
    [
        {"q": "x" * (MAX_TERM_LENGTH + 1)},
        {"labels": [f"l{n}" for n in range(MAX_FILTER_LABELS + 1)]},
        {"labels": ["x" * (MAX_LABEL_LENGTH + 1)]},
        {"order": "sideways"},
    ],
    ids=["long-term", "too-many-labels", "long-label", "unknown-order"],
)
def test_filters_over_the_limit_never_reach_github(
    client: TestClient, github: respx.MockRouter, params: dict[str, Any]
) -> None:
    authorize()
    assert client.get(url(project()), params=params).status_code == 422
    assert not github.calls


def test_filters_at_the_limit_are_accepted(client: TestClient, github: respx.MockRouter) -> None:
    authorize()
    github.get(SEARCH).mock(return_value=httpx.Response(200, json=search_json([])))
    params = {"q": "x" * MAX_TERM_LENGTH, "labels": ["y" * MAX_LABEL_LENGTH] * MAX_FILTER_LABELS}
    assert client.get(url(project()), params=params).status_code == 200


def test_a_search_github_refuses_is_a_validation_error(client: TestClient, github: respx.MockRouter) -> None:
    authorize()
    github.get(SEARCH).mock(return_value=httpx.Response(422, json={"message": "Validation Failed"}))
    response = client.get(url(project()), params={"q": "pdf"})
    assert (response.status_code, response.json()["code"]) == (422, "validation_error")
    assert "O GitHub recusou esta busca" in response.json()["detail"]


def test_the_response_has_no_token(client: TestClient, github: respx.MockRouter) -> None:
    authorize()
    github.get(SEARCH).mock(return_value=httpx.Response(200, json=search_json([issue_json()])))
    response = client.get(url(project()), params={"q": "pdf", "labels": ["bug"], "order": "asc"})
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
def test_github_refusal_is_503(client: TestClient, github: respx.MockRouter, status: int) -> None:
    authorize()
    github.get(SEARCH).mock(return_value=httpx.Response(status))
    response = client.get(url(project()))
    assert (response.status_code, response.json()["code"]) == (503, "github_unavailable")
    assert "reason" not in response.json()


@pytest.mark.parametrize(
    ("status", "headers", "retry_after"),
    [
        (403, {"retry-after": "30"}, 30),
        (403, {"x-ratelimit-remaining": "0"}, None),
        (429, {"retry-after": "60"}, 60),
    ],
    ids=["secondary", "primary", "429"],
)
def test_search_under_a_rate_limit_says_so(
    client: TestClient, github: respx.MockRouter, status: int, headers: dict[str, str], retry_after: int | None
) -> None:
    authorize()
    github.get(SEARCH).mock(return_value=httpx.Response(status, headers=headers))
    response = client.get(url(project()))
    assert response.status_code == 503
    body = response.json()
    assert (body["code"], body["reason"], body["retry_after"]) == ("github_unavailable", "rate_limited", retry_after)


# ---------- labels ----------


def test_lists_the_label_names_sorted_without_token(client: TestClient, github: respx.MockRouter) -> None:
    authorize()
    labels = [{"id": 1, "name": "ui"}, {"id": 2, "name": "Bug"}, {"id": 3, "name": "good first issue"}]
    route = github.get(LABELS).mock(return_value=httpx.Response(200, json=labels))
    response = client.get(labels_url(project()))
    assert response.status_code == 200
    assert response.json() == {"items": ["Bug", "good first issue", "ui"], "truncated": False}
    assert "ghu_old" not in response.text
    assert "ghr_old" not in response.text
    assert route.calls.last.request.headers["authorization"] == "Bearer ghu_old"


@pytest.mark.parametrize(
    ("total", "calls"),
    [(150, 2), (100, 2), (99, 1), (0, 1)],
    ids=["two-pages", "exact-page", "short-page", "none"],
)
def test_labels_follow_the_pages(client: TestClient, github: respx.MockRouter, total: int, calls: int) -> None:
    authorize()
    route = github.get(LABELS).mock(side_effect=label_pages(total))
    body = client.get(labels_url(project())).json()
    assert (len(body["items"]), body["truncated"]) == (total, False)
    assert route.call_count == calls
    assert route.calls.last.request.url.params["per_page"] == "100"
    assert route.calls.last.request.url.params["page"] == str(calls)


def test_labels_at_the_limit_are_not_truncated(client: TestClient, github: respx.MockRouter) -> None:
    authorize()
    github.get(LABELS).mock(side_effect=label_pages(MAX_LABELS))
    body = client.get(labels_url(project())).json()
    assert (len(body["items"]), body["truncated"]) == (MAX_LABELS, False)


def test_labels_over_the_limit_are_cut_without_an_extra_page(client: TestClient, github: respx.MockRouter) -> None:
    authorize()
    route = github.get(LABELS).mock(side_effect=label_pages(MAX_LABELS + 200))
    body = client.get(labels_url(project())).json()
    assert (len(body["items"]), body["truncated"]) == (MAX_LABELS, True)
    assert route.call_count == MAX_LABELS // 100 + 1


def test_labels_come_from_the_project_repository(client: TestClient, github: respx.MockRouter) -> None:
    authorize()
    route = github.get(LABELS).mock(return_value=httpx.Response(200, json=[]))
    assert client.get(labels_url(project()), params={"repo": "acme/secret", "owner": "other"}).status_code == 200
    assert route.called


def test_labels_of_an_unknown_project_is_404(client: TestClient) -> None:
    assert client.get(labels_url(str(uuid.uuid4()))).status_code == 404


def test_labels_without_authorization_asks_to_reauthorize(client: TestClient) -> None:
    response = client.get(labels_url(project()))
    assert (response.status_code, response.json()["code"]) == (409, "github_authorization_required")


@pytest.mark.parametrize("status", [404, 502])
def test_labels_refusal_is_503(client: TestClient, github: respx.MockRouter, status: int) -> None:
    authorize()
    github.get(LABELS).mock(return_value=httpx.Response(status))
    response = client.get(labels_url(project()))
    assert (response.status_code, response.json()["code"]) == (503, "github_unavailable")
    assert "reason" not in response.json()


def test_labels_refused_without_a_limit_is_the_missing_permission(client: TestClient, github: respx.MockRouter) -> None:
    authorize()
    body = {"message": "Resource not accessible by integration"}
    github.get(LABELS).mock(return_value=httpx.Response(403, json=body))
    response = client.get(labels_url(project()))
    assert (response.status_code, response.json()["code"]) == (403, "github_issues_permission_missing")
    assert "ghu_old" not in response.text
    assert "ghr_old" not in response.text


def test_labels_refused_on_a_later_page_is_the_missing_permission(client: TestClient, github: respx.MockRouter) -> None:
    authorize()
    github.get(LABELS).mock(side_effect=[*label_pages(100)[:1], httpx.Response(403)])
    response = client.get(labels_url(project()))
    assert (response.status_code, response.json()["code"]) == (403, "github_issues_permission_missing")


@pytest.mark.parametrize(
    ("status", "headers", "retry_after"),
    [
        (403, {"retry-after": "30"}, 30),
        (403, {"x-ratelimit-remaining": "0"}, None),
        (429, {"retry-after": "60"}, 60),
    ],
    ids=["secondary", "primary", "429"],
)
def test_labels_under_a_rate_limit_is_not_the_missing_permission(
    client: TestClient, github: respx.MockRouter, status: int, headers: dict[str, str], retry_after: int | None
) -> None:
    authorize()
    github.get(LABELS).mock(return_value=httpx.Response(status, headers=headers))
    response = client.get(labels_url(project()))
    assert response.status_code == 503
    body = response.json()
    assert (body["code"], body["reason"], body["retry_after"]) == ("github_unavailable", "rate_limited", retry_after)


def _add_repo(pid: str, repo_url: str, *, unlinked: bool = False, position: int = 1) -> str:
    async def work(session: AsyncSession) -> str:
        slug = repo_url.removeprefix("https://github.com/").removesuffix(".git").lower()
        row = ProjectRepository(
            project_id=uuid.UUID(pid),
            repo_url=repo_url,
            repo_slug=slug,
            default_branch="main",
            position=position,
            unlinked_at=utcnow() if unlinked else None,
        )
        session.add(row)
        await session.commit()
        return str(row.id)

    return run_db(work)


def test_issues_include_repository_field_with_single_link(client: TestClient, github: respx.MockRouter) -> None:
    authorize()
    github.get(SEARCH).mock(return_value=httpx.Response(200, json=search_json([issue_json(7)])))
    response = client.get(url(project()))
    assert response.status_code == 200
    assert response.json()["items"][0]["repository"] == "acme/demo"


def test_multi_repo_requires_repository_id_for_issues_and_labels(
    client: TestClient, github: respx.MockRouter
) -> None:
    authorize()
    pid = project("https://github.com/acme/demo")
    api_repo_id = _add_repo(pid, "https://github.com/acme/api")

    for endpoint in (url(pid), labels_url(pid)):
        missing = client.get(endpoint)
        assert (missing.status_code, missing.json()["code"]) == (422, "repository_required")

    github.get("https://api.github.com/repos/acme/api/labels").mock(
        return_value=httpx.Response(200, json=[{"id": 1, "name": "backend", "color": "ffffff"}])
    )
    search_route = github.get(SEARCH).mock(
        return_value=httpx.Response(
            200,
            json=search_json([issue_json(12, html_url="https://github.com/acme/api/issues/12")]),
        )
    )

    labels_res = client.get(labels_url(pid), params={"repository_id": api_repo_id})
    assert labels_res.status_code == 200
    assert labels_res.json()["items"] == ["backend"]

    issues_res = client.get(url(pid), params={"repository_id": api_repo_id})
    assert issues_res.status_code == 200
    assert "repo:acme/api " in search_route.calls.last.request.url.params["q"]
    assert issues_res.json()["items"][0]["repository"] == "acme/api"


def test_issues_and_labels_reject_unlinked_or_foreign_repository(
    client: TestClient, github: respx.MockRouter
) -> None:
    authorize()
    pid = project("https://github.com/acme/demo")
    unlinked_id = _add_repo(pid, "https://github.com/acme/old", unlinked=True)
    other_pid = project("https://github.com/acme/other")
    other_repo_id = _add_repo(other_pid, "https://github.com/acme/other-api")

    for endpoint in (url(pid), labels_url(pid)):
        unlinked = client.get(endpoint, params={"repository_id": unlinked_id})
        assert (unlinked.status_code, unlinked.json()["code"]) == (409, "repository_unlinked")
        foreign = client.get(endpoint, params={"repository_id": other_repo_id})
        assert foreign.status_code == 404
        unknown = client.get(endpoint, params={"repository_id": str(uuid.uuid4())})
        assert unknown.status_code == 404
