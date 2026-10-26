"""Authentication for browser-facing routes and API clients (ADR-0007, contracts/tokens-api.md).

- `Authorization: Bearer agd_pat_…` (personal access token) is accepted only on /api/v1/*, except
  /api/v1/tokens*: a token neither replaces the UI login nor manages tokens. A `read` token is
  limited to GET/HEAD/OPTIONS.
- Otherwise HTTP basic auth when configured, else the configured local user.

- /mcp (the MCP server over HTTP, feature 011) accepts only a token, and of any scope: every MCP call
  is a POST, and the token's scope is applied when the tools call /api/v1 with it. A refusal there
  asks for `Bearer`; with the endpoint turned off, /mcp is a plain 404.

The Local Runner authenticates with its project token instead, so /ws/runners stays open, as does
/health for the hosting platform's health checks.
"""

import base64
import binascii
import secrets
from typing import Any

from starlette.responses import JSONResponse, PlainTextResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from app.core.database import db
from app.models import TokenScope
from app.services import personal_tokens

EXEMPT_PATHS = frozenset({"/health", "/ws/runners"})
API_PREFIX = "/api/v1/"
TOKENS_PATH = "/api/v1/tokens"
MCP_PATHS = frozenset({"/mcp", "/mcp/"})
READ_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})

UNAUTHENTICATED = {"detail": "Invalid or expired access token", "code": "unauthenticated"}
READ_ONLY = {"detail": "This access token is read-only", "code": "token_read_only"}
NOT_FOUND = {"detail": "Not Found"}
# No basic realm: an MCP client (or a browser) must be told to send a token, not a password.
MCP_CHALLENGE = {"WWW-Authenticate": 'Bearer realm="Agentic Dev MCP"'}


def _accepts_tokens(path: str) -> bool:
    if path == TOKENS_PATH or path.startswith(TOKENS_PATH + "/"):
        return False
    return path.startswith(API_PREFIX)


class AuthMiddleware:
    def __init__(
        self, app: ASGIApp, username: str | None = None, password: str | None = None, *, mcp_enabled: bool = True
    ) -> None:
        self.app = app
        self.mcp_enabled = mcp_enabled
        # Basic auth is on only when both are set.
        self.basic = (username.encode(), password.encode()) if username and password else None

    def _basic_login(self, header: bytes) -> str | None:
        """The login name when the basic credentials match, else None."""
        assert self.basic is not None
        scheme, _, encoded = header.partition(b" ")
        if scheme.lower() != b"basic":
            return None
        try:
            username, _, password = base64.b64decode(encoded, validate=True).partition(b":")
        except binascii.Error:
            return None
        # Evaluate both comparisons so timing does not reveal which one failed.
        user_ok = secrets.compare_digest(username, self.basic[0])
        password_ok = secrets.compare_digest(password, self.basic[1])
        return username.decode() if user_ok and password_ok else None

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in ("http", "websocket") or scope["path"] in EXEMPT_PATHS:
            await self.app(scope, receive, send)
            return
        header = dict(scope["headers"]).get(b"authorization", b"")
        scheme, _, credentials = header.partition(b" ")
        if scope["type"] == "http" and scope["path"] in MCP_PATHS:
            raw = credentials.strip().decode("latin-1") if scheme.lower() == b"bearer" else ""
            await self._mcp(scope, receive, send, raw)
            return
        if scheme.lower() == b"bearer":
            await self._bearer(scope, receive, send, credentials.strip().decode("latin-1"))
            return
        if self.basic is None:
            self._authenticate(scope, username=None, auth_method="local")
            await self.app(scope, receive, send)
            return
        username = self._basic_login(header)
        if username is not None:
            self._authenticate(scope, username=username, auth_method="basic")
            await self.app(scope, receive, send)
            return
        if scope["type"] == "websocket":
            # Closing before accept makes the server reject the handshake with 403.
            await send({"type": "websocket.close", "code": 1008})
            return
        response = PlainTextResponse(
            "Authentication required", status_code=401, headers={"WWW-Authenticate": 'Basic realm="Agentic Dev"'}
        )
        await response(scope, receive, send)

    async def _bearer(self, scope: Scope, receive: Receive, send: Send, raw: str) -> None:
        if scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": 1008})
            return
        if not _accepts_tokens(scope["path"]) or not raw:
            await self._refuse(scope, receive, send, 401, UNAUTHENTICATED)
            return
        async with db.session() as session:
            token = await personal_tokens.authenticate(session, raw)
            if token is None:
                await self._refuse(scope, receive, send, 401, UNAUTHENTICATED)
                return
            if token.scope == TokenScope.READ and scope["method"] not in READ_METHODS:
                await self._refuse(scope, receive, send, 403, READ_ONLY)
                return
            await personal_tokens.touch_last_used(session, token)
            owner, token_scope = token.owner_username, token.scope.value
        self._authenticate(scope, username=owner, auth_method="token", token_scope=token_scope)
        await self.app(scope, receive, send)

    async def _mcp(self, scope: Scope, receive: Receive, send: Send, raw: str) -> None:
        if not self.mcp_enabled:
            await self._refuse(scope, receive, send, 404, NOT_FOUND)
            return
        if not raw:
            await self._refuse(scope, receive, send, 401, UNAUTHENTICATED, MCP_CHALLENGE)
            return
        async with db.session() as session:
            token = await personal_tokens.authenticate(session, raw)
            if token is None:
                await self._refuse(scope, receive, send, 401, UNAUTHENTICATED, MCP_CHALLENGE)
                return
            await personal_tokens.touch_last_used(session, token)
            owner, token_scope = token.owner_username, token.scope.value
        self._authenticate(scope, username=owner, auth_method="token", token_scope=token_scope)
        await self.app(scope, receive, send)

    @staticmethod
    def _authenticate(scope: Scope, *, username: str | None, auth_method: str, token_scope: str | None = None) -> None:
        # Read by app.core.current_user from request.state.
        state: dict[str, Any] = scope.setdefault("state", {})
        if username is not None:
            state["username"] = username
        state["auth_method"] = auth_method
        state["token_scope"] = token_scope

    @staticmethod
    async def _refuse(
        scope: Scope,
        receive: Receive,
        send: Send,
        status: int,
        body: dict[str, str],
        headers: dict[str, str] | None = None,
    ) -> None:
        # No basic WWW-Authenticate: a browser must not pop up its login dialog for a bad token.
        await JSONResponse(body, status_code=status, headers=headers)(scope, receive, send)
