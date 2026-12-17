"""Authentication for browser-facing routes and API clients (ADR-0009, research R4, contracts/auth-api.md).

- The browser signs in with GitHub (/api/v1/auth/*, open) and then carries the `agd_session` cookie.
  With it, writes must come from an allowed Origin (FR-017) and the browser WebSocket (/ws/clients)
  too, which keeps other sites from acting with the cookie. Each use slides the session's expiry; when
  that is written the cookie is sent again with a fresh Max-Age.
- `Authorization: Bearer agd_pat_…` (personal access token, ADR-0007) is accepted on /api/v1/*, except
  /api/v1/tokens* and /api/v1/me/github-pat: a token neither replaces the login, nor manages tokens, nor
  reads or changes the user's personal GitHub token. A `read` token is limited to GET/HEAD/OPTIONS.
  Tokens are exempt from the Origin check: they are never sent by a browser on its own.
- /mcp (the MCP server over HTTP, feature 011) accepts only a token, and of any scope: every MCP call
  is a POST, and the token's scope is applied when the tools call /api/v1 with it. A refusal there
  asks for `Bearer`; with the endpoint turned off, /mcp is a plain 404.
- A `runner` token only connects a Local Runner over /ws/runners and checks itself on
  /api/v1/runner/whoami: the rest of REST and MCP refuse it (AD-134, D3).
- Sessions and tokens of users who are not active are refused on every request (FR-018).
- The API docs (/openapi.json, /docs, /redoc) take the session or a token of any scope but `runner`
  when AGENTIC_OPENAPI_REQUIRES_LOGIN is on (#154); otherwise they are open.

Everything else is open: the frontend (its /login page included) holds no data of its own. The Local
Runner authenticates with its user runner token inside /ws/runners, and /health serves the hosting
platform's health checks.
"""

from collections.abc import Awaitable, Callable, Iterable
from typing import Any

from starlette.requests import cookie_parser
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.cookies import clear_session_cookie, session_cookie
from app.core.current_user import CurrentUser, TokenScopeName
from app.core.database import db
from app.models import TokenScope
from app.services import personal_tokens, sessions

# /api/v1/runner/whoami checks the runner token itself, to tell `setup` why it is refused (D8).
EXEMPT_PATHS = frozenset({"/health", "/ws/runners", "/api/v1/runner/whoami"})
AUTH_PREFIX = "/api/v1/auth/"
API_PREFIX = "/api/v1/"
TOKENS_PATH = "/api/v1/tokens"
# The personal GitHub token is write-only and must never be reachable with an API token (D2).
GITHUB_PAT_PATH = "/api/v1/me/github-pat"
SESSION_ONLY_PATHS = frozenset({TOKENS_PATH, GITHUB_PAT_PATH})
CLIENTS_WS_PATH = "/ws/clients"
MCP_PATHS = frozenset({"/mcp", "/mcp/"})
READ_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})

UNAUTHENTICATED = {"detail": "Authentication required", "code": "unauthenticated"}
INVALID_TOKEN = {"detail": "Invalid or expired access token", "code": "unauthenticated"}
READ_ONLY = {"detail": "This access token is read-only", "code": "token_read_only"}
RUNNER_SCOPE_NOT_ALLOWED = {
    "detail": "A runner token only connects a Local Runner",
    "code": "runner_scope_not_allowed",
}
ORIGIN_NOT_ALLOWED = {"detail": "Request origin not allowed", "code": "origin_not_allowed"}
NOT_FOUND = {"detail": "Not Found"}
# No basic realm: an MCP client (or a browser) must be told to send a token, not a password.
MCP_CHALLENGE = {"WWW-Authenticate": 'Bearer realm="Agentic Dev MCP"'}


def is_session_only(path: str) -> bool:
    """Token management and the personal GitHub PAT take the browser session only (ADR-0007, D2)."""
    return any(path == base or path.startswith(base + "/") for base in SESSION_ONLY_PATHS)


def _accepts_tokens(path: str) -> bool:
    return not is_session_only(path) and path.startswith(API_PREFIX)


def _scope_name(scope: TokenScope) -> TokenScopeName:
    return "read" if scope == TokenScope.READ else "write" if scope == TokenScope.WRITE else "runner"


def _protected(path: str) -> bool:
    return (path.startswith(API_PREFIX) and not path.startswith(AUTH_PREFIX)) or path == CLIENTS_WS_PATH


