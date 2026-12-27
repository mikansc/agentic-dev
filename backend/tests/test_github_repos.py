"""Repository picker, access checks on projects and the stored GitHub authorization
(contracts/github-repos-api.md, research R6 and R7). GitHub is mocked with respx."""

import asyncio
import logging
import time
import uuid
from collections.abc import Iterator
from datetime import timedelta
from typing import Any
from urllib.parse import parse_qs

import httpx
import pytest
import respx
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import crypto
from app.core.current_user import CurrentUser
from app.core.database import db
from app.models import AuditEvent, AuditEventType, GitHubAuthorization, Project, ProjectRepository
from app.models.mixins import utcnow
from app.services import github_auth, repo_access
from app.services.errors import GitHubAuthorizationRequiredError, RepoAccessDeniedError
from app.services.github_client import GitHubTokens
from tests.conftest import bearer, get_user, issue, run_db

pytestmark = pytest.mark.real_github

API = "https://api.github.com"
TOKEN_URL = "https://github.com/login/oauth/access_token"
DEMO = {
    "full_name": "acme/demo",
    "html_url": "https://github.com/acme/demo",
    "default_branch": "trunk",
    "private": True,
    "owner": {"login": "acme"},
}


def repo_json(full_name: str, private: bool = False) -> dict[str, Any]:
    owner = full_name.split("/")[0]
    return {
        "full_name": full_name,
        "html_url": f"https://github.com/{full_name}",
        "default_branch": "main",
        "private": private,
        "owner": {"login": owner},
    }


def authorize(user_id: uuid.UUID | None = None, *, expires_in: timedelta = timedelta(hours=8)) -> uuid.UUID:
    """Stores a GitHub authorization for the user (the fixture's admin by default)."""
    uid = user_id or get_user().id
    now = utcnow()

    async def work(session: AsyncSession) -> None:
        await github_auth.save(
            session,
            uid,
            GitHubTokens("ghu_old", now + expires_in, "ghr_old", now + timedelta(days=180)),
        )

    run_db(work)
    return uid


def stored(user_id: uuid.UUID) -> tuple[str, str] | None:
    async def work(session: AsyncSession) -> tuple[str, str] | None:
        row = await session.get(GitHubAuthorization, user_id)
        return None if row is None else (crypto.decrypt(row.access_token_enc), crypto.decrypt(row.refresh_token_enc))

    return run_db(work)


@pytest.fixture
def github() -> Iterator[respx.MockRouter]:
    with respx.mock(assert_all_called=False) as router:
        yield router


def installations(router: respx.MockRouter, repos_by_installation: dict[int, list[dict[str, Any]]]) -> None:
    router.get(f"{API}/user/installations").mock(
        return_value=httpx.Response(200, json={"installations": [{"id": i} for i in repos_by_installation]})
    )
    for installation, repos in repos_by_installation.items():

        def page(request: httpx.Request, repos: list[dict[str, Any]] = repos) -> httpx.Response:
            number = int(request.url.params.get("page", "1"))
            size = int(request.url.params.get("per_page", "100"))
            chunk = repos[(number - 1) * size : number * size]
            return httpx.Response(200, json={"total_count": len(repos), "repositories": chunk})

        router.get(f"{API}/user/installations/{installation}/repositories").mock(side_effect=page)


# ---------- picker ----------


def test_lists_repositories_of_every_installation(client: TestClient, github: respx.MockRouter) -> None:
    authorize()
    installations(github, {1: [repo_json("zeta/app"), repo_json("acme/demo", True)], 2: [repo_json("Beta/lib")]})
    body = client.get("/api/v1/github/repositories").json()
    assert [r["full_name"] for r in body["repositories"]] == ["acme/demo", "Beta/lib", "zeta/app"]
    assert body["repositories"][0] == {
        "full_name": "acme/demo",
        "html_url": "https://github.com/acme/demo",
        "default_branch": "main",
        "private": True,
        "owner": "acme",
    }
    assert body["install_url"] == "https://github.com/apps/agentic-dev-test/installations/new"
    assert body["truncated"] is False


def test_follows_pages_and_caps_the_list(client: TestClient, github: respx.MockRouter) -> None:
    authorize()
    installations(github, {1: [repo_json(f"acme/r{i:04d}") for i in range(1005)]})
    body = client.get("/api/v1/github/repositories").json()
    assert len(body["repositories"]) == 1000
    assert body["truncated"] is True


