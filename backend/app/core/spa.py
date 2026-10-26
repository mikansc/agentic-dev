"""Serves the built frontend, falling back to index.html for client-side routes."""

import os
from pathlib import PurePosixPath

from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException
from starlette.responses import FileResponse, Response
from starlette.types import Scope

# Paths owned by the backend: a miss there is a real 404, never a page of the app.
RESERVED_PREFIXES = ("api", "ws", "mcp", "health", "docs", "redoc", "openapi.json")


class SpaStaticFiles(StaticFiles):
    """StaticFiles that answers page URLs such as /projects/<id>/board with index.html.

    The frontend routes in the browser, so reloading or opening a deep link would otherwise 404.
    Missing assets (anything with an extension) and backend paths keep their 404 so that errors
    stay visible instead of turning into an HTML page.
    """

    async def get_response(self, path: str, scope: Scope) -> Response:
        try:
            return await super().get_response(path, scope)
        except HTTPException as exc:
            if exc.status_code != 404 or not self._is_page_path(path, scope):
                raise
            return FileResponse(os.path.join(str(self.directory), "index.html"))

    @staticmethod
    def _is_page_path(path: str, scope: Scope) -> bool:
        if scope["method"] not in ("GET", "HEAD"):
            return False
        parts = PurePosixPath(path.replace(os.sep, "/")).parts
        if parts and parts[0] in RESERVED_PREFIXES:
            return False
        return not parts or "." not in parts[-1]
