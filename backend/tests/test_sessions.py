"""Session cookie authentication in AuthMiddleware (research R2, R4; contracts/auth-api.md)."""

from collections.abc import Callable
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.websockets import WebSocketDisconnect

from app.core.security import hash_token
from app.models import User, UserSession, UserStatus
from app.models.mixins import utcnow
from app.schemas.personal_token import as_utc
from app.schemas.ws_messages import RUNNER_PROTOCOL_VERSION
from app.services.sessions import SESSION_COOKIE
from tests.conftest import bearer, expire_session, get_user, issue, make_project, run_db

Login = Callable[..., tuple[TestClient, Any]]
NEW_PROJECT = {"name": "P", "repositories": [{"repo_url": "https://github.com/acme/p"}]}


def _session_row(cookie: str) -> UserSession:
    async def work(session: AsyncSession) -> UserSession:
        row = await session.scalar(select(UserSession).where(UserSession.token_hash == hash_token(cookie)))
        assert row is not None
        return row

    return run_db(work)


def _set_last_seen(cookie: str, ago: timedelta) -> None:
    async def work(session: AsyncSession) -> None:
        row = await session.scalar(select(UserSession).where(UserSession.token_hash == hash_token(cookie)))
        assert row is not None
        row.last_seen_at = utcnow() - ago

    run_db(work)


def test_a_valid_cookie_authenticates_its_user(client: TestClient) -> None:
    me = client.get("/api/v1/me").json()
    assert (me["id"], me["auth_method"]) == (str(get_user().id), "session")


def test_no_credential_is_401_without_a_basic_challenge(anonymous_client: TestClient) -> None:
    response = anonymous_client.get("/api/v1/projects")
    assert response.status_code == 401
    assert response.json() == {"detail": "Authentication required", "code": "unauthenticated"}
    assert "www-authenticate" not in response.headers


@pytest.mark.parametrize("cookie", ["unknown", ""])
def test_unknown_cookie_is_401_and_cleared(anonymous_client: TestClient, cookie: str) -> None:
    anonymous_client.cookies.set(SESSION_COOKIE, cookie)
    response = anonymous_client.get("/api/v1/projects")
    assert response.status_code == 401
    if cookie:
        assert response.headers["set-cookie"].startswith(f"{SESSION_COOKIE}=")
        assert "Max-Age=0" in response.headers["set-cookie"]


def test_expired_session_is_401(client: TestClient) -> None:
    expire_session(client.cookies[SESSION_COOKIE])
    assert client.get("/api/v1/projects").status_code == 401


def test_session_of_a_disabled_user_is_401(client: TestClient) -> None:
    admin_id = get_user().id

    async def disable(session: AsyncSession) -> None:
        user = await session.get(User, admin_id)
        assert user is not None
        user.status = UserStatus.DISABLED

    run_db(disable)
    assert client.get("/api/v1/me").status_code == 401


def test_use_slides_the_expiry_at_most_once_a_minute(client: TestClient) -> None:
    cookie = client.cookies[SESSION_COOKIE]
    _set_last_seen(cookie, timedelta(seconds=10))
    before = _session_row(cookie)
    response = client.get("/api/v1/me")
    assert "set-cookie" not in response.headers
    assert as_utc(_session_row(cookie).expires_at) == as_utc(before.expires_at)

    _set_last_seen(cookie, timedelta(minutes=2))
    response = client.get("/api/v1/me")
    assert response.headers["set-cookie"].startswith(f"{SESSION_COOKIE}={cookie}")
    assert "Max-Age=1209600" in response.headers["set-cookie"]
    assert "HttpOnly" in response.headers["set-cookie"]
    assert "SameSite=Lax" in response.headers["set-cookie"]
    row = _session_row(cookie)
    assert as_utc(row.expires_at) > utcnow() + timedelta(days=13, hours=23)


def test_writes_with_the_cookie_need_an_allowed_origin(client: TestClient) -> None:
    del client.headers["Origin"]
    response = client.post("/api/v1/projects", json=NEW_PROJECT)
    assert response.status_code == 403
    assert response.json() == {"detail": "Request origin not allowed", "code": "origin_not_allowed"}
    response = client.post("/api/v1/projects", json=NEW_PROJECT, headers={"Origin": "https://evil.example"})
    assert response.status_code == 403
    assert client.get("/api/v1/projects").json() == []
    assert client.post("/api/v1/projects", json=NEW_PROJECT, headers={"Origin": "http://testserver"}).status_code == 201


def test_tokens_are_exempt_from_the_origin_check(anonymous_client: TestClient) -> None:
    _, token = issue()
    assert anonymous_client.post("/api/v1/projects", json=NEW_PROJECT, headers=bearer(token)).status_code == 201


def test_browser_websocket_needs_the_cookie_and_an_allowed_origin(
    client: TestClient, anonymous_client: TestClient
) -> None:
    project = make_project(client)
    path = f"/ws/clients?project_id={project['id']}"
    with pytest.raises(WebSocketDisconnect):
        with anonymous_client.websocket_connect(path):
            pass
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(path, headers={"Origin": "https://evil.example"}):
            pass
    with client.websocket_connect(path) as ws:
        assert ws.receive_json()["type"] == "RUNNER_STATUS"


def test_runner_socket_and_health_stay_open(client: TestClient, anonymous_client: TestClient) -> None:
    project = make_project(client)
    assert anonymous_client.get("/health").json() == {"status": "ok"}
    with anonymous_client.websocket_connect("/ws/runners") as ws:
        ws.send_json(
            {"type": "RUNNER_REGISTER", "token": project["runner_token"], "runner_name": "r", "protocol_version": RUNNER_PROTOCOL_VERSION}
        )
        assert ws.receive_json()["type"] == "RUNNER_REGISTERED"


def test_each_user_sees_their_own_identity(client: TestClient, login_as: Login) -> None:
    member, user = login_as(role="member")
    assert member.get("/api/v1/me").json()["id"] == str(user.id)
    assert client.get("/api/v1/me").json()["id"] == str(get_user().id)