def test_without_authorization_asks_to_reauthorize(client: TestClient) -> None:
    response = client.get("/api/v1/github/repositories")
    assert (response.status_code, response.json()["code"]) == (409, "github_authorization_required")


def test_expiring_token_is_refreshed_first(client: TestClient, github: respx.MockRouter) -> None:
    uid = authorize(expires_in=timedelta(minutes=2))
    refresh = github.post(TOKEN_URL).mock(
        return_value=httpx.Response(
            200,
            json={"access_token": "ghu_new", "expires_in": 28800, "refresh_token": "ghr_new", "refresh_token_expires_in": 15897600},
        )
    )
    installations(github, {1: [repo_json("acme/demo")]})
    assert client.get("/api/v1/github/repositories").status_code == 200
    form = parse_qs(refresh.calls.last.request.content.decode())
    assert (form["grant_type"], form["refresh_token"]) == (["refresh_token"], ["ghr_old"])
    assert github.routes[1].calls.last.request.headers["authorization"] == "Bearer ghu_new"
    assert stored(uid) == ("ghu_new", "ghr_new")


def test_failed_refresh_keeps_the_session(client: TestClient, github: respx.MockRouter) -> None:
    uid = authorize(expires_in=timedelta(minutes=2))
    github.post(TOKEN_URL).mock(return_value=httpx.Response(200, json={"error": "bad_refresh_token"}))
    response = client.get("/api/v1/github/repositories")
    assert (response.status_code, response.json()["code"]) == (409, "github_authorization_required")
    assert stored(uid) is None
    assert client.get("/api/v1/me").status_code == 200


def test_revoked_app_asks_to_reauthorize(client: TestClient, github: respx.MockRouter) -> None:
    uid = authorize()
    github.get(f"{API}/user/installations").mock(return_value=httpx.Response(401, json={"message": "Bad credentials"}))
    response = client.get("/api/v1/github/repositories")
    assert (response.status_code, response.json()["code"]) == (409, "github_authorization_required")
    assert stored(uid) is None
    assert client.get("/api/v1/me").status_code == 200


@pytest.mark.parametrize(
    "failure",
    [httpx.Response(502), httpx.Response(429), httpx.ConnectTimeout("slow")],
    ids=["5xx", "rate-limit", "timeout"],
)
def test_github_down_is_503(client: TestClient, github: respx.MockRouter, failure: Any) -> None:
    authorize()
    route = github.get(f"{API}/user/installations")
    route.mock(side_effect=failure) if isinstance(failure, Exception) else route.mock(return_value=failure)
    response = client.get("/api/v1/github/repositories")
    assert (response.status_code, response.json()["code"]) == (503, "github_unavailable")


@pytest.mark.parametrize(
    ("failure", "retry_after"),
    [
        (httpx.Response(429, headers={"retry-after": "60"}), 60),
        (httpx.Response(429), None),
        (httpx.Response(403, headers={"retry-after": "30"}), 30),
        (httpx.Response(403, headers={"x-ratelimit-remaining": "0"}), None),
        (httpx.Response(403, headers={"retry-after": "30", "x-ratelimit-reset": "1000"}), 30),
        (httpx.Response(403, headers={"retry-after": "soon"}), None),
    ],
    ids=["429", "429-no-header", "secondary", "primary-no-reset", "retry-after-wins", "unreadable"],
)
def test_rate_limit_says_so_and_when_to_retry(
    client: TestClient, github: respx.MockRouter, failure: httpx.Response, retry_after: int | None
) -> None:
    authorize()
    github.get(f"{API}/user/installations").mock(return_value=failure)
    response = client.get("/api/v1/github/repositories")
    assert response.status_code == 503
    assert response.json() == {
        "detail": "GitHub is unavailable",
        "code": "github_unavailable",
        "reason": "rate_limited",
        "retry_after": retry_after,
    }


def test_rate_limit_falls_back_to_the_reset_time(client: TestClient, github: respx.MockRouter) -> None:
    authorize()
    headers = {"x-ratelimit-remaining": "0", "x-ratelimit-reset": str(int(time.time()) + 90)}
    github.get(f"{API}/user/installations").mock(return_value=httpx.Response(403, headers=headers))
    assert 0 < client.get("/api/v1/github/repositories").json()["retry_after"] <= 90


def test_rate_limit_past_its_reset_time_is_zero(client: TestClient, github: respx.MockRouter) -> None:
    authorize()
    headers = {"x-ratelimit-remaining": "0", "x-ratelimit-reset": "1000"}
    github.get(f"{API}/user/installations").mock(return_value=httpx.Response(403, headers=headers))
    assert client.get("/api/v1/github/repositories").json()["retry_after"] == 0


