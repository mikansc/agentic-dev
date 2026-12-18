"""User management and audit trail (contracts/users-api.md, US2)."""

from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import GitHubAuthorization, User, UserGitHubPat, UserSession
from app.models.mixins import utcnow
from tests.conftest import bearer, get_user, issue, make_session, make_user, other_client, run_db, sign_in

Login = Callable[..., tuple[TestClient, User]]


def create(client: TestClient, email: str = "dev@example.com", role: str = "member") -> dict[str, Any]:
    response = client.post("/api/v1/users", json={"email": email, "role": role})
    assert response.status_code == 201, response.text
    return response.json()


def audit_types(client: TestClient, **params: Any) -> list[str]:
    return [event["type"] for event in client.get("/api/v1/audit-events", params=params).json()["items"]]


def count_for(model: type, user_id: Any) -> int:
    async def work(session: AsyncSession) -> int:
        column = model.user_id
        return len(list(await session.scalars(select(model).where(column == user_id))))

    return run_db(work)


# ---------- listing and creating ----------


def test_create_registers_a_pending_user(client: TestClient) -> None:
    user = create(client, email="  Dev@Example.com ")
    admin = get_user()
    assert (user["email"], user["role"], user["status"], user["github_login"], user["is_root"]) == (
        "dev@example.com",
        "member",
        "pending",
        None,
        False,
    )
    assert user["invited_by"] == {"id": str(admin.id), "email": admin.email, "github_login": "admin"}
    event = client.get("/api/v1/audit-events").json()["items"][0]
    assert (event["type"], event["actor"]["id"], event["target"]["id"]) == ("user_created", str(admin.id), user["id"])


def test_list_shows_every_user_newest_first(client: TestClient) -> None:
    create(client, "a@example.com")
    create(client, "b@example.com")
    emails = [u["email"] for u in client.get("/api/v1/users").json()]
    assert emails[:2] == ["b@example.com", "a@example.com"]
    assert "admin@example.com" in emails
    assert [u["email"] for u in client.get("/api/v1/users", params={"limit": 1, "offset": 1}).json()] == ["a@example.com"]


@pytest.mark.parametrize("email", ["dev@example.com", "DEV@example.com"])
def test_duplicate_email_conflicts(client: TestClient, email: str) -> None:
    create(client)
    response = client.post("/api/v1/users", json={"email": email})
    assert response.status_code == 409
    assert (response.json()["code"], response.json()["field"]) == ("conflict", "email")


@pytest.mark.parametrize("email", ["", "no-at-sign", "a@b", "a b@c.com"])
def test_invalid_email_is_422(client: TestClient, email: str) -> None:
    assert client.post("/api/v1/users", json={"email": email}).status_code == 422


# ---------- editing ----------


def test_email_of_a_pending_user_can_be_fixed(client: TestClient) -> None:
    user = create(client, "typo@exampel.com")
    response = client.patch(f"/api/v1/users/{user['id']}", json={"email": "right@example.com"})
    assert response.status_code == 200
    assert response.json()["email"] == "right@example.com"
    event = client.get("/api/v1/audit-events").json()["items"][0]
    assert (event["type"], event["details"]) == ("email_changed", {"from": "typo@exampel.com", "to": "right@example.com"})


def test_email_is_locked_after_the_first_sign_in(client: TestClient) -> None:
    active = make_user(email="active@example.com")
    response = client.patch(f"/api/v1/users/{active.id}", json={"email": "other@example.com"})
    assert (response.status_code, response.json()["code"]) == (409, "email_locked")


def test_email_change_to_a_taken_one_conflicts(client: TestClient) -> None:
    user = create(client, "one@example.com")
    create(client, "two@example.com")
    response = client.patch(f"/api/v1/users/{user['id']}", json={"email": "two@example.com"})
    assert response.status_code == 409


def test_role_changes_are_audited(client: TestClient) -> None:
    user = create(client)
    assert client.patch(f"/api/v1/users/{user['id']}", json={"role": "admin"}).json()["role"] == "admin"
    event = client.get("/api/v1/audit-events").json()["items"][0]
    assert (event["type"], event["details"]) == ("role_changed", {"from": "member", "to": "admin"})


def test_root_role_cannot_change(client: TestClient) -> None:
    root = make_user(email="root@example.com", role="admin", is_root=True)
    response = client.patch(f"/api/v1/users/{root.id}", json={"role": "member"})
    assert (response.status_code, response.json()["code"]) == (409, "root_protected")


def test_unknown_user_is_404(client: TestClient) -> None:
    assert client.patch("/api/v1/users/6b1e0000-0000-4000-8000-000000000000", json={"role": "admin"}).status_code == 404


