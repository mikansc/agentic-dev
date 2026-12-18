"""build_http_app: the stateless Streamable HTTP app served at /mcp (feature 011, research R2/R4/R6)."""

import json
from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from agentic_mcp import http
from agentic_mcp.http import McpHttpApp, build_http_app, current_api_app, current_token

pytestmark = pytest.mark.anyio

HEADERS = {"content-type": "application/json", "accept": "application/json, text/event-stream"}


async def me(request: Request) -> JSONResponse:
    # Stands in for the API: echoes the token the tool forwarded.
    return JSONResponse({"username": request.headers.get("authorization", "")})


api_app = Starlette(routes=[Route("/api/v1/me", me)])


def named_api(name: str) -> Starlette:
    """Stands in for one API app among several: answers /me with its own name."""

    async def whoami(request: Request) -> JSONResponse:
        return JSONResponse({"username": name})

    return Starlette(routes=[Route("/api/v1/me", whoami)])


async def rpc(
    client: httpx.AsyncClient, method: str, params: dict[str, Any] | None = None, **headers: str
) -> httpx.Response:
    body: dict[str, Any] = {"jsonrpc": "2.0", "id": 1, "method": method}
    if params is not None:
        body["params"] = params
    return await client.post("/", headers={**HEADERS, **headers}, content=json.dumps(body))


async def serve(mcp_app: McpHttpApp, host: str = "sua-instancia.onrender.com") -> AsyncIterator[httpx.AsyncClient]:
    async with mcp_app.lifespan():
        transport = httpx.ASGITransport(app=mcp_app)
        async with httpx.AsyncClient(transport=transport, base_url=f"https://{host}") as client:
            yield client


@pytest.fixture
async def client() -> AsyncIterator[httpx.AsyncClient]:
    async for c in serve(build_http_app(api_app, allowed_hosts=[])):
        yield c


async def test_lists_the_tools(client: httpx.AsyncClient) -> None:
    response = await rpc(client, "tools/list", authorization="Bearer agd_pat_a")
    assert response.status_code == 200
    assert "mcp-session-id" not in response.headers
    names = {tool["name"] for tool in response.json()["result"]["tools"]}
    assert "get_current_user" in names


async def test_forwards_the_requests_token(client: httpx.AsyncClient) -> None:
    for token in ("agd_pat_a", "agd_pat_b"):
        response = await rpc(
            client, "tools/call", {"name": "get_current_user", "arguments": {}}, authorization=f"Bearer {token}"
        )
        result = response.json()["result"]
        assert not result["isError"]
        assert json.loads(result["content"][0]["text"]) == {"username": f"Bearer {token}"}
    assert current_token.get() is None


async def test_without_token_the_tool_is_unauthenticated(client: httpx.AsyncClient) -> None:
    response = await rpc(client, "tools/call", {"name": "get_current_user", "arguments": {}})
    result = response.json()["result"]
    assert result["isError"]
    assert result["content"][0]["text"].startswith("nao_autenticado: ")


async def test_apps_of_the_same_process_call_their_own_api() -> None:
    # The tools are shared by every app of the process (registered once); each request still reaches the API
    # app of the McpHttpApp serving it, also while both apps run at once.
    first = build_http_app(named_api("first"), allowed_hosts=[])
    second = build_http_app(named_api("second"), allowed_hosts=[])
    async for first_client in serve(first):
        async for second_client in serve(second):
            for client, name in ((first_client, "first"), (second_client, "second"), (first_client, "first")):
                response = await rpc(
                    client, "tools/call", {"name": "get_current_user", "arguments": {}}, authorization="Bearer t"
                )
                result = response.json()["result"]
                assert not result["isError"], result
                assert json.loads(result["content"][0]["text"]) == {"username": name}
    assert current_api_app.get() is None


async def test_building_another_app_does_not_register_the_tools_again(monkeypatch: pytest.MonkeyPatch) -> None:
    build_http_app(api_app, allowed_hosts=[])

    def build_server_again(*_args: Any, **_kwargs: Any) -> Any:
        raise AssertionError("the tools were registered again")

    monkeypatch.setattr(http, "build_server", build_server_again)
    async for client in serve(build_http_app(named_api("again"), allowed_hosts=[])):
        response = await rpc(client, "tools/call", {"name": "get_current_user", "arguments": {}}, authorization="Bearer t")
        assert json.loads(response.json()["result"]["content"][0]["text"]) == {"username": "again"}


async def test_allowed_hosts_turn_on_the_host_check() -> None:
    mcp_app = build_http_app(api_app, allowed_hosts=["sua-instancia.onrender.com"])
    async for client in serve(mcp_app):
        assert (await rpc(client, "ping", authorization="Bearer x")).status_code == 200
        response = await rpc(client, "ping", authorization="Bearer x", host="evil.com")
        assert response.status_code == 421
