"""/api/v1/tokens: personal access tokens of the current user (contracts/tokens-api.md)."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_token
from app.models import PersonalAccessToken
from app.schemas.personal_token import PersonalTokenCreate
from app.services import personal_tokens
from tests.conftest import run_db, user_with_login


def create(client: TestClient, **overrides: Any) -> dict[str, Any]:
    payload = {"name": "Claude Code - notebook", "scope": "read", **overrides}
    response = client.post("/api/v1/tokens", json=payload)
    assert response.status_code == 201, response.text
    body: dict[str, Any] = response.json()
    return body


def parse(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


@pytest.mark.parametrize("scope", ["read", "write", "runner"])
@pytest.mark.parametrize(("days", "expected"), [(30, timedelta(days=30)), (90, timedelta(days=90)), (None, None)])
def test_create_sets_scope_and_expiry(
    client: TestClient, scope: str, days: int | None, expected: timedelta | None
) -> None:
    token = create(client, scope=scope, expires_in_days=days)
    assert token["scope"] == scope
    assert token["state"] == "active"
    assert token["token"].startswith("agd_pat_")
    assert token["token_prefix"] == token["token"][: len("agd_pat_") + 6]
    assert token["last_used_at"] is None and token["revoked_at"] is None
    if expected is None:
        assert token["expires_at"] is None
    else:
        assert parse(token["expires_at"]) - parse(token["created_at"]) == pytest.approx(expected, abs=timedelta(seconds=5))


def test_expiry_defaults_to_30_days(client: TestClient) -> None:
    token = create(client)
    assert parse(token["expires_at"]) - parse(token["created_at"]) == pytest.approx(
        timedelta(days=30), abs=timedelta(seconds=5)
    )


def test_only_the_hash_is_stored(client: TestClient) -> None:
    token = create(client)

    async def stored(session: AsyncSession) -> list[str]:
        return list((await session.scalars(select(PersonalAccessToken.token_hash))).all())

    assert run_db(stored) == [hash_token(token["token"])]


def test_list_hides_value_and_hash_newest_first(client: TestClient) -> None:
    first = create(client, name="first")
    second = create(client, name="second")
    listed = client.get("/api/v1/tokens").json()
    assert [t["id"] for t in listed] == [second["id"], first["id"]]
    for item in listed:
        assert "token" not in item and "token_hash" not in item
        assert set(item) == {
            "id",
            "name",
            "scope",
            "token_prefix",
            "created_at",
            "expires_at",
            "last_used_at",
            "revoked_at",
            "state",
        }


def _issue_for(owner: str, name: str = "theirs") -> str:
    owner_id = user_with_login(owner).id

    async def work(session: AsyncSession) -> str:
        issued = await personal_tokens.issue(session, owner_id, PersonalTokenCreate(name=name, scope="write"))
        return str(issued.id)

    return run_db(work)


def test_list_shows_only_the_current_users_tokens(client: TestClient) -> None:
    _issue_for("someone-else")
    mine = create(client)
    assert [t["id"] for t in client.get("/api/v1/tokens").json()] == [mine["id"]]


def test_duplicate_active_name_conflicts_but_revoked_name_is_reusable(client: TestClient) -> None:
    token = create(client, name="laptop")
    response = client.post("/api/v1/tokens", json={"name": " laptop ", "scope": "write"})
    assert response.status_code == 409
    assert response.json()["code"] == "conflict"
    assert client.delete(f"/api/v1/tokens/{token['id']}").status_code == 204
    assert create(client, name="laptop")["state"] == "active"


@pytest.mark.parametrize(
    "payload",
    [
        {"name": "", "scope": "read"},
        {"name": "   ", "scope": "read"},
        {"name": "x" * 101, "scope": "read"},
        {"name": "ok", "scope": "admin"},
        {"name": "ok"},
        {"name": "ok", "scope": "read", "expires_in_days": 7},
        {"name": "ok", "scope": "read", "unexpected": True},
    ],
)
def test_invalid_payloads_are_422(client: TestClient, payload: dict[str, Any]) -> None:
    assert client.post("/api/v1/tokens", json=payload).status_code == 422


def test_revoke_marks_revoked_and_is_idempotent(client: TestClient) -> None:
    token = create(client)
    assert client.delete(f"/api/v1/tokens/{token['id']}").status_code == 204
    assert client.delete(f"/api/v1/tokens/{token['id']}").status_code == 204
    [listed] = client.get("/api/v1/tokens").json()
    assert listed["state"] == "revoked"
    assert listed["revoked_at"] is not None


def test_revoke_someone_elses_token_is_404(client: TestClient) -> None:
    theirs = _issue_for("someone-else")
    response = client.delete(f"/api/v1/tokens/{theirs}")
    assert response.status_code == 404
    assert response.json()["code"] == "not_found"


def test_revoke_unknown_token_is_404(client: TestClient) -> None:
    assert client.delete("/api/v1/tokens/6b1e0000-0000-4000-8000-000000000000").status_code == 404


def test_expired_state_is_derived(client: TestClient) -> None:
    token = create(client)

    async def expire(session: AsyncSession) -> None:
        row = await session.get(PersonalAccessToken, uuid.UUID(token["id"]))
        assert row is not None
        row.expires_at = datetime.now(UTC) - timedelta(minutes=1)

    run_db(expire)
    [listed] = client.get("/api/v1/tokens").json()
    assert listed["state"] == "expired"
