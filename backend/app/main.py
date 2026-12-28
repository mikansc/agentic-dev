import asyncio
import contextlib
import logging
import os
from collections.abc import AsyncIterator

from fastapi import FastAPI, Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from starlette.routing import Route

from agentic_mcp.http import McpHttpApp, build_http_app

from app.api import websocket
from app.api.v1 import (
    agent_actions,
    agent_call_groups,
    agent_calls,
    agent_tags,
    agents,
    auth,
    boards,
    cards,
    clones,
    discover,
    epics,
    github,
    github_pat,
    harnesses,
    me,
    models,
    notes,
    operations,
    projects,
    provider_profiles,
    repo_templates,
    runner,
    runners,
    settings as app_settings,
    tokens,
    usage,
    users,
)
from app.core.agent_actions import get_catalog
from app.core.auth import AuthMiddleware
from app.core.config import get_settings
from app.core.database import db
from app.core import openapi
from app.core.spa import SpaStaticFiles
from app.services.epic_archive import backfill_report_snapshots
from app.services.errors import DomainError
from app.services.orchestrator import orchestrator
from app.services.repo_templates import ensure_builtin_blank_template
from app.services.users import ensure_root_admin

logger = logging.getLogger(__name__)


@contextlib.asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    async with contextlib.AsyncExitStack() as stack:
        mcp: McpHttpApp | None = app.state.mcp
        if mcp is not None:
            await stack.enter_async_context(mcp.lifespan())
        async with _control_plane():
            yield


@contextlib.asynccontextmanager
async def _control_plane() -> AsyncIterator[None]:
    # Before anything else, so a brand-new instance always has someone who can sign in (FR-005).
    await ensure_root_admin(db.session)
    await ensure_builtin_blank_template(db.session)
    if not get_settings().mock_github:
        from app.services.mock_github import clear_mock_github_links

        cleared = await clear_mock_github_links(db.session)
        if cleared:
            logger.info("Cleared temporary mock GitHub link from %d user(s)", cleared)
    await orchestrator.recover_after_restart()
    filled = await backfill_report_snapshots(db.session)
    if filled:
        logger.info("Saved the report snapshot of %d archived epics", filled)
    # Batched card-log persistence, decoupled from the runner WebSocket loop (issue #203).
    orchestrator.start_log_writer()
    monitor = asyncio.create_task(websocket.heartbeat_monitor())
    try:
        yield
    finally:
        monitor.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await monitor
        # Before the database goes away: what the runners logged last is still queued.
        await orchestrator.stop_log_writer()
        await db.dispose()


# Settings of the shared login, removed by feature 012: ignored, but worth telling the operator.
REMOVED_SETTINGS = (
    "AGENTIC_BASIC_AUTH_USER",
    "AGENTIC_BASIC_AUTH_PASSWORD",
    "AGENTIC_ADMIN_USERS",
    "AGENTIC_LOCAL_USERNAME",
)


REDACTED_OAUTH_PATHS = (
    "/api/v1/auth/github/callback",
    "/_mock/github/login/oauth/authorize",
)


class RedactOAuthCallback(logging.Filter):
    """Keeps the one-time `code`, `state` and PKCE parameters of OAuth redirects out of uvicorn's access log."""

    def filter(self, record: logging.LogRecord) -> bool:
        args = record.args
        if isinstance(args, tuple) and len(args) >= 3:
            target = str(args[2])
            for path in REDACTED_OAUTH_PATHS:
                if target.startswith(path + "?"):
                    record.args = (*args[:2], path + "?[redacted]", *args[3:])
                    break
        return True


