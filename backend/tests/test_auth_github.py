"""Sign in with GitHub: authorization flow, user matching, refusals, logout (contracts/auth-api.md, research R5)."""

import base64
import hashlib
import json
from collections.abc import Iterator
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
import respx
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.cookies import OAUTH_COOKIE
from app.models import AuditEvent, GitHubAuthorization, User, UserSession
from app.services.sessions import SESSION_COOKIE
from tests.conftest import ORIGIN, get_user, make_user, other_client, run_db

GITHUB_ID = 4242
ACCESS = {
    "access_token": "ghu_access",
    "expires_in": 28800,
    "refresh_token": "ghr_refresh",
    "refresh_token_expires_in": 15897600,
    "token_type": "bearer",
    "scope": "",
}


@pytest.fixture
def github() -> Iterator[respx.MockRouter]:
    with respx.mock(assert_all_called=False) as router:
        yield router


def fake_github(
    router: respx.MockRouter,
    *,
    login: str = "octocat",
    github_id: int = GITHUB_ID,
    emails: list[dict[str, Any]] | None = None,
    token_response: httpx.Response | None = None,
) -> respx.Route:
    exchange = router.post("https://github.com/login/oauth/access_token").mock(
        return_value=token_response or httpx.Response(200, json=ACCESS)
    )
    router.get("https://api.github.com/user").mock(
        return_value=httpx.Response(
            200, json={"id": github_id, "login": login, "name": "Mona Lisa", "avatar_url": "https://avatars/1"}
        )
    )
    router.get("https://api.github.com/user/emails").mock(
        return_value=httpx.Response(
            200, json=emails if emails is not None else [{"email": "mona@example.com", "verified": True, "primary": True}]
        )
    )
    return exchange


def start(anon: TestClient, next_path: str = "/projects/x") -> tuple[str, dict[str, list[str]]]:
    """Starts the flow; (state, query sent to GitHub)."""
    response = anon.get("/api/v1/auth/github/login", params={"next": next_path}, follow_redirects=False)
    assert response.status_code == 302
    query = parse_qs(urlsplit(response.headers["location"]).query)
    return query["state"][0], query


def callback(anon: TestClient, state: str, code: str = "the-code") -> httpx.Response:
    return anon.get("/api/v1/auth/github/callback", params={"code": code, "state": state}, follow_redirects=False)


def login(anon: TestClient, next_path: str = "/projects/x") -> httpx.Response:
    state, _ = start(anon, next_path)
    return callback(anon, state)


def user_by_email(email: str) -> User | None:
    async def work(session: AsyncSession) -> User | None:
        found: User | None = await session.scalar(select(User).where(User.email == email))
        return found

    return run_db(work)


def events() -> list[tuple[str, str | None, str | None]]:
    async def work(session: AsyncSession) -> list[tuple[str, str | None, str | None]]:
        rows = await session.scalars(select(AuditEvent).order_by(AuditEvent.created_at, AuditEvent.id))
        return [(row.type.value, row.github_login, row.reason) for row in rows]

    return run_db(work)


def count(model: type) -> int:
    async def work(session: AsyncSession) -> int:
        return len(list(await session.scalars(select(model))))

    return run_db(work)


def refused_with(response: httpx.Response, reason: str) -> None:
    assert response.status_code == 302
    assert response.headers["location"] == f"/login?error={reason}"
    assert SESSION_COOKIE not in response.cookies


# ---------- starting the flow ----------


def test_login_redirects_to_github_with_state_and_pkce(anonymous_client: TestClient) -> None:
    response = anonymous_client.get("/api/v1/auth/github/login", params={"next": "/a"}, follow_redirects=False)
    assert response.status_code == 302
    parts = urlsplit(response.headers["location"])
    assert f"{parts.scheme}://{parts.netloc}{parts.path}" == "https://github.com/login/oauth/authorize"
    query = parse_qs(parts.query)
    assert query["client_id"] == ["Iv23test"]
    assert query["redirect_uri"] == ["http://testserver/api/v1/auth/github/callback"]
    assert query["code_challenge_method"] == ["S256"]
    assert len(query["state"][0]) >= 32
    cookie = response.headers["set-cookie"]
    assert cookie.startswith(f"{OAUTH_COOKIE}=")
    assert "HttpOnly" in cookie and "Path=/api/v1/auth/github" in cookie and "Max-Age=600" in cookie


def test_the_code_verifier_matches_the_challenge(anonymous_client: TestClient, github: respx.MockRouter) -> None:
    make_user(email="mona@example.com", status="pending")
    exchange = fake_github(github)
    state, query = start(anonymous_client)
    callback(anonymous_client, state)
    form = parse_qs(exchange.calls.last.request.content.decode())
    verifier = form["code_verifier"][0]
    expected = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    assert query["code_challenge"] == [expected]
    assert form["code"] == ["the-code"]
    assert form["client_secret"] == ["test-secret"]


