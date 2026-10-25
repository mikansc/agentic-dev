"""HTTP basic auth for browser-facing routes (UI, REST API and /ws/clients).

The Local Runner authenticates with its project token instead, so /ws/runners stays open,
as does /health for the hosting platform's health checks.
"""

import base64
import binascii
import secrets

from starlette.responses import PlainTextResponse
from starlette.types import ASGIApp, Receive, Scope, Send

EXEMPT_PATHS = frozenset({"/health", "/ws/runners"})


class BasicAuthMiddleware:
    def __init__(self, app: ASGIApp, username: str, password: str) -> None:
        self.app = app
        self.username = username.encode()
        self.password = password.encode()

    def _authorized(self, scope: Scope) -> str | None:
        """The login name when the credentials match, else None."""
        header = dict(scope["headers"]).get(b"authorization", b"")
        scheme, _, encoded = header.partition(b" ")
        if scheme.lower() != b"basic":
            return None
        try:
            username, _, password = base64.b64decode(encoded, validate=True).partition(b":")
        except binascii.Error:
            return None
        # Evaluate both comparisons so timing does not reveal which one failed.
        user_ok = secrets.compare_digest(username, self.username)
        password_ok = secrets.compare_digest(password, self.password)
        return username.decode() if user_ok and password_ok else None

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in ("http", "websocket") or scope["path"] in EXEMPT_PATHS:
            await self.app(scope, receive, send)
            return
        username = self._authorized(scope)
        if username is not None:
            # Read by app.core.current_user as request.state.username.
            scope.setdefault("state", {})["username"] = username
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