@pytest.mark.parametrize("failure", [httpx.Response(502), httpx.ConnectTimeout("slow")], ids=["5xx", "timeout"])
def test_github_down_is_not_a_rate_limit(client: TestClient, github: respx.MockRouter, failure: Any) -> None:
    authorize()
    route = github.get(f"{API}/user/installations")
    route.mock(side_effect=failure) if isinstance(failure, Exception) else route.mock(return_value=failure)
    assert client.get("/api/v1/github/repositories").json() == {
        "detail": "GitHub is unavailable",
        "code": "github_unavailable",
    }


def test_concurrent_refreshes_call_github_once(client: TestClient, github: respx.MockRouter) -> None:
    uid = authorize(expires_in=timedelta(minutes=2))
    refresh = github.post(TOKEN_URL).mock(
        return_value=httpx.Response(
            200,
            json={"access_token": "ghu_new", "expires_in": 28800, "refresh_token": "ghr_new", "refresh_token_expires_in": 15897600},
        )
    )

    async def both() -> list[str]:
        async def one() -> str:
            async with db.session() as session:
                return await github_auth.get_access_token(session, uid)

        return list(await asyncio.gather(one(), one()))

    assert asyncio.run(both()) == ["ghu_new", "ghu_new"]
    assert refresh.call_count == 1


# ---------- creating and changing projects ----------


NEW = {"name": "Demo", "repositories": [{"repo_url": "git@github.com:acme/demo.git"}]}


def test_create_with_access_stores_the_canonical_url(client: TestClient, github: respx.MockRouter) -> None:
    authorize()
    github.get(f"{API}/repos/acme/demo").mock(return_value=httpx.Response(200, json=DEMO))
    response = client.post("/api/v1/projects", json=NEW)
    assert response.status_code == 201
    assert response.json()["repositories"][0]["repo_url"] == "https://github.com/acme/demo"


@pytest.mark.parametrize("status", [404, 403])
def test_create_without_access_is_refused(client: TestClient, github: respx.MockRouter, status: int) -> None:
    authorize()
    github.get(f"{API}/repos/acme/demo").mock(return_value=httpx.Response(status))
    response = client.post("/api/v1/projects", json=NEW)
    assert (response.status_code, response.json()["code"]) == (403, "repo_access_denied")
    assert client.get("/api/v1/projects").json() == []


def test_create_without_authorization_is_409(client: TestClient) -> None:
    response = client.post("/api/v1/projects", json=NEW)
    assert (response.status_code, response.json()["code"]) == (409, "github_authorization_required")


def test_create_with_github_down_is_503(client: TestClient, github: respx.MockRouter) -> None:
    authorize()
    github.get(f"{API}/repos/acme/demo").mock(return_value=httpx.Response(500))
    response = client.post("/api/v1/projects", json=NEW)
    assert (response.status_code, response.json()["code"]) == (503, "github_unavailable")


def test_tokens_use_the_owners_authorization(client: TestClient, github: respx.MockRouter) -> None:
    authorize()
    route = github.get(f"{API}/repos/acme/demo").mock(return_value=httpx.Response(200, json=DEMO))
    _, token = issue()
    assert client.post("/api/v1/projects", json=NEW, headers=bearer(token)).status_code == 201
    assert route.calls.last.request.headers["authorization"] == "Bearer ghu_old"


def _project(repo_url: str = "https://github.com/acme/demo") -> str:
    async def work(session: AsyncSession) -> str:
        project = Project(name="Old")
        session.add(project)
        await session.flush()
        slug = repo_url.removeprefix("https://github.com/").removesuffix(".git")
        session.add(
            ProjectRepository(
                project_id=project.id,
                repo_url=repo_url,
                repo_slug=slug,
                default_branch="main",
                position=0,
            )
        )
        await session.commit()
        return str(project.id)

    return run_db(work)


def test_adding_a_repository_is_checked(client: TestClient, github: respx.MockRouter) -> None:
    authorize()
    pid = _project()
    github.get(f"{API}/repos/acme/other").mock(return_value=httpx.Response(404))
    response = client.post(
        f"/api/v1/projects/{pid}/repositories", json={"repo_url": "https://github.com/acme/other"}
    )
    assert (response.status_code, response.json()["code"]) == (403, "repo_access_denied")


