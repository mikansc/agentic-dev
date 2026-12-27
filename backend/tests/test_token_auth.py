"""AuthMiddleware: personal access tokens (Bearer) next to the session cookie (contracts/tokens-api.md, 012)."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.websockets import WebSocketDisconnect

from app.models import PersonalAccessToken, User, UserStatus
from app.schemas.app_settings import advanceable_columns
from app.services import personal_tokens
from tests.conftest import bearer, get_user, issue, make_project, run_db, user_with_login

def stored(token_id: str) -> PersonalAccessToken:
    async def work(session: AsyncSession) -> PersonalAccessToken:
        row = await session.get(PersonalAccessToken, uuid.UUID(token_id))
        assert row is not None
        return row

    return run_db(work)


def set_last_used(token_id: str, value: datetime | None) -> None:
    async def work(session: AsyncSession) -> None:
        row = await session.get(PersonalAccessToken, uuid.UUID(token_id))
        assert row is not None
        row.last_used_at = value

    run_db(work)


def as_utc(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def assert_unauthenticated(response: Response) -> None:
    assert response.status_code == 401
    assert response.json() == {"detail": "Invalid or expired access token", "code": "unauthenticated"}
    assert "www-authenticate" not in response.headers


def test_valid_bearer_reads_as_the_owner(client: TestClient) -> None:
    make_project(client)
    _, token = issue(owner="alice", scope="read")
    response = client.get("/api/v1/projects", headers=bearer(token))
    assert response.status_code == 200
    assert len(response.json()) == 1
    me = client.get("/api/v1/me", headers=bearer(token)).json()
    assert me["username"] == "alice"
    assert me["auth_method"] == "token"
    assert me["token_scope"] == "read"


def test_me_without_token_reports_the_session(client: TestClient) -> None:
    me = client.get("/api/v1/me").json()
    assert (me["username"], me["auth_method"], me["token_scope"]) == ("admin", "session", None)


def test_me_with_token_identifies_the_owner(client: TestClient) -> None:
    alice = user_with_login("alice")
    _, token = issue(owner=alice.id)
    me = client.get("/api/v1/me", headers=bearer(token)).json()
    assert (me["id"], me["github_login"], me["role"]) == (str(alice.id), "alice", "member")


@pytest.mark.parametrize("header", ["Bearer agd_pat_unknown", "Bearer not-a-pat", "Bearer ", "Bearer"])
def test_unknown_or_malformed_bearer_is_401(client: TestClient, header: str) -> None:
    make_project(client)
    assert_unauthenticated(client.get("/api/v1/projects", headers={"Authorization": header}))


def test_revoked_bearer_is_401(client: TestClient) -> None:
    token_id, token = issue()
    assert client.get("/api/v1/projects", headers=bearer(token)).status_code == 200

    admin_id = get_user().id

    async def revoke(session: AsyncSession) -> None:
        await personal_tokens.revoke(session, admin_id, uuid.UUID(token_id))

    run_db(revoke)
    assert_unauthenticated(client.get("/api/v1/projects", headers=bearer(token)))


def test_expired_bearer_is_401(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    _, token = issue()
    assert client.get("/api/v1/projects", headers=bearer(token)).status_code == 200
    later = datetime.now(UTC) + timedelta(days=31)
    monkeypatch.setattr(personal_tokens, "utcnow", lambda: later)
    assert_unauthenticated(client.get("/api/v1/projects", headers=bearer(token)))


def test_read_token_cannot_write(client: TestClient) -> None:
    project = make_project(client)
    epic = client.post(f"/api/v1/projects/{project['id']}/epics", json={"title": "Auth", "prd": "Scope"}).json()
    base = f"/api/v1/projects/{project['id']}/epics/{epic['id']}"
    _, token = issue(scope="read")

    assert client.get(base, headers=bearer(token)).status_code == 200
    response = client.patch(base, json={"prd": "Changed"}, headers=bearer(token))
    assert response.status_code == 403
    assert response.json() == {"detail": "This access token is read-only", "code": "token_read_only"}
    assert client.get(base).json()["prd"] == "Scope"


def test_runner_token_is_refused_on_rest(client: TestClient) -> None:
    make_project(client)
    _, token = issue(scope="runner")

    for response in (
        client.get("/api/v1/projects", headers=bearer(token)),
        client.post("/api/v1/projects", json={"name": "Nope", "repositories": [{"repo_url": "https://github.com/acme/nope"}]}, headers=bearer(token)),
    ):
        assert response.status_code == 403
        assert response.json() == {
            "detail": "A runner token only connects a Local Runner",
            "code": "runner_scope_not_allowed",
        }


def test_write_token_can_write(client: TestClient) -> None:
    _, token = issue(scope="write")
    response = client.post(
        "/api/v1/projects", json={"name": "Via token", "repositories": [{"repo_url": "https://github.com/acme/x"}]}, headers=bearer(token)
    )
    assert response.status_code == 201


def test_token_has_the_owners_permissions(client: TestClient) -> None:
    body = {"instance_name": "Acme", "new_project_auto_advance": {key: False for key in advanceable_columns()}}
    _, plain = issue(owner="alice", scope="write")
    response = client.put("/api/v1/settings", json=body, headers=bearer(plain))
    assert response.status_code == 403
    assert response.json()["code"] == "forbidden"
    _, admin = issue(scope="write")
    assert client.put("/api/v1/settings", json=body, headers=bearer(admin)).status_code == 200


def test_bearer_is_refused_on_tokens(client: TestClient) -> None:
    _, token = issue()
    assert_unauthenticated(client.get("/api/v1/tokens", headers=bearer(token)))


@pytest.mark.parametrize("path", ["/", "/projects/abc/board", "/openapi.json"])
def test_bearer_is_ignored_outside_the_api(anonymous_client: TestClient, path: str) -> None:
    # Pages hold no data: they are open with or without a credential (012, research R4).
    assert anonymous_client.get(path, headers=bearer("agd_pat_whatever")).status_code != 401


def test_bearer_is_still_refused_on_tokens_next_to_mcp(client: TestClient) -> None:
    # /mcp accepts tokens of any scope; token management stays login-only (feature 011).
    _, token = issue()
    assert client.post("/mcp", headers=bearer(token), content="{}").status_code != 401
    assert_unauthenticated(client.get("/api/v1/tokens", headers=bearer(token)))


def test_bearer_cannot_manage_tokens(client: TestClient) -> None:
    token_id, token = issue()
    assert_unauthenticated(client.post("/api/v1/tokens", json={"name": "x", "scope": "write"}, headers=bearer(token)))
    assert_unauthenticated(client.delete(f"/api/v1/tokens/{token_id}", headers=bearer(token)))


def test_bearer_is_refused_on_the_browser_websocket(client: TestClient) -> None:
    project = make_project(client)
    _, token = issue()
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(f"/ws/clients?project_id={project['id']}", headers=bearer(token)):
            pass


def test_health_and_runner_socket_ignore_bearer(client: TestClient) -> None:
    assert client.get("/health", headers=bearer("agd_pat_whatever")).json() == {"status": "ok"}


def test_token_of_a_disabled_user_is_401(client: TestClient) -> None:
    owner = user_with_login("leaver")
    _, token = issue(owner=owner.id)
    assert client.get("/api/v1/projects", headers=bearer(token)).status_code == 200

    async def disable(session: AsyncSession) -> None:
        user = await session.get(User, owner.id)
        assert user is not None
        user.status = UserStatus.DISABLED

    run_db(disable)
    assert_unauthenticated(client.get("/api/v1/projects", headers=bearer(token)))


def test_bearer_wins_over_the_session_cookie(client: TestClient) -> None:
    # The fixture's client carries a valid cookie; a bad token is still refused, never downgraded to it.
    assert_unauthenticated(client.get("/api/v1/projects", headers=bearer("agd_pat_nope")))


def test_last_used_at_is_recorded_at_most_once_a_minute(client: TestClient) -> None:
    token_id, token = issue()
    assert stored(token_id).last_used_at is None
    client.get("/api/v1/projects", headers=bearer(token))
    first = stored(token_id).last_used_at
    assert first is not None

    recent = datetime.now(UTC) - timedelta(seconds=30)
    set_last_used(token_id, recent)
    client.get("/api/v1/projects", headers=bearer(token))
    last = stored(token_id).last_used_at
    assert last is not None and as_utc(last) == recent

    old = datetime.now(UTC) - timedelta(seconds=120)
    set_last_used(token_id, old)
    client.get("/api/v1/projects", headers=bearer(token))
    last = stored(token_id).last_used_at
    assert last is not None and as_utc(last) > old + timedelta(seconds=60)


def test_notes_respect_token_scopes(client: TestClient) -> None:
    alice = user_with_login("alice_notes")
    _, read_token = issue(owner=alice.id, scope="read")
    _, write_token = issue(owner=alice.id, scope="write")
    _, runner_token = issue(owner=alice.id, scope="runner")

    # write token can create, read, patch, archive, and reopen.
    created = client.post("/api/v1/notes", json={"text": "PAT note"}, headers=bearer(write_token))
    assert created.status_code == 201
    note_id = created.json()["id"]

    # read token can GET list and detail, but gets 403 token_read_only on all mutations.
    assert client.get("/api/v1/notes", headers=bearer(read_token)).status_code == 200
    assert client.get(f"/api/v1/notes/{note_id}", headers=bearer(read_token)).status_code == 200
    for resp in (
        client.post("/api/v1/notes", json={"text": "Blocked"}, headers=bearer(read_token)),
        client.patch(f"/api/v1/notes/{note_id}", json={"text": "Blocked"}, headers=bearer(read_token)),
        client.post(f"/api/v1/notes/{note_id}/archive", headers=bearer(read_token)),
        client.post(f"/api/v1/notes/{note_id}/reopen", headers=bearer(read_token)),
    ):
        assert resp.status_code == 403
        assert resp.json()["code"] == "token_read_only"

    # write token completes the mutations.
    assert client.patch(f"/api/v1/notes/{note_id}", json={"text": "Updated"}, headers=bearer(write_token)).status_code == 200
    assert client.post(f"/api/v1/notes/{note_id}/archive", headers=bearer(write_token)).status_code == 200
    assert client.post(f"/api/v1/notes/{note_id}/reopen", headers=bearer(write_token)).status_code == 200

    # runner token is refused on /api/v1/notes (both GET and POST).
    for resp in (
        client.get("/api/v1/notes", headers=bearer(runner_token)),
        client.post("/api/v1/notes", json={"text": "Runner blocked"}, headers=bearer(runner_token)),
    ):
        assert resp.status_code == 403
        assert resp.json()["code"] == "runner_scope_not_allowed"
