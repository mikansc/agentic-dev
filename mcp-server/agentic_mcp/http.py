"""The MCP server over Streamable HTTP, mounted by the backend at /mcp (feature 011).

Stateless with JSON responses (research R2): every POST is self-contained, so restarts never break a
client. The tools are the stdio ones; their ApiClient calls /api/v1 in process with the Bearer token
of the request being served (R3, R4), so the API applies the token's scope exactly as it does for
any other client. Authenticating the token is the backend's job (its AuthMiddleware runs first).
"""

import functools
import threading
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from contextvars import ContextVar

import httpx
from mcp.server.mcpserver import MCPServer
from mcp.server.transport_security import TransportSecuritySettings
from starlette.types import ASGIApp, Receive, Scope, Send

from agentic_mcp.client import ApiClient
from agentic_mcp.config import Settings
from agentic_mcp.server import build_server

# Raw Bearer token of the request being served; read by the ApiClient, never logged.
current_token: ContextVar[str | None] = ContextVar("agentic_mcp_current_token", default=None)
# The API app of the request being served, whose /api/v1 the tools call in process.
current_api_app: ContextVar[ASGIApp | None] = ContextVar("agentic_mcp_current_api_app", default=None)

# The API is reached in process, so the host only names it.
INTERNAL_URL = "http://agentic.internal"

# The server keeps only the session manager of the last SDK app it built: building one and taking its manager
# happen together.
_sdk_app_lock = threading.Lock()


async def _api_app(scope: Scope, receive: Receive, send: Send) -> None:
    """Hands an in-process API call of the tools to the API app of the request being served."""
    api_app = current_api_app.get()
    if api_app is None:
        raise RuntimeError("the MCP tools call the API only while serving a /mcp request")
    await api_app(scope, receive, send)


@functools.cache
def _shared_server() -> MCPServer:
    """The tools, registered once per process and shared by every McpHttpApp.

    Registering them (one JSON schema per tool) is most of the cost of building the backend app, which the
    backend tests do once per test; each McpHttpApp points the tools at its API app through `current_api_app`.
    """
    client = ApiClient(
        Settings(url=INTERNAL_URL, token=None),
        transport=httpx.ASGITransport(app=_api_app),
        token_provider=current_token.get,
    )
    return build_server(client)


def _bearer(scope: Scope) -> str | None:
    header: bytes = dict(scope["headers"]).get(b"authorization", b"")
    scheme, _, credentials = header.partition(b" ")
    if scheme.lower() != b"bearer":
        return None
    return credentials.strip().decode("latin-1") or None


def transport_security(allowed_hosts: list[str]) -> TransportSecuritySettings:
    """The SDK's DNS rebinding check, which by default only lets localhost in (research R6).

    It guards unauthenticated local servers; /mcp always requires a Bearer token, so an empty list
    turns it off and a non-empty one restricts the Host header to those names.
    """
    if not allowed_hosts:
        return TransportSecuritySettings(enable_dns_rebinding_protection=False)
    return TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=allowed_hosts,
        allowed_origins=[f"https://{host}" for host in allowed_hosts],
    )


class McpHttpApp:
    """ASGI app for POST /mcp and /mcp/: sets the request's token and API app and hands over to the SDK app."""

    def __init__(self, api_app: ASGIApp, *, allowed_hosts: list[str]) -> None:
        self._api_app = api_app
        server = _shared_server()
        with _sdk_app_lock:
            self._app = server.streamable_http_app(
                streamable_http_path="/",
                stateless_http=True,
                json_response=True,
                transport_security=transport_security(allowed_hosts),
            )
            self._session_manager = server.session_manager

    @asynccontextmanager
    async def lifespan(self) -> AsyncIterator[None]:
        """Must wrap the hosting app's lifespan: the SDK serves requests from this task group."""
        async with self._session_manager.run():
            yield

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return
        token = current_token.set(_bearer(scope))
        api_app = current_api_app.set(self._api_app)
        try:
            # The SDK app serves a single path; /mcp and /mcp/ both map to it, with no redirect.
            await self._app({**scope, "path": "/", "raw_path": b"/"}, receive, send)
        finally:
            current_api_app.reset(api_app)
            current_token.reset(token)


def build_http_app(api_app: ASGIApp, *, allowed_hosts: list[str]) -> McpHttpApp:
    """The /mcp app; `api_app` is the backend app whose /api/v1 the tools call in process."""
    return McpHttpApp(api_app, allowed_hosts=allowed_hosts)