def create_app() -> FastAPI:
    settings = get_settings()
    # Fails the start-up on an invalid catalog file (epic 1cc2aba3 D2) instead of at the first request.
    get_catalog()
    access_log = logging.getLogger("uvicorn.access")
    if not any(isinstance(f, RedactOAuthCallback) for f in access_log.filters):
        access_log.addFilter(RedactOAuthCallback())
    leftover = [name for name in REMOVED_SETTINGS if name in os.environ]
    if leftover:
        logger.warning("Ignoring removed settings (sign-in is now with GitHub): %s", ", ".join(leftover))
    docs = settings.openapi_enabled
    app = FastAPI(
        title=settings.app_name,
        description=openapi.DESCRIPTION,
        version=openapi.API_VERSION,
        openapi_tags=openapi.TAGS,
        lifespan=lifespan,
        openapi_url="/openapi.json" if docs else None,
        docs_url="/docs" if docs else None,
        redoc_url="/redoc" if docs else None,
        # The token typed in "Authorize" survives a reload of /docs.
        swagger_ui_parameters={"persistAuthorization": True, "docExpansion": "none"},
    )
    openapi.install_openapi(app)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    # Session cookie (GitHub login) or personal access token; see app.core.auth (ADR-0009).
    app.add_middleware(
        AuthMiddleware,
        mcp_enabled=settings.mcp_http_enabled,
        allowed_origins=settings.allowed_origins,
        cookie_secure=settings.cookie_secure,
        docs_paths=openapi.DOCS_PATHS if docs and settings.openapi_requires_login else (),
    )

    @app.exception_handler(DomainError)
    async def domain_error_handler(_: Request, exc: DomainError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code, content={"detail": exc.detail, "code": exc.code, **exc.extra}
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(request: Request, exc: RequestValidationError) -> Response:
        """FastAPI's 422, except on paths that receive secrets or the content of files: `input` and `ctx` would
        echo the token or the (up to 1 MB) file."""
        secret_paths = ("/api/v1/provider-profiles", "/api/v1/me/github-pat")
        path = request.url.path
        idea_files = path.startswith("/api/v1/ideas/") and path.endswith("/files")
        if not (path.startswith(secret_paths) or idea_files):
            return await request_validation_exception_handler(request, exc)
        errors = [{"type": e["type"], "loc": e["loc"], "msg": e["msg"]} for e in exc.errors()]
        return JSONResponse(status_code=422, content={"detail": errors})

    @app.get("/health", tags=["meta"])
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    for router in (
        projects.router,
        repo_templates.router,
        boards.router,
        agents.router,
        agent_tags.router,
        harnesses.router,
        agent_actions.router,
        models.router,
        provider_profiles.router,
        epics.router,
        discover.router,
        notes.router,
        cards.router,
        me.router,
        github_pat.router,
        app_settings.router,
        tokens.router,
        auth.router,
        users.router,
        github.router,
        usage.router,
        operations.router,
        agent_call_groups.router,
        agent_calls.router,
        runner.router,
        runners.router,
        clones.router,
    ):
        app.include_router(router, prefix="/api/v1")
    app.include_router(websocket.router)
    # MCP over HTTP (feature 011): the tools call this same app's /api/v1 in process. POST only: a GET
    # handed to the SDK in stateless mode opens an SSE stream that never ends (research R7).
    # Off, the routes are absent and AuthMiddleware answers /mcp with 404.
    mcp = build_http_app(app, allowed_hosts=settings.mcp_allowed_hosts) if settings.mcp_http_enabled else None
    app.state.mcp = mcp  # entered by lifespan()
    if mcp is not None:
        for path in ("/mcp", "/mcp/"):
            app.router.routes.append(Route(path, endpoint=mcp, methods=["POST"]))
    if settings.mock_github:
        from app.services.mock_github import MOCK_MOUNT_PATH, get_mock_github_app

        logger.warning(
            "Local GitHub mock is ENABLED at %s (for local development/AI automation only)",
            MOCK_MOUNT_PATH,
        )
        app.mount(MOCK_MOUNT_PATH, get_mock_github_app(), name="mock-github")
    if settings.static_dir:
        # Mounted last so API and WebSocket routes take precedence.
        app.mount("/", SpaStaticFiles(directory=settings.static_dir, html=True), name="frontend")
    return app


app = create_app()
