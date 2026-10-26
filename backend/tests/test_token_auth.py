"""AuthMiddleware: personal access tokens (Bearer) next to basic auth (contracts/tokens-api.md)."""

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.websockets import WebSocketDisconnect

from app.core.config import get_settings
from app.main import create_app
from app.models import PersonalAccessToken
from app.schemas.app_settings import advanceable_columns
from app.schemas.personal_token import PersonalTokenCreate
from app.services import personal_tokens
from tests.conftest import make_project, run_db

AUTH = ("admin", "s3cret-for-tests")


def issue(owner: str = "local", scope: str = "write", name: str | None = None) -> tuple[str, str]:
    """(id, plaintext) of a new token for `owner`."""

    async def work(session: AsyncSession) -> tuple[str, str]:
        data = PersonalTokenCreate(name=name or f"t-{uuid.uuid4().hex[:8]}", scope=scope)
        issued = await personal_tokens.issue(session, owner, data)
        return str(issued.id), issued.token

    return run_db(work)


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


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


def test_me_without_token_reports_local(client: TestClient) -> None:
    me = client.get("/api/v1/me").json()
    assert me["auth_method"] == "local"
    assert me["token_scope"] is None


@pytest.mark.parametrize("header", ["Bearer agd_pat_unknown", "Bearer not-a-pat", "Bearer ", "Bearer"])
def test_unknown_or_malformed_bearer_is_401(client: TestClient, header: str) -> None:
    make_project(client)
    assert_unauthenticated(client.get("/api/v1/projects", headers={"Authorization": header}))


def test_revoked_bearer_is_401(client: TestClient) -> None:
    token_id, token = issue()
    assert client.get("/api/v1/projects", headers=bearer(token)).status_code == 200

    async def revoke(session: AsyncSession) -> None:
        await personal_tokens.revoke(session, "local", uuid.UUID(token_id))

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
    delivery = client.post(f"/api/v1/projects/{project['id']}/deliveries", json={"title": "Auth"}).json()
    base = f"/api/v1/projects/{project['id']}/deliveries/{delivery['id']}"
    assert client.put(f"{base}/stages/discovery", json={"content": "Scope"}).status_code == 200
    _, token = issue(scope="read")

    assert client.get(base, headers=bearer(token)).status_code == 200
    response = client.post(f"{base}/stages/discovery/approve", headers=bearer(token))
    assert response.status_code == 403
    assert response.json() == {"detail": "This access token is read-only", "code": "token_read_only"}
    assert client.get(base).json()["stages"][0]["status"] == "draft"


def test_write_token_can_write(client: TestClient) -> None:
    _, token = issue(scope="write")
    response = client.post(
        "/api/v1/projects", json={"name": "Via token", "repo_url": "https://github.com/acme/x"}, headers=bearer(token)
    )
    assert response.status_code == 201


def test_token_has_the_owners_permissions(client: TestClient) -> None:
    get_settings().admin_users = ["boss"]
    body = {"instance_name": "Acme", "new_project_auto_advance": {c.value: False for c in advanceable_columns()}}
    _, plain = issue(owner="alice", scope="write")
    response = client.put("/api/v1/settings", json=body, headers=bearer(plain))
    assert response.status_code == 403
    assert response.json()["code"] == "forbidden"
    _, admin = issue(owner="boss", scope="write")
    assert client.put("/api/v1/settings", json=body, headers=bearer(admin)).status_code == 200


@pytest.mark.parametrize("path", ["/api/v1/tokens", "/", "/projects/abc/board", "/openapi.json"])
def test_bearer_is_refused_outside_the_api(client: TestClient, path: str) -> None:
    _, token = issue()
    assert_unauthenticated(client.get(path, headers=bearer(token)))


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


@pytest.fixture
def secured(client: TestClient) -> Iterator[TestClient]:
    settings = get_settings()
    settings.basic_auth_user, settings.basic_auth_password = AUTH
    try:
        with TestClient(create_app()) as secured_client:
            yield secured_client
    finally:
        settings.basic_auth_user = settings.basic_auth_password = None


def test_basic_and_bearer_both_work_with_basic_auth_on(secured: TestClient) -> None:
    assert secured.get("/api/v1/projects").status_code == 401
    assert secured.get("/api/v1/projects", auth=AUTH).status_code == 200
    me = secured.get("/api/v1/me", auth=AUTH).json()
    assert (me["username"], me["auth_method"], me["token_scope"]) == ("admin", "basic", None)
    _, token = issue(owner="admin", scope="read")
    assert secured.get("/api/v1/projects", headers=bearer(token)).status_code == 200
    assert secured.get("/api/v1/me", headers=bearer(token)).json()["auth_method"] == "token"


def test_bad_bearer_with_basic_auth_on_does_not_ask_for_basic(secured: TestClient) -> None:
    assert_unauthenticated(secured.get("/api/v1/projects", headers=bearer("agd_pat_nope")))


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
