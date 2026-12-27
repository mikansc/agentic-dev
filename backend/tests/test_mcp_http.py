"""The MCP server over HTTP at /mcp (feature 011, contracts/mcp-http.md)."""

import asyncio
import json
import logging
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from httpx2 import Response
from mcp import Client

from agentic_mcp.client import ApiClient
from agentic_mcp.config import Settings
from agentic_mcp.server import INSTRUCTIONS, build_server
from app.core.config import get_settings
from app.main import create_app
from app.services import personal_tokens, repo_access
from tests.conftest import bearer, issue, user_with_login

HEADERS = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
UNAUTHENTICATED = {"detail": "Invalid or expired access token", "code": "unauthenticated"}


def rpc(
    client: TestClient,
    method: str,
    params: dict[str, Any] | None = None,
    *,
    token: str | None,
    path: str = "/mcp",
    headers: dict[str, str] | None = None,
) -> Response:
    body: dict[str, Any] = {"jsonrpc": "2.0", "id": 1, "method": method}
    if params is not None:
        body["params"] = params
    auth = bearer(token) if token else {}
    return client.post(path, headers={**HEADERS, **auth, **(headers or {})}, content=json.dumps(body))


def call(client: TestClient, tool: str, token: str, **arguments: Any) -> tuple[bool, str]:
    """(is_error, text) of a tools/call."""
    response = rpc(client, "tools/call", {"name": tool, "arguments": arguments}, token=token)
    assert response.status_code == 200, response.text
    result = response.json()["result"]
    return result["isError"], "".join(part.get("text", "") for part in result["content"])


def parsed(client: TestClient, tool: str, token: str, **arguments: Any) -> Any:
    is_error, text = call(client, tool, token, **arguments)
    assert not is_error, text
    return json.loads(text)


def assert_mcp_unauthenticated(response: Response) -> None:
    assert response.status_code == 401
    assert response.json() == UNAUTHENTICATED
    assert response.headers["www-authenticate"] == 'Bearer realm="Agentic Dev MCP"'


def local_tool_catalog() -> list[Any]:
    """The local catalog is the source of truth; the exact count belongs to mcp-server's contract tests."""
    return asyncio.run(build_server(ApiClient(Settings(url="http://x", token="t"))).list_tools())


@pytest.fixture
def configured(client: TestClient) -> Iterator[Any]:
    """Builds a fresh app with the given settings, sharing the database prepared by `client`."""
    settings = get_settings()
    saved = settings.model_dump()
    opened: list[TestClient] = []

    def make(**overrides: Any) -> TestClient:
        for name, value in overrides.items():
            setattr(settings, name, value)
        test_client = TestClient(create_app())
        test_client.__enter__()
        opened.append(test_client)
        return test_client

    try:
        yield make
    finally:
        for test_client in opened:
            test_client.__exit__(None, None, None)
        for name, value in saved.items():
            setattr(settings, name, value)


# --- Foundational -------------------------------------------------------------------------------


def test_initialize_and_call_as_the_tokens_owner(client: TestClient) -> None:
    _, token = issue(owner="alice")
    response = rpc(
        client,
        "initialize",
        {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "test", "version": "0"}},
        token=token,
    )
    assert response.status_code == 200
    assert response.json()["result"]["serverInfo"]["name"] == "agentic-dev"
    assert parsed(client, "get_current_user", token)["username"] == "alice"


# --- US1: same operations, same results ----------------------------------------------------------


def test_lists_the_same_tools_as_stdio(client: TestClient) -> None:
    _, token = issue()
    remote = {tool["name"]: tool for tool in rpc(client, "tools/list", token=token).json()["result"]["tools"]}
    local = local_tool_catalog()
    assert len(remote) == len(local)
    for tool in local:
        assert remote[tool.name]["description"] == tool.description
        assert remote[tool.name]["inputSchema"] == tool.input_schema
        assert tool.annotations is not None
        assert remote[tool.name]["annotations"] == tool.annotations.model_dump(by_alias=True, exclude_none=True)


def test_initialize_brings_the_instructions(client: TestClient) -> None:
    _, token = issue()
    params = {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "0"}}
    assert rpc(client, "initialize", params, token=token).json()["result"]["instructions"] == INSTRUCTIONS


def test_write_and_business_refusal_match_stdio(client: TestClient) -> None:
    _, token = issue(scope="write")
    project = parsed(client, "create_project", token, name="Remoto", repositories=[{"repo_url": "https://github.com/acme/remoto"}])
    assert any(p["id"] == project["id"] for p in client.get("/api/v1/projects").json())
    epic = parsed(client, "create_epic", token, project_id=project["id"], title="Auth")
    archived = {"project_id": project["id"], "epic_id": epic["id"], "reason": "Feito", "confirm": True}
    assert not call(client, "archive_epic", token, **archived)[0]
    arguments = {"project_id": project["id"], "epic_id": epic["id"], "title": "Login"}
    is_error, remote = call(client, "create_card", token, **arguments)
    assert is_error
    assert remote.startswith("conflito: ")
    assert stdio_call(client, token, "create_card", arguments) == (True, remote)