@pytest.mark.parametrize("next_path", ["//evil.example", "https://evil.example", "evil", "/\\evil.example"])
def test_unsafe_next_falls_back_to_root(
    anonymous_client: TestClient, github: respx.MockRouter, next_path: str
) -> None:
    make_user(email="mona@example.com", status="pending")
    fake_github(github)
    assert login(anonymous_client, next_path).headers["location"] == "/"


# ---------- successful logins ----------


def test_first_login_links_the_pending_user(anonymous_client: TestClient, github: respx.MockRouter) -> None:
    make_user(email="mona@example.com", status="pending")
    fake_github(github)
    response = login(anonymous_client)
    assert response.status_code == 302
    assert response.headers["location"] == "/projects/x"
    set_cookies = response.headers.get_list("set-cookie")
    assert any(c.startswith(f"{OAUTH_COOKIE}=") and "Max-Age=0" in c for c in set_cookies)
    assert any(c.startswith(f"{SESSION_COOKIE}=") and "Max-Age=1209600" in c for c in set_cookies)
    user = user_by_email("mona@example.com")
    assert user is not None
    assert (user.status.value, user.github_id, user.github_login, user.name, user.avatar_url) == (
        "active",
        GITHUB_ID,
        "octocat",
        "Mona Lisa",
        "https://avatars/1",
    )
    assert user.last_login_at is not None
    assert events() == [("account_linked", "octocat", None), ("login", "octocat", None)]
    assert count(GitHubAuthorization) == 1
    anonymous_client.headers.update(ORIGIN)
    me = anonymous_client.get("/api/v1/me").json()
    assert (me["github_login"], me["auth_method"]) == ("octocat", "session")


def test_stored_github_tokens_are_encrypted(anonymous_client: TestClient, github: respx.MockRouter) -> None:
    make_user(email="mona@example.com", status="pending")
    fake_github(github)
    login(anonymous_client)

    async def work(session: AsyncSession) -> GitHubAuthorization:
        row = await session.scalar(select(GitHubAuthorization))
        assert row is not None
        return row

    row = run_db(work)
    assert "ghu_access" not in row.access_token_enc and "ghr_refresh" not in row.refresh_token_enc


def test_linked_users_are_found_by_github_id_after_changing_email(
    anonymous_client: TestClient, github: respx.MockRouter
) -> None:
    make_user(email="old@example.com", github_id=GITHUB_ID, github_login="old-login")
    fake_github(github, login="new-login", emails=[{"email": "new@example.com", "verified": True, "primary": True}])
    assert login(anonymous_client).headers["location"] == "/projects/x"
    user = user_by_email("old@example.com")
    assert user is not None and user.github_login == "new-login"
    assert events() == [("login", "new-login", None)]


def test_email_match_ignores_case_and_spaces(anonymous_client: TestClient, github: respx.MockRouter) -> None:
    make_user(email="mona@example.com", status="pending")
    fake_github(github, emails=[{"email": "  Mona@Example.COM ", "verified": True, "primary": False}])
    assert login(anonymous_client).headers["location"] == "/projects/x"


def test_any_verified_email_matches(anonymous_client: TestClient, github: respx.MockRouter) -> None:
    make_user(email="work@example.com", status="pending")
    fake_github(
        github,
        emails=[
            {"email": "home@example.com", "verified": True, "primary": True},
            {"email": "work@example.com", "verified": True, "primary": False},
        ],
    )
    assert login(anonymous_client).headers["location"] == "/projects/x"


def test_logout_ends_the_session(anonymous_client: TestClient, github: respx.MockRouter) -> None:
    make_user(email="mona@example.com", status="pending")
    fake_github(github)
    login(anonymous_client)
    anonymous_client.headers.update(ORIGIN)
    response = anonymous_client.post("/api/v1/auth/logout")
    assert response.status_code == 204
    assert "Max-Age=0" in response.headers["set-cookie"]
    assert anonymous_client.get("/api/v1/me").status_code == 401
    assert count(UserSession) == 1  # only the fixture admin's
    assert events()[-1][0] == "logout"
    assert anonymous_client.post("/api/v1/auth/logout").status_code == 204


def test_logout_needs_an_allowed_origin(client: TestClient) -> None:
    response = client.post("/api/v1/auth/logout", headers={"Origin": "https://evil.example"})
    assert response.status_code == 403
    assert client.get("/api/v1/me").status_code == 200


# ---------- refusals ----------


def test_unknown_email_is_refused_and_nobody_is_created(
    anonymous_client: TestClient, github: respx.MockRouter
) -> None:
    fake_github(github, login="stranger", emails=[{"email": "stranger@example.com", "verified": True, "primary": True}])
    users = count(User)
    refused_with(login(anonymous_client), "email_not_authorized")
    assert count(User) == users
    assert events() == [("login_refused", "stranger", "email_not_authorized")]


def test_unverified_email_does_not_count(anonymous_client: TestClient, github: respx.MockRouter) -> None:
    make_user(email="mona@example.com", status="pending")
    fake_github(github, emails=[{"email": "mona@example.com", "verified": False, "primary": True}])
    refused_with(login(anonymous_client), "email_not_authorized")
    user = user_by_email("mona@example.com")
    assert user is not None and user.status.value == "pending"