# ---------- deactivation ----------


def test_deactivate_cuts_sessions_tokens_and_github_access(client: TestClient, login_as: Login) -> None:
    member, user = login_as(role="member")
    _, token = issue(owner=user.id)

    async def authorize(session: AsyncSession) -> None:
        session.add(
            GitHubAuthorization(
                user_id=user.id,
                access_token_enc="x",
                access_expires_at=utcnow(),
                refresh_token_enc="y",
                refresh_expires_at=utcnow(),
            )
        )
        session.add(
            UserGitHubPat(
                user_id=user.id,
                token_enc="encrypted-pat",
                token_type="classic",
                github_login=user.github_login,
                scopes="repo",
            )
        )

    run_db(authorize)
    assert member.get("/api/v1/me").status_code == 200
    response = client.post(f"/api/v1/users/{user.id}/deactivate")
    assert (response.status_code, response.json()["status"]) == (200, "disabled")
    assert member.get("/api/v1/me").status_code == 401
    assert client.get("/api/v1/projects", headers=bearer(token)).status_code == 401
    assert count_for(UserSession, user.id) == 0
    assert count_for(GitHubAuthorization, user.id) == 0
    assert count_for(UserGitHubPat, user.id) == 0
    assert audit_types(client)[0] == "user_disabled"
    # Idempotent.
    assert client.post(f"/api/v1/users/{user.id}/deactivate").status_code == 200


def test_root_cannot_be_disabled(client: TestClient) -> None:
    root = make_user(email="root@example.com", role="admin", is_root=True)
    response = client.post(f"/api/v1/users/{root.id}/deactivate")
    assert (response.status_code, response.json()["code"]) == (409, "root_protected")


def test_admins_cannot_disable_themselves(client: TestClient) -> None:
    response = client.post(f"/api/v1/users/{get_user().id}/deactivate")
    assert (response.status_code, response.json()["code"]) == (409, "self_deactivation")


def test_reactivate_restores_access_but_not_tokens(client: TestClient, login_as: Login) -> None:
    _, user = login_as(role="member")
    _, token = issue(owner=user.id)
    client.post(f"/api/v1/users/{user.id}/deactivate")
    response = client.post(f"/api/v1/users/{user.id}/reactivate")
    assert response.json()["status"] == "active"
    assert audit_types(client)[0] == "user_reactivated"
    assert client.get("/api/v1/projects", headers=bearer(token)).status_code == 401
    again = other_client(client)
    sign_in(again, make_session(user.id))
    assert again.get("/api/v1/me").status_code == 200


def test_reactivating_someone_who_never_signed_in_makes_them_pending(client: TestClient) -> None:
    user = create(client)
    client.post(f"/api/v1/users/{user['id']}/deactivate")
    assert client.post(f"/api/v1/users/{user['id']}/reactivate").json()["status"] == "pending"


# ---------- permissions ----------


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/api/v1/users"),
        ("POST", "/api/v1/users"),
        ("PATCH", "/api/v1/users/6b1e0000-0000-4000-8000-000000000000"),
        ("POST", "/api/v1/users/6b1e0000-0000-4000-8000-000000000000/deactivate"),
        ("POST", "/api/v1/users/6b1e0000-0000-4000-8000-000000000000/reactivate"),
        ("GET", "/api/v1/audit-events"),
    ],
)
def test_members_are_forbidden(login_as: Login, method: str, path: str) -> None:
    member, _ = login_as(role="member")
    response = member.request(method, path, json={"email": "x@example.com"})
    assert response.status_code == 403
    assert response.json()["permission"] == "users.manage"


def test_admin_read_token_lists_but_cannot_create(client: TestClient) -> None:
    _, token = issue(scope="read")
    assert client.get("/api/v1/users", headers=bearer(token)).status_code == 200
    response = client.post("/api/v1/users", json={"email": "x@example.com"}, headers=bearer(token))
    assert response.status_code == 403


# ---------- audit trail ----------


def test_audit_is_paginated_newest_first_and_filters_by_user(client: TestClient) -> None:
    first = create(client, "one@example.com")
    create(client, "two@example.com")
    client.patch(f"/api/v1/users/{first['id']}", json={"role": "admin"})
    page = client.get("/api/v1/audit-events", params={"limit": 2}).json()
    assert [e["type"] for e in page["items"]] == ["role_changed", "user_created"]
    assert page["next_offset"] == 2
    last = client.get("/api/v1/audit-events", params={"limit": 2, "offset": 2}).json()
    assert (len(last["items"]), last["next_offset"]) == (1, None)
    assert audit_types(client, user_id=first["id"]) == ["role_changed", "user_created"]
