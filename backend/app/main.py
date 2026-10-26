import asyncio
import contextlib
import logging
from collections.abc import AsyncIterator

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.routing import Route

from agentic_mcp.http import McpHttpApp, build_http_app

from app.api import websocket
from app.api.v1 import agents, cards, deliveries, me, phases, projects, settings as app_settings, tokens
from app.core.auth import AuthMiddleware
from app.core.config import get_settings
from app.core.database import db
from app.core.spa import SpaStaticFiles
from app.services.delivery_archive import backfill_report_snapshots
from app.services.errors import DomainError
from app.services.orchestrator import orchestrator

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
    await orchestrator.recover_after_restart()
    filled = await backfill_report_snapshots(db.session)
    if filled:
        logger.info("Saved the report snapshot of %d archived deliveries", filled)
    monitor = asyncio.create_task(websocket.heartbeat_monitor())
    try:
        yield
    finally:
        monitor.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await monitor
        await db.dispose()


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(title=settings.app_name, lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    # Always installed: personal access tokens work with or without basic auth (ADR-0007).
    app.add_middleware(
        AuthMiddleware,
        username=settings.basic_auth_user,
        password=settings.basic_auth_password,
        mcp_enabled=settings.mcp_http_enabled,
    )

    @app.exception_handler(DomainError)
    async def domain_error_handler(_: Request, exc: DomainError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code, content={"detail": exc.detail, "code": exc.code, **exc.extra}
        )

    @app.get("/health", tags=["meta"])
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    for router in (
        projects.router,
        phases.router,
        agents.router,
        deliveries.router,
        cards.router,
        me.router,
        app_settings.router,
        tokens.router,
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
    if settings.static_dir:
        # Mounted last so API and WebSocket routes take precedence.
        app.mount("/", SpaStaticFiles(directory=settings.static_dir, html=True), name="frontend")
    return app


app = create_app()
