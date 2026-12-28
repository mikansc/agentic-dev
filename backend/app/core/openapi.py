"""OpenAPI document of the API, served at /openapi.json with Swagger UI at /docs and ReDoc at /redoc (#154).

Authentication happens in AuthMiddleware, not in route dependencies, so FastAPI sees no security of its
own. The schemes are added here instead, mirroring app.core.auth, which gives Swagger UI its "Authorize"
button. A `HTTPBearer` dependency would do the same but answers 401 with `WWW-Authenticate`, which the API
never sends.
"""

from collections.abc import Callable
from importlib.metadata import version
from typing import Any

from fastapi import FastAPI

from app.core.auth import API_PREFIX, AUTH_PREFIX, is_session_only
from app.schemas.errors import ErrorResponse
from app.services.sessions import SESSION_COOKIE

API_VERSION = version("agentic-backend")
DOCS_PATHS = ("/openapi.json", "/docs", "/docs/oauth2-redirect", "/redoc")

DESCRIPTION = """\
REST API of the Agentic Dev control plane: projects, boards, cards, epics, discover and the Local Runners.

## Authentication

- **Session** (`CookieAuth`): the `agd_session` cookie of the GitHub login, sent by the browser. Writes
  (`POST`, `PUT`, `PATCH`, `DELETE`) must come from an allowed `Origin`, so "Try it out" with the session
  only works on the frontend's address (e.g. `http://localhost:5173/docs`); elsewhere they answer
  `403 origin_not_allowed`.
- **Personal access token** (`BearerAuth`): `Authorization: Bearer agd_pat_…`, created in *Tokens de
  acesso*. Paste it in **Authorize**; it skips the `Origin` check. A `read` token only reads, a `runner`
  token only reaches `/api/v1/runner/whoami`, and `/api/v1/tokens*` and `/api/v1/me/github-pat` take the
  session only.

A refusal answers `401` without `WWW-Authenticate`. Errors share the `ErrorResponse` body: `detail` and a
stable `code`, plus fields some codes add.

The WebSockets (`/ws/clients`, `/ws/runners`) and the MCP server (`/mcp`) are outside this document.
"""

TAGS: list[dict[str, str]] = [
    {"name": "meta", "description": "Health check of the hosting platform."},
    {"name": "auth", "description": "GitHub login and logout."},
    {"name": "me", "description": "The signed-in user."},
    {"name": "users", "description": "Users of the instance (administrators)."},
    {"name": "tokens", "description": "Personal access tokens; session only."},
    {"name": "github-pat", "description": "The user's personal GitHub token; session only, write-only."},
    {"name": "settings", "description": "Global settings of the instance."},
    {"name": "projects", "description": "Projects and their GitHub repository links."},
    {"name": "repo-templates", "description": "Global repository templates catalog."},
    {"name": "boards", "description": "Kanban boards, their columns, pipelines and handoffs."},
    {"name": "cards", "description": "Cards, their agent chain and logs."},
    {"name": "epics", "description": "Epics: PRD, technical epic, approval, report and archive."},
    {"name": "discover", "description": "Ideas refined with the discover agent into a PRD."},
    {"name": "notes", "description": "Personal notes of the signed-in user, optionally linked to a project."},
    {"name": "agents", "description": "Agents of a project."},
    {"name": "agent-tags", "description": "Global catalog of tags shared by the agents of every project."},
    {"name": "agent-actions", "description": "Catalog of the MCP operations an agent can be allowed to call."},
    {"name": "harnesses", "description": "Pre-registered CLI and platform execution harnesses."},
    {"name": "models", "description": "Catalog of models the agents run."},
    {"name": "provider-profiles", "description": "Provider credentials of the model catalog."},
    {"name": "github", "description": "Repositories and issues seen through the GitHub App."},
    {"name": "usage", "description": "Claude usage of agent calls."},
    {"name": "operations", "description": "Operating picture of the shell: job counts, tokens today, recent activity."},
    {"name": "runner", "description": "Called by the Local Runner with its runner token."},
    {"name": "runners", "description": "Machines running the Local Runner."},
    {"name": "clones", "description": "Clones of a project on each machine."},
]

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
WRITE_METHODS = frozenset({"post", "put", "patch", "delete"})

ERROR_REF = {"$ref": "#/components/schemas/ErrorResponse"}
UNAUTHENTICATED = "Missing, invalid or expired credential (`unauthenticated`)."
FORBIDDEN = "Not allowed: permission, token scope or request origin (`forbidden`, `token_read_only`, …)."
NOT_FOUND = "Not found (`not_found` or a more specific code)."
CONFLICT = "Conflicts with the current state (`conflict` or a more specific code)."

REFS_READ_ONLY = "References sent in the body (`handoff_refs_read_only`): the new version keeps the previous ones."
# Errors one operation answers beyond common_errors: (path, method) → status → description.
OPERATION_ERRORS: dict[tuple[str, str], dict[str, str]] = {
    ("/api/v1/cards/{card_id}/handoffs", "post"): {"422": REFS_READ_ONLY},
}


def operation_security(path: str) -> list[dict[str, list[str]]] | None:
    """The credentials of one path when they differ from API_SECURITY; [] is open."""
    if path in PUBLIC_PATHS or path.startswith(LOGIN_PREFIX):
        return []
    if path.startswith(AUTH_PREFIX) or is_session_only(path):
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


def common_errors(path: str, method: str) -> dict[str, str]:
    """Status → description of the DomainError and AuthMiddleware refusals an /api/v1 operation can answer.

    Routes don't declare them one by one: 404 goes with a path parameter and 409 with a write."""
    if not path.startswith(API_PREFIX) or operation_security(path) == []:
        return {}
    errors = {"401": UNAUTHENTICATED, "403": FORBIDDEN}
    if "{" in path:
        errors["404"] = NOT_FOUND
    if method in WRITE_METHODS:
        errors["409"] = CONFLICT
    return errors


def document_errors(schema: dict[str, Any]) -> None:
    schemas = schema.setdefault("components", {}).setdefault("schemas", {})
    schemas["ErrorResponse"] = ErrorResponse.model_json_schema()
    for path, operations in schema.get("paths", {}).items():
        for method, operation in operations.items():
            responses = operation.setdefault("responses", {})
            for status, description in common_errors(path, method).items():
                responses.setdefault(
                    status, {"description": description, "content": {"application/json": {"schema": ERROR_REF}}}
                )
            # FastAPI already documents 422 (its own validation body); only the description is ours.
            for status, description in OPERATION_ERRORS.get((path, method), {}).items():
                responses.setdefault(status, {})["description"] = description


def install_openapi(app: FastAPI) -> None:
    """Replaces app.openapi with FastAPI's own document plus the authentication and errors above."""
    generate: Callable[[], dict[str, Any]] = app.openapi

    def openapi() -> dict[str, Any]:
        if app.openapi_schema is None:
            schema = generate()
            document_auth(schema)
            document_errors(schema)
            app.openapi_schema = schema
        return app.openapi_schema

    app.openapi = openapi  # type: ignore[method-assign]