class AuthMiddleware:
    def __init__(
        self,
        app: ASGIApp,
        *,
        mcp_enabled: bool = True,
        allowed_origins: Iterable[str] = (),
        cookie_secure: bool = False,
        docs_paths: Iterable[str] = (),
    ) -> None:
        self.app = app
        self.mcp_enabled = mcp_enabled
        self.allowed_origins = frozenset(allowed_origins)
        self.cookie_secure = cookie_secure
        # Paths of the API docs that require a credential; empty leaves them open.
        self.docs_paths = frozenset(docs_paths)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in ("http", "websocket") or scope["path"] in EXEMPT_PATHS:
            await self.app(scope, receive, send)
            return
        path: str = scope["path"]
        headers = dict(scope["headers"])
        scheme, _, credentials = headers.get(b"authorization", b"").partition(b" ")
        bearer = credentials.strip().decode("latin-1") if scheme.lower() == b"bearer" else None
        if scope["type"] == "http" and path in MCP_PATHS:
            await self._mcp(scope, receive, send, bearer or "")
            return
        if not _protected(path) and path not in self.docs_paths:
            await self.app(scope, receive, send)
            return
        if bearer is not None:
            await self._bearer(scope, receive, send, bearer)
            return
        raw = cookie_parser(headers.get(b"cookie", b"").decode("latin-1")).get(sessions.SESSION_COOKIE)
        await self._session(scope, receive, send, raw, headers.get(b"origin"))

    async def _session(
        self, scope: Scope, receive: Receive, send: Send, raw: str | None, origin: bytes | None
    ) -> None:
        user: CurrentUser | None = None
        renewed = False
        if raw:
            async with db.session() as session:
                found = await sessions.authenticate(session, raw)
                if found is not None:
                    user_session, owner = found
                    renewed = await sessions.touch(session, user_session)
                    user = CurrentUser.from_user(owner, auth_method="session")
        if user is None:
            if scope["type"] == "websocket":
                # Closing before accept makes the server reject the handshake with 403.
                await send({"type": "websocket.close", "code": 1008})
                return
            # A stale cookie is dropped, so the browser stops sending it.
            clear = {"set-cookie": clear_session_cookie(self.cookie_secure)} if raw else None
            await self._refuse(scope, receive, send, 401, UNAUTHENTICATED, clear)
            return
        needs_origin = scope["type"] == "websocket" or scope["method"] not in READ_METHODS
        if needs_origin and (origin is None or origin.decode("latin-1").rstrip("/") not in self.allowed_origins):
            if scope["type"] == "websocket":
                await send({"type": "websocket.close", "code": 1008})
                return
            await self._refuse(scope, receive, send, 403, ORIGIN_NOT_ALLOWED)
            return
        self._authenticate(scope, user)
        if renewed and scope["type"] == "http" and raw:
            send = self._with_cookie(send, session_cookie(raw, self.cookie_secure))
        await self.app(scope, receive, send)

    async def _bearer(self, scope: Scope, receive: Receive, send: Send, raw: str) -> None:
        if scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": 1008})
            return
        if not (_accepts_tokens(scope["path"]) or scope["path"] in self.docs_paths) or not raw:
            await self._refuse(scope, receive, send, 401, INVALID_TOKEN)
            return
        async with db.session() as session:
            found = await personal_tokens.authenticate(session, raw)
            if found is None:
                await self._refuse(scope, receive, send, 401, INVALID_TOKEN)
                return
            token, owner = found
            if token.scope == TokenScope.RUNNER:
                await self._refuse(scope, receive, send, 403, RUNNER_SCOPE_NOT_ALLOWED)
                return
            if token.scope == TokenScope.READ and scope["method"] not in READ_METHODS:
                await self._refuse(scope, receive, send, 403, READ_ONLY)
                return
            await personal_tokens.touch_last_used(session, token)
            user = CurrentUser.from_user(owner, auth_method="token", token_scope=_scope_name(token.scope))
        self._authenticate(scope, user)
        await self.app(scope, receive, send)

    async def _mcp(self, scope: Scope, receive: Receive, send: Send, raw: str) -> None:
        if not self.mcp_enabled:
            await self._refuse(scope, receive, send, 404, NOT_FOUND)
            return
        if not raw:
            await self._refuse(scope, receive, send, 401, INVALID_TOKEN, MCP_CHALLENGE)
            return
        async with db.session() as session:
            found = await personal_tokens.authenticate(session, raw)
            if found is None:
                await self._refuse(scope, receive, send, 401, INVALID_TOKEN, MCP_CHALLENGE)
                return
            token, owner = found
            if token.scope == TokenScope.RUNNER:
                await self._refuse(scope, receive, send, 403, RUNNER_SCOPE_NOT_ALLOWED)
                return
            await personal_tokens.touch_last_used(session, token)
            user = CurrentUser.from_user(owner, auth_method="token", token_scope=_scope_name(token.scope))
        self._authenticate(scope, user)
        await self.app(scope, receive, send)

    @staticmethod
    def _authenticate(scope: Scope, user: CurrentUser) -> None:
        # Read by app.core.current_user from request.state.
        state: dict[str, Any] = scope.setdefault("state", {})
        state["user"] = user

    @staticmethod
    def _with_cookie(send: Send, cookie: str) -> Callable[[Message], Awaitable[None]]:
        async def wrapped(message: Message) -> None:
            if message["type"] == "http.response.start":
                message = {**message, "headers": [*message.get("headers", []), (b"set-cookie", cookie.encode())]}
            await send(message)

        return wrapped

    @staticmethod
    async def _refuse(
        scope: Scope,
        receive: Receive,
        send: Send,
        status: int,
        body: dict[str, str],
        headers: dict[str, str] | None = None,
    ) -> None:
        # No basic WWW-Authenticate: a browser must not pop up a login dialog.
        await JSONResponse(body, status_code=status, headers=headers)(scope, receive, send)