def test_other_changes_do_not_call_github(client: TestClient, github: respx.MockRouter) -> None:
    pid = _project()
    response = client.patch(f"/api/v1/projects/{pid}", json={"name": "Renamed"})
    assert response.status_code == 200
    assert not github.calls


# ---------- warning when opening a project (US5) ----------


def access(client: TestClient, pid: str) -> str:
    response = client.get(f"/api/v1/projects/{pid}/repository-access")
    assert response.status_code == 200
    return str(response.json()["access"])


def test_access_granted_or_denied(client: TestClient, github: respx.MockRouter) -> None:
    authorize()
    granted, denied = _project(), _project("https://github.com/acme/secret")
    github.get(f"{API}/repos/acme/demo").mock(return_value=httpx.Response(200, json=DEMO))
    github.get(f"{API}/repos/acme/secret").mock(return_value=httpx.Response(404))
    assert access(client, granted) == "granted"
    assert access(client, denied) == "denied"


@pytest.mark.parametrize("failure", [httpx.Response(503), httpx.Response(401)], ids=["github-down", "app-revoked"])
def test_access_is_unknown_when_github_cannot_answer(
    client: TestClient, github: respx.MockRouter, failure: httpx.Response
) -> None:
    authorize()
    github.get(f"{API}/repos/acme/demo").mock(return_value=failure)
    assert access(client, _project()) == "unknown"


@pytest.mark.parametrize(
    "headers",
    [{"retry-after": "30"}, {"x-ratelimit-remaining": "0"}],
    ids=["secondary", "primary"],
)
def test_access_under_a_rate_limit_is_unknown_and_not_cached(
    client: TestClient, github: respx.MockRouter, headers: dict[str, str]
) -> None:
    authorize()
    pid = _project()
    route = github.get(f"{API}/repos/acme/demo").mock(
        side_effect=[httpx.Response(403, headers=headers), httpx.Response(200, json=DEMO)]
    )
    assert access(client, pid) == "unknown"
    assert access(client, pid) == "granted"
    assert route.call_count == 2


def test_access_refused_without_a_limit_stays_denied(client: TestClient, github: respx.MockRouter) -> None:
    authorize()
    github.get(f"{API}/repos/acme/demo").mock(return_value=httpx.Response(403))
    assert access(client, _project()) == "denied"


def test_create_under_a_secondary_limit_is_503(client: TestClient, github: respx.MockRouter) -> None:
    authorize()
    github.get(f"{API}/repos/acme/demo").mock(return_value=httpx.Response(403, headers={"retry-after": "30"}))
    response = client.post("/api/v1/projects", json=NEW)
    assert (response.status_code, response.json()["code"]) == (503, "github_unavailable")
    assert response.json()["reason"] == "rate_limited"


def test_access_without_authorization_is_unknown(client: TestClient) -> None:
    assert access(client, _project()) == "unknown"


def test_access_is_cached_for_five_minutes(
    client: TestClient, github: respx.MockRouter, monkeypatch: pytest.MonkeyPatch
) -> None:
    authorize()
    pid = _project()
    route = github.get(f"{API}/repos/acme/demo").mock(return_value=httpx.Response(200, json=DEMO))
    assert access(client, pid) == "granted"
    assert access(client, pid) == "granted"
    assert route.call_count == 1
    later = repo_access.time.monotonic() + repo_access.CACHE_SECONDS + 1
    monkeypatch.setattr(repo_access.time, "monotonic", lambda: later)
    assert access(client, pid) == "granted"
    assert route.call_count == 2


def test_access_of_an_unknown_project_is_404(client: TestClient) -> None:
    assert client.get(f"/api/v1/projects/{uuid.uuid4()}/repository-access").status_code == 404


def test_projects_from_before_the_feature_get_the_same_check(client: TestClient, github: respx.MockRouter) -> None:
    # Inserted directly, as migrated rows are: no revalidation, only the warning.
    authorize()
    pid = _project("https://github.com/acme/secret")
    github.get(f"{API}/repos/acme/secret").mock(return_value=httpx.Response(404))
    assert access(client, pid) == "denied"

    async def still_there(session: AsyncSession) -> int:
        return len(list(await session.scalars(select(Project))))

    assert run_db(still_there) == 1


# ---------- access at dispatch (D2) ----------


