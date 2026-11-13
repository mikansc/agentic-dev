"""GET /api/v1/runner/whoami: `setup` checks the runner token and learns why it is refused (AD-138, D8)."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import User, UserStatus
from app.services import personal_tokens
from tests.conftest import bearer, get_user, issue, run_db, user_with_login

WHOAMI = "/api/v1/runner/whoami"


def test_runner_token_identifies_its_owner(anonymous_client: TestClient) -> None:
    alice = user_with_login("alice")
    _, token = issue(owner=alice.id, scope="runner", name="laptop")
    response = anonymous_client.get(WHOAMI, headers=bearer(token))
    assert response.status_code == 200
    body = response.json()
    assert (body["user_id"], body["github_login"], body["token_name"], body["scope"]) == (
        str(alice.id),
        "alice",
        "laptop",
        "runner",
    )
    assert token.startswith(body["token_prefix"])
    assert token not in response.text


@pytest.mark.parametrize("header", [None, "Bearer", "Bearer agd_pat_unknown", "Basic abc"])
def test_missing_or_unknown_token_is_invalid(anonymous_client: TestClient, header: str | None) -> None:
    headers = {"Authorization": header} if header else {}
    response = anonymous_client.get(WHOAMI, headers=headers)
    assert response.status_code == 401
    assert response.json()["code"] == "token_invalid"


@pytest.mark.parametrize("scope", ["read", "write"])
def test_other_scopes_are_refused(anonymous_client: TestClient, scope: str) -> None:
    _, token = issue(owner="alice", scope=scope)
    response = anonymous_client.get(WHOAMI, headers=bearer(token))
    assert response.status_code == 403
    assert response.json()["code"] == "token_scope_not_runner"


def test_revoked_token_is_refused(client: TestClient) -> None:
    token_id, token = issue(scope="runner")
    admin_id = get_user().id

    async def revoke(session: AsyncSession) -> None:
        await personal_tokens.revoke(session, admin_id, uuid.UUID(token_id))

    run_db(revoke)
    response = client.get(WHOAMI, headers=bearer(token))
    assert (response.status_code, response.json()["code"]) == (401, "token_revoked")


def test_expired_token_is_refused(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    _, token = issue(scope="runner")
    monkeypatch.setattr(personal_tokens, "utcnow", lambda: datetime.now(UTC) + timedelta(days=31))
    response = client.get(WHOAMI, headers=bearer(token))
    assert (response.status_code, response.json()["code"]) == (401, "token_expired")


def test_token_of_a_disabled_user_is_refused(client: TestClient) -> None:
    owner = user_with_login("leaver")
    _, token = issue(owner=owner.id, scope="runner")

    async def disable(session: AsyncSession) -> None:
        user = await session.get(User, owner.id)
        assert user is not None
        user.status = UserStatus.DISABLED

    run_db(disable)
    response = client.get(WHOAMI, headers=bearer(token))
    assert (response.status_code, response.json()["code"]) == (401, "user_inactive")


def test_session_cookie_alone_is_not_enough(client: TestClient) -> None:
    # The fixture's client is signed in; whoami still asks for a runner token.
    assert client.get(WHOAMI).json()["code"] == "token_invalid"


def test_runner_token_stays_refused_on_the_rest_of_the_api(client: TestClient) -> None:
    _, token = issue(scope="runner")
    assert client.get("/api/v1/me", headers=bearer(token)).json()["code"] == "runner_scope_not_allowed"