# The real dispatch gate, taken before the autouse `github_repo_access` fixture grants every dispatch.
_REAL_DISPATCH_ACCESS = repo_access._dispatch_access


def test_dispatch_tools_go_through_the_dispatch_gate(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    """The Kanban tools call the same routes, so a user without a GitHub authorization is refused there (D2)."""
    _, token = issue(scope="write")
    project = parsed(client, "create_project", token, name="Remoto", repositories=[{"repo_url": "https://github.com/acme/remoto"}])
    card = parsed(client, "create_card", token, project_id=project["id"], title="Login")
    monkeypatch.setattr(repo_access, "_dispatch_access", _REAL_DISPATCH_ACCESS)
    refused = f"conflito: {repo_access.DISPATCH_SIGN_IN}\n"
    for is_error, text in (
        call(client, "move_card", token, card_id=card["id"], column="doing"),
        call(client, "retry_card", token, card_id=card["id"]),
    ):
        assert is_error and text.startswith(refused), text
        assert '"code": "github_authorization_required"' in text
    assert client.get(f"/api/v1/cards/{card['id']}").json()["column"] == "backlog"


def stdio_call(client: TestClient, token: str, tool: str, arguments: dict[str, Any]) -> tuple[bool, str]:
    """The same tool through the stdio code path: an MCP session in memory, token from Settings."""

    async def run() -> tuple[bool, str]:
        api = ApiClient(Settings(url="http://testserver", token=token), transport=httpx.ASGITransport(app=client.app))
        async with Client(build_server(api)) as session:
            result = await session.call_tool(tool, arguments)
        await api.aclose()
        return result.is_error, "".join(getattr(part, "text", "") for part in result.content)

    return asyncio.run(run())


def test_trailing_slash_is_served_without_redirect(client: TestClient) -> None:
    _, token = issue()
    response = rpc(client, "tools/list", token=token, path="/mcp/")
    assert response.status_code == 200
    assert len(response.json()["result"]["tools"]) == len(local_tool_catalog())


@pytest.mark.parametrize("method", ["GET", "DELETE"])
def test_only_post_reaches_the_sdk(client: TestClient, method: str) -> None:
    # A GET handed to the SDK in stateless mode opens an SSE stream that never ends (research R7).
    _, token = issue()
    response = client.request(method, "/mcp", headers={**HEADERS, **bearer(token)})
    assert response.status_code == 405


def test_protocol_edges(client: TestClient) -> None:
    _, token = issue()
    response = client.post("/mcp", headers={**HEADERS, **bearer(token)}, content="not json")
    assert response.status_code == 400
    assert response.json()["error"]["code"] == -32700
    notification = {"jsonrpc": "2.0", "method": "notifications/initialized"}
    response = client.post("/mcp", headers={**HEADERS, **bearer(token)}, content=json.dumps(notification))
    assert response.status_code == 202
    response = rpc(client, "ping", token=token)
    assert response.status_code == 200
    assert "mcp-session-id" not in response.headers


def test_public_host_is_accepted_by_default(client: TestClient) -> None:
    _, token = issue()
    assert rpc(client, "ping", token=token, headers={"Host": "sua-instancia.onrender.com"}).status_code == 200


def test_allowed_hosts_restrict_the_host(configured: Any) -> None:
    app = configured(mcp_allowed_hosts=["sua-instancia.onrender.com"])
    _, token = issue()
    assert rpc(app, "ping", token=token, headers={"Host": "sua-instancia.onrender.com"}).status_code == 200
    assert rpc(app, "ping", token=token, headers={"Host": "evil.com"}).status_code == 421


# --- US2: token and scope ------------------------------------------------------------------------


@pytest.mark.parametrize("authorization", [None, "Bearer ", "Bearer agd_pat_unknown", "Token abc"])
def test_without_a_valid_token_is_401(client: TestClient, authorization: str | None) -> None:
    headers = {**HEADERS, **({"Authorization": authorization} if authorization else {})}
    assert_mcp_unauthenticated(client.post("/mcp", headers=headers, content="{}"))


def test_expired_and_revoked_tokens_are_401(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    token_id, token = issue()
    assert rpc(client, "ping", token=token).status_code == 200
    assert client.delete(f"/api/v1/tokens/{token_id}").status_code == 204
    assert_mcp_unauthenticated(rpc(client, "ping", token=token))
    _, token = issue()
    later = datetime.now(UTC) + timedelta(days=31)
    monkeypatch.setattr(personal_tokens, "utcnow", lambda: later)
    assert_mcp_unauthenticated(rpc(client, "ping", token=token))


def test_session_cookie_does_not_open_mcp(client: TestClient) -> None:
    # The fixture's client carries a valid session; /mcp still asks for a token.
    assert client.get("/api/v1/projects").status_code == 200
    assert_mcp_unauthenticated(client.post("/mcp", headers=HEADERS, content="{}"))


def test_read_token_reads_but_cannot_write(client: TestClient) -> None:
    _, token = issue(scope="read")
    assert parsed(client, "list_projects", token)["items"] == []
    is_error, text = call(client, "create_project", token, name="X", repositories=[{"repo_url": "https://github.com/acme/x"}])
    assert is_error
    assert text.startswith("sem_permissao: ")
    payload = json.loads(text.partition("\n")[2])
    assert (payload["code"], payload["status"]) == ("token_read_only", 403)
    assert client.get("/api/v1/projects").json() == []


def test_calls_carry_the_owners_permissions(client: TestClient) -> None:
    _, boss = issue(owner=user_with_login("boss", role="admin").id)
    _, dev = issue(owner="dev")
    assert parsed(client, "get_current_user", boss)["is_admin"] is True
    me = parsed(client, "get_current_user", dev)
    assert (me["username"], me["is_admin"], me["permissions"]) == ("dev", False, [])


def test_records_last_use_and_never_leaks_the_token(client: TestClient, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    _, token = issue(name="remote")
    parsed(client, "get_current_user", token)
    call(client, "get_project", token, project_id="00000000-0000-0000-0000-000000000000")
    bodies = [rpc(client, "tools/list", token=token).text, client.post("/mcp", content="{}").text]
    listed = next(t for t in client.get("/api/v1/tokens").json() if t["name"] == "remote")
    assert listed["last_used_at"] is not None
    assert token not in caplog.text
    assert all(token not in body for body in bodies)


# --- US3: concurrency and restarts ---------------------------------------------------------------


def test_concurrent_calls_never_mix_owners(client: TestClient) -> None:
    # Guards the contextvar hand-off through the MCP SDK (research R4); plan B reads the header from
    # ctx.request_context.request in the tool decorator.
    tokens = {owner: issue(owner=owner)[1] for owner in ("alice", "bob")}
    owners = ["alice", "bob"] * 25

    def whoami(owner: str) -> tuple[str, str]:
        return owner, parsed(client, "get_current_user", tokens[owner])["username"]

    with ThreadPoolExecutor(max_workers=16) as pool:
        assert all(owner == seen for owner, seen in pool.map(whoami, owners))


def test_runner_token_is_refused_on_mcp(client: TestClient) -> None:
    _, token = issue(scope="runner")

    response = rpc(client, "tools/list", token=token)
    assert response.status_code == 403
    assert response.json() == {
        "detail": "A runner token only connects a Local Runner",
        "code": "runner_scope_not_allowed",
    }


def test_concurrent_writes_keep_each_tokens_scope(client: TestClient) -> None:
    # A read token and a write token creating projects at once: a mixed-up call would let a read
    # call through or refuse a write one.
    scoped = {"read": issue(scope="read")[1], "write": issue(scope="write")[1]}
    calls = [("read" if i % 2 else "write", i) for i in range(1, 51)]
    # The first project lazily creates the app settings row, which concurrent creations would race for.
    parsed(client, "create_project", scoped["write"], name="p-write-0", repositories=[{"repo_url": "https://github.com/acme/p0"}])

    def create(item: tuple[str, int]) -> tuple[str, bool]:
        scope, index = item
        name = f"p-{scope}-{index}"
        repo_url = f"https://github.com/acme/{name}"
        is_error, _ = call(client, "create_project", scoped[scope], name=name, repositories=[{"repo_url": repo_url}])
        return scope, is_error

    with ThreadPoolExecutor(max_workers=16) as pool:
        results = list(pool.map(create, calls))
    assert all(is_error == (scope == "read") for scope, is_error in results)
    names = {p["name"] for p in client.get("/api/v1/projects").json()}
    assert names == {"p-write-0"} | {f"p-write-{i}" for scope, i in calls if scope == "write"}


def test_works_across_restarts(client: TestClient) -> None:
    _, token = issue()
    for _ in range(2):
        # Each app is a fresh process as far as MCP goes; no initialize and no session are needed.
        with TestClient(create_app()) as restarted:
            assert rpc(restarted, "tools/list", token=token).status_code == 200


# --- US4: the operator can turn it off -----------------------------------------------------------


@pytest.mark.parametrize("path", ["/mcp", "/mcp/"])
def test_disabled_endpoint_is_404(configured: Any, path: str) -> None:
    app = configured(mcp_http_enabled=False)
    _, token = issue()
    for headers in (bearer(token), bearer("agd_pat_unknown"), {}):
        response = app.post(path, headers={**HEADERS, **headers}, content="{}")
        assert response.status_code == 404
        assert response.json() == {"detail": "Not Found"}
    assert app.get("/api/v1/projects", headers=bearer(token)).status_code == 200
    assert app.get("/health").status_code == 200


def test_enabled_by_default(client: TestClient) -> None:
    assert get_settings().mcp_http_enabled is True
    _, token = issue()
    assert rpc(client, "ping", token=token).status_code == 200


# --- 012: tokens belong to users ----------------------------------------------------------------


def test_current_user_is_the_tokens_github_account(client: TestClient) -> None:
    owner = user_with_login("octocat")
    _, token = issue(owner=owner.id)
    me = parsed(client, "get_current_user", token)
    assert (me["id"], me["github_login"], me["role"], me["auth_method"]) == (str(owner.id), "octocat", "member", "token")


def test_tokens_of_disabled_users_are_refused(client: TestClient) -> None:
    owner = user_with_login("leaver")
    _, token = issue(owner=owner.id)
    assert rpc(client, "ping", token=token).status_code == 200
    assert client.post(f"/api/v1/users/{owner.id}/deactivate").status_code == 200
    assert_mcp_unauthenticated(rpc(client, "ping", token=token))


# --- Notes MCP tools & PAT scopes (epic bc12fa44, D9, RNF-01) ------------------------------------


def test_notes_tools_with_write_token_roundtrip(client: TestClient) -> None:
    _, token = issue(scope="write")
    project = parsed(client, "create_project", token, name="Notas", repositories=[{"repo_url": "https://github.com/acme/notas"}])
    created = parsed(client, "create_note", token, text="  Ideia inicial  ", project_id=project["id"])
    assert created["text"] == "Ideia inicial"
    assert created["project_id"] == project["id"]
    assert created["status"] == "active"

    fetched = parsed(client, "get_note", token, note_id=created["id"])
    assert fetched["id"] == created["id"]

    active_page = parsed(client, "list_notes", token)
    assert [n["id"] for n in active_page["items"]] == [created["id"]]

    updated = parsed(client, "update_note", token, note_id=created["id"], text="Ideia revisada", clear_project=True)
    assert updated["text"] == "Ideia revisada"
    assert updated["project_id"] is None

    archived = parsed(client, "archive_note", token, note_id=created["id"])
    assert archived["status"] == "archived"
    assert parsed(client, "list_notes", token)["items"] == []
    assert [n["id"] for n in parsed(client, "list_notes", token, status="archived")["items"]] == [created["id"]]
    assert [n["id"] for n in parsed(client, "list_notes", token, status="all")["items"]] == [created["id"]]

    reopened = parsed(client, "reopen_note", token, note_id=created["id"])
    assert reopened["status"] == "active"


def test_notes_tools_enforce_read_and_runner_token_scopes(client: TestClient) -> None:
    owner = user_with_login("note-owner")
    _, write_token = issue(owner=owner.id, scope="write")
    _, read_token = issue(owner=owner.id, scope="read")
    _, runner_token = issue(owner=owner.id, scope="runner")

    note = parsed(client, "create_note", write_token, text="Nota privada")
    assert [n["id"] for n in parsed(client, "list_notes", read_token)["items"]] == [note["id"]]
    assert parsed(client, "get_note", read_token, note_id=note["id"])["text"] == "Nota privada"

    for tool_name, args in (
        ("create_note", {"text": "Bloqueada"}),
        ("update_note", {"note_id": note["id"], "text": "Alterada"}),
        ("archive_note", {"note_id": note["id"]}),
        ("reopen_note", {"note_id": note["id"]}),
    ):
        is_error, text = call(client, tool_name, read_token, **args)
        assert is_error, tool_name
        assert text.startswith("sem_permissao: "), tool_name
        payload = json.loads(text.partition("\n")[2])
        assert (payload["code"], payload["status"]) == ("token_read_only", 403)

    for method, params in (
        ("tools/list", None),
        ("tools/call", {"name": "list_notes", "arguments": {}}),
        ("tools/call", {"name": "create_note", "arguments": {"text": "Runner"}}),
    ):
        response = rpc(client, method, params, token=runner_token)
        assert response.status_code == 403
        assert response.json()["code"] == "runner_scope_not_allowed"