@pytest.mark.parametrize("linked", [True, False])
def test_disabled_users_are_refused(anonymous_client: TestClient, github: respx.MockRouter, linked: bool) -> None:
    make_user(email="mona@example.com", status="disabled", github_id=GITHUB_ID if linked else None)
    fake_github(github)
    refused_with(login(anonymous_client), "user_disabled")


def test_email_linked_to_another_account_is_refused(anonymous_client: TestClient, github: respx.MockRouter) -> None:
    make_user(email="mona@example.com", github_id=999)
    fake_github(github)
    refused_with(login(anonymous_client), "github_account_mismatch")
    assert events() == [("login_refused", "octocat", "github_account_mismatch")]


def test_two_pending_matches_are_refused_without_linking(
    anonymous_client: TestClient, github: respx.MockRouter
) -> None:
    make_user(email="home@example.com", status="pending")
    make_user(email="work@example.com", status="pending")
    fake_github(
        github,
        emails=[
            {"email": "home@example.com", "verified": True, "primary": True},
            {"email": "work@example.com", "verified": True, "primary": False},
        ],
    )
    refused_with(login(anonymous_client), "multiple_matches")
    for email in ("home@example.com", "work@example.com"):
        user = user_by_email(email)
        assert user is not None and user.github_id is None


def test_wrong_state_is_refused(anonymous_client: TestClient, github: respx.MockRouter) -> None:
    exchange = fake_github(github)
    start(anonymous_client)
    refused_with(callback(anonymous_client, "forged-state"), "state_invalid")
    assert not exchange.called
    assert events() == [("login_refused", None, "state_invalid")]


def test_callback_without_the_flow_cookie_is_refused(
    anonymous_client: TestClient, client: TestClient, github: respx.MockRouter
) -> None:
    fake_github(github)
    state, _ = start(anonymous_client)
    # Another browser (no flow cookie) replaying the callback URL.
    other = other_client(client)
    refused_with(callback(other, state), "state_invalid")


def test_the_flow_cookie_is_single_use(anonymous_client: TestClient, github: respx.MockRouter) -> None:
    make_user(email="mona@example.com", status="pending")
    fake_github(github)
    state, _ = start(anonymous_client)
    assert callback(anonymous_client, state).headers["location"] == "/projects/x"
    refused_with(callback(anonymous_client, state), "state_invalid")


def test_expired_flow_is_refused(
    anonymous_client: TestClient, github: respx.MockRouter, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.services import auth_login

    fake_github(github)
    state, _ = start(anonymous_client)
    monkeypatch.setattr(auth_login, "OAUTH_TTL_SECONDS", -1)
    refused_with(callback(anonymous_client, state), "state_invalid")


def test_cancelled_on_github(anonymous_client: TestClient) -> None:
    start(anonymous_client)
    response = anonymous_client.get(
        "/api/v1/auth/github/callback", params={"error": "access_denied", "state": "x"}, follow_redirects=False
    )
    assert response.headers["location"] == "/login?error=cancelled"
    assert "Max-Age=0" in response.headers["set-cookie"]


@pytest.mark.parametrize(
    "token_response",
    [httpx.Response(500), httpx.Response(200, json={"error": "bad_verification_code"})],
    ids=["github-down", "bad-code"],
)
def test_github_failures_are_refused(
    anonymous_client: TestClient, github: respx.MockRouter, token_response: httpx.Response
) -> None:
    make_user(email="mona@example.com", status="pending")
    fake_github(github, token_response=token_response)
    refused_with(login(anonymous_client), "github_error")


def test_network_errors_are_refused(anonymous_client: TestClient, github: respx.MockRouter) -> None:
    github.post("https://github.com/login/oauth/access_token").mock(side_effect=httpx.ConnectTimeout("slow"))
    refused_with(login(anonymous_client), "github_error")


def test_refusals_never_log_tokens(
    anonymous_client: TestClient, github: respx.MockRouter, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level("DEBUG")
    fake_github(github)
    login(anonymous_client)
    assert "ghu_access" not in caplog.text and "ghr_refresh" not in caplog.text and "test-secret" not in caplog.text


def test_the_fixture_admin_is_untouched(anonymous_client: TestClient, github: respx.MockRouter) -> None:
    admin = get_user()
    assert admin.github_id is not None
    fake_github(github, github_id=admin.github_id)
    # Signing in with the admin's own GitHub account finds them by github_id.
    assert login(anonymous_client).headers["location"] == "/projects/x"
    assert json.dumps(events()).count("account_linked") == 0


def test_access_log_hides_the_callback_code() -> None:
    import logging

    from app.main import RedactOAuthCallback

    record = logging.LogRecord(
        "uvicorn.access",
        logging.INFO,
        __file__,
        1,
        '%s - "%s %s HTTP/%s" %d',
        ("1.2.3.4:5", "GET", "/api/v1/auth/github/callback?code=secret&state=s", "1.1", 302),
        None,
    )
    RedactOAuthCallback().filter(record)
    assert "secret" not in record.getMessage()
    assert "/api/v1/auth/github/callback?[redacted]" in record.getMessage()