def dispatch(pid: str) -> None:
    """`require_dispatch_access` as the fixture's admin, on the project `pid`."""
    user = get_user()
    current = CurrentUser(id=user.id, github_login=user.github_login or "", email=user.email, role=user.role)

    async def work(session: AsyncSession) -> None:
        await repo_access.require_dispatch_access(session, current, uuid.UUID(pid))

    run_db(work)


def test_dispatch_granted_goes_and_denied_is_refused(client: TestClient, github: respx.MockRouter) -> None:
    authorize()
    granted, denied = _project(), _project("https://github.com/acme/secret")
    github.get(f"{API}/repos/acme/demo").mock(return_value=httpx.Response(200, json=DEMO))
    github.get(f"{API}/repos/acme/secret").mock(return_value=httpx.Response(404))
    dispatch(granted)
    with pytest.raises(RepoAccessDeniedError, match="acme/secret"):
        dispatch(denied)


@pytest.mark.parametrize(
    "failure",
    [httpx.Response(503), httpx.Response(403, headers={"retry-after": "30"})],
    ids=["github-down", "rate-limited"],
)
def test_dispatch_goes_when_github_cannot_answer(
    client: TestClient, github: respx.MockRouter, failure: httpx.Response
) -> None:
    authorize()
    github.get(f"{API}/repos/acme/demo").mock(return_value=failure)
    dispatch(_project())


def test_dispatch_without_authorization_asks_to_sign_in_again(client: TestClient, github: respx.MockRouter) -> None:
    route = github.get(f"{API}/repos/acme/demo").mock(return_value=httpx.Response(200, json=DEMO))
    with pytest.raises(GitHubAuthorizationRequiredError, match=repo_access.DISPATCH_SIGN_IN) as refused:
        dispatch(_project())
    assert refused.value.code == "github_authorization_required"
    assert not route.called


def test_dispatch_after_a_401_is_refused_from_then_on(client: TestClient, github: respx.MockRouter) -> None:
    uid = authorize()
    pid = _project()
    route = github.get(f"{API}/repos/acme/demo").mock(
        side_effect=[httpx.Response(401), httpx.Response(200, json=DEMO)]
    )
    with pytest.raises(GitHubAuthorizationRequiredError, match=repo_access.DISPATCH_SIGN_IN):
        dispatch(pid)
    assert stored(uid) is None
    with pytest.raises(GitHubAuthorizationRequiredError):
        dispatch(pid)
    assert route.call_count == 1


def test_dispatch_ignores_a_cached_grant_once_the_authorization_is_gone(
    client: TestClient, github: respx.MockRouter
) -> None:
    uid = authorize()
    pid = _project()
    github.get(f"{API}/repos/acme/demo").mock(return_value=httpx.Response(200, json=DEMO))
    dispatch(pid)

    async def drop(session: AsyncSession) -> None:
        await github_auth.delete(session, uid)

    run_db(drop)
    with pytest.raises(GitHubAuthorizationRequiredError):
        dispatch(pid)
    # The warning on the project page keeps its contract: no authorization is never `denied`.
    assert access(client, pid) == "granted"


def test_signing_in_again_lets_the_dispatch_go_at_once(client: TestClient, github: respx.MockRouter) -> None:
    pid = _project()
    github.get(f"{API}/repos/acme/demo").mock(return_value=httpx.Response(200, json=DEMO))
    with pytest.raises(GitHubAuthorizationRequiredError):
        dispatch(pid)
    authorize()
    dispatch(pid)


def _add_repo(pid: str, repo_url: str, *, alias: str | None = None, position: int = 1) -> None:
    owner, repo = repo_access.parse_repo_url(repo_url)

    async def work(session: AsyncSession) -> None:
        session.add(
            ProjectRepository(
                project_id=uuid.UUID(pid),
                repo_url=repo_url,
                repo_slug=f"{owner}/{repo}".lower(),
                alias=alias,
                position=position,
            )
        )
        await session.commit()

    run_db(work)


