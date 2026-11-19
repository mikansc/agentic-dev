"""OpenAPI document of the API, served at /openapi.json with Swagger UI at /docs and ReDoc at /redoc (#154).

Authentication happens in AuthMiddleware, not in route dependencies, so FastAPI sees no security of its
own. The schemes are added here instead, mirroring app.core.auth, which gives Swagger UI its "Authorize"
button. A `HTTPBearer` dependency would do the same but answers 401 with `WWW-Authenticate`, which the API
never sends.
"""

from collections.abc import Callable
from typing import Any

from fastapi import FastAPI

from app.core.auth import AUTH_PREFIX, TOKENS_PATH
from app.services.sessions import SESSION_COOKIE

SECURITY_SCHEMES: dict[str, dict[str, Any]] = {
    "BearerAuth": {
        "type": "http",
        "scheme": "bearer",
        "bearerFormat": "agd_pat_…",
        "description": "Personal access token (Tokens de acesso). Exempt from the Origin check; a `read` token "
        "only reads and a `runner` token only reaches /api/v1/runner/whoami.",
    },
    "CookieAuth": {
        "type": "apiKey",
        "in": "cookie",
        "name": SESSION_COOKIE,
        "description": "Session of the GitHub login, sent by the browser. Writes must come from an allowed "
        "Origin: open the docs on the frontend's address (e.g. http://localhost:5173/docs).",
    },
}
BEARER: dict[str, list[str]] = {"BearerAuth": []}
COOKIE: dict[str, list[str]] = {"CookieAuth": []}
API_SECURITY = [BEARER, COOKIE]

PUBLIC_PATHS = frozenset({"/health"})
LOGIN_PREFIX = AUTH_PREFIX + "github/"
RUNNER_WHOAMI_PATH = "/api/v1/runner/whoami"


def operation_security(path: str) -> list[dict[str, list[str]]] | None:
    """The credentials of one path when they differ from API_SECURITY; [] is open."""
    if path in PUBLIC_PATHS or path.startswith(LOGIN_PREFIX):
        return []
    if path.startswith(AUTH_PREFIX) or path == TOKENS_PATH or path.startswith(TOKENS_PATH + "/"):
        return [COOKIE]
    if path == RUNNER_WHOAMI_PATH:
        return [BEARER]
    return None


def document_auth(schema: dict[str, Any]) -> None:
    schema.setdefault("components", {})["securitySchemes"] = SECURITY_SCHEMES
    schema["security"] = API_SECURITY
    for path, operations in schema.get("paths", {}).items():
        security = operation_security(path)
        if security is None:
            continue
        for operation in operations.values():
            operation["security"] = security


def install_openapi(app: FastAPI) -> None:
    """Replaces app.openapi with FastAPI's own document plus the authentication above."""
    generate: Callable[[], dict[str, Any]] = app.openapi

    def openapi() -> dict[str, Any]:
        if app.openapi_schema is None:
            schema = generate()
            document_auth(schema)
            app.openapi_schema = schema
        return app.openapi_schema

    app.openapi = openapi  # type: ignore[method-assign]
