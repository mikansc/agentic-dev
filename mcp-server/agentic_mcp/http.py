"""The MCP server over Streamable HTTP, mounted by the backend at /mcp (feature 011).

Stateless with JSON responses (research R2): every POST is self-contained, so restarts never break a
client. The tools are the stdio ones; their ApiClient calls /api/v1 in process with the Bearer token
of the request being served (R3, R4), so the API applies the token's scope exactly as it does for
any other client. Authenticating the token is the backend's job (its AuthMiddleware runs first).
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from contextvars import ContextVar

import httpx
from mcp.server.transport_security import TransportSecuritySettings
from starlette.types import ASGIApp, Receive, Scope, Send

from agentic_mcp.client import ApiClient
from agentic_mcp.config import Settings
from agentic_mcp.server import build_server

# Raw Bearer token of the request being served; read by the ApiClient, never logged.
current_token: ContextVar[str | None] = ContextVar("agentic_mcp_current_token", default=None)

# The API is reached in process, so the host only names it.
INTERNAL_URL = "http://agentic.internal"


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
    """ASGI app for POST /mcp and /mcp/: sets the request's token and hands over to the SDK app."""

    def __init__(self, api_app: ASGIApp, *, allowed_hosts: list[str]) -> None:
        client = ApiClient(
            Settings(url=INTERNAL_URL, token=None),
            transport=httpx.ASGITransport(app=api_app),
            token_provider=current_token.get,
        )
        self._server = build_server(client)
        self._app = self._server.streamable_http_app(
            streamable_http_path="/",
            stateless_http=True,
            json_response=True,
            transport_security=transport_security(allowed_hosts),
        )

    @asynccontextmanager
    async def lifespan(self) -> AsyncIterator[None]:
        """Must wrap the hosting app's lifespan: the SDK serves requests from this task group."""
        async with self._server.session_manager.run():
            yield

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return
        token = current_token.set(_bearer(scope))
        try:
            # The SDK app serves a single path; /mcp and /mcp/ both map to it, with no redirect.
            await self._app({**scope, "path": "/", "raw_path": b"/"}, receive, send)
        finally:
            current_token.reset(token)


def build_http_app(api_app: ASGIApp, *, allowed_hosts: list[str]) -> McpHttpApp:
    """The /mcp app; `api_app` is the backend app whose /api/v1 the tools call in process."""
    return McpHttpApp(api_app, allowed_hosts=allowed_hosts)