def test_multi_repo_access_aggregation(client: TestClient, github: respx.MockRouter) -> None:
    authorize()
    pid = _project("https://github.com/acme/demo")
    _add_repo(pid, "https://github.com/acme/api", alias="Backend", position=1)
    _add_repo(pid, "https://github.com/acme/web", alias="Frontend", position=2)

    github.get(f"{API}/repos/acme/demo").mock(return_value=httpx.Response(200, json=DEMO))
    github.get(f"{API}/repos/acme/api").mock(return_value=httpx.Response(404))
    github.get(f"{API}/repos/acme/web").mock(return_value=httpx.Response(503))

    res = client.get(f"/api/v1/projects/{pid}/repository-access")
    assert res.status_code == 200
    body = res.json()
    assert body["access"] == "denied"
    assert body["repositories"] == [
        {"repo_url": "https://github.com/acme/demo", "label": "acme/demo", "access": "granted"},
        {"repo_url": "https://github.com/acme/api", "label": "Backend", "access": "denied"},
        {"repo_url": "https://github.com/acme/web", "label": "Frontend", "access": "unknown"},
    ]

    # When denied is resolved to granted, unknown dominates over granted.
    repo_access.clear_cache()
    github.get(f"{API}/repos/acme/api").mock(return_value=httpx.Response(200, json=repo_json("acme/api")))
    assert access(client, pid) == "unknown"

    # When all are granted, aggregate is granted.
    repo_access.clear_cache()
    github.get(f"{API}/repos/acme/web").mock(return_value=httpx.Response(200, json=repo_json("acme/web")))
    assert access(client, pid) == "granted"


def test_dispatch_partial_denial_records_audit_and_logs(
    client: TestClient, github: respx.MockRouter, caplog: pytest.LogCaptureFixture
) -> None:
    authorize()
    pid = _project("https://github.com/acme/demo")
    _add_repo(pid, "https://github.com/acme/api", alias="API", position=1)
    _add_repo(pid, "https://github.com/acme/web", alias="Web", position=2)
    _add_repo(pid, "https://github.com/acme/down", alias="Down", position=3)

    github.get(f"{API}/repos/acme/demo").mock(return_value=httpx.Response(200, json=DEMO))
    github.get(f"{API}/repos/acme/api").mock(return_value=httpx.Response(404))
    github.get(f"{API}/repos/acme/web").mock(return_value=httpx.Response(403))
    github.get(f"{API}/repos/acme/down").mock(return_value=httpx.Response(503))

    user = get_user()
    current = CurrentUser(id=user.id, github_login=user.github_login or "", email=user.email, role=user.role)

    async def work(session: AsyncSession) -> None:
        await repo_access.require_dispatch_access(session, current, uuid.UUID(pid), action="cards.run")

    with caplog.at_level(logging.WARNING, logger="app.services.repo_access"):
        with pytest.raises(RepoAccessDeniedError) as exc_info:
            run_db(work)

    err = exc_info.value
    assert err.status_code == 403
    assert err.code == "repo_access_denied"
    assert (
        str(err)
        == "Você não tem acesso no GitHub a: API, Web. Peça acesso a esses repositórios para disparar agentes neste projeto"
    )
    assert err.extra["repositories"] == [
        {"repo_url": "https://github.com/acme/api", "label": "API"},
        {"repo_url": "https://github.com/acme/web", "label": "Web"},
    ]

    async def fetch_events(session: AsyncSession) -> list[AuditEvent]:
        return list(
            await session.scalars(
                select(AuditEvent).where(AuditEvent.type == AuditEventType.DISPATCH_ACCESS_DENIED)
            )
        )

    events = run_db(fetch_events)
    assert len(events) == 1
    assert events[0].actor_id == user.id
    assert events[0].details == {
        "project_id": pid,
        "project_name": "Old",
        "action": "cards.run",
        "repositories": [
            {"repo_url": "https://github.com/acme/api", "label": "API"},
            {"repo_url": "https://github.com/acme/web", "label": "Web"},
        ],
    }

    records = [r for r in caplog.records if getattr(r, "event", None) == "dispatch_access_denied"]
    assert len(records) == 1
    assert getattr(records[0], "project_id") == pid
    assert getattr(records[0], "action") == "cards.run"
    # The formatted line (what a plain handler prints) carries the fields, not only the LogRecord extras.
    assert records[0].getMessage() == (
        f"dispatch_access_denied project_id={pid} project_name='Old' actor_id={user.id} action=cards.run "
        "repositories=https://github.com/acme/api,https://github.com/acme/web"
    )


def test_dispatch_parallel_401_serializes_session_cleanup(client: TestClient, github: respx.MockRouter) -> None:
    uid = authorize()
    pid = _project("https://github.com/acme/demo")
    _add_repo(pid, "https://github.com/acme/api", alias="API", position=1)
    github.get(f"{API}/repos/acme/demo").mock(return_value=httpx.Response(401))
    github.get(f"{API}/repos/acme/api").mock(return_value=httpx.Response(401))

    with pytest.raises(GitHubAuthorizationRequiredError):
        dispatch(pid)
    assert stored(uid) is None
