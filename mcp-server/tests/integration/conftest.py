"""An MCP session in memory against the real backend app (SQLite), through httpx.ASGITransport."""

import json
from collections.abc import AsyncIterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
import pytest
from mcp import Client

import app.models  # noqa: F401
from app.core.database import Base, db
from app.main import create_app
from app.schemas.personal_token import PersonalTokenCreate
from app.services import personal_tokens
from app.services.connection_manager import manager

from agentic_mcp.client import ApiClient
from agentic_mcp.config import Settings
from agentic_mcp.server import build_server

BASE_URL = "http://testserver"


class ToolFailed(AssertionError):
    def __init__(self, text: str) -> None:
        super().__init__(text)
        self.text = text
        self.categoria, _, rest = text.partition(": ")
        self.payload: dict[str, Any] = json.loads(rest.partition("\n")[2] or "{}")


@dataclass
class McpSession:
    client: Client

    async def call(self, tool: str, /, **arguments: Any) -> Any:
        """Parsed JSON result; raises ToolFailed when the operation returns an error."""
        result = await self.client.call_tool(tool, arguments)
        text = "".join(getattr(part, "text", "") for part in result.content)
        if result.is_error:
            raise ToolFailed(text)
        return json.loads(text) if text else None

    async def fail(self, tool: str, /, **arguments: Any) -> ToolFailed:
        try:
            await self.call(tool, **arguments)
        except ToolFailed as failure:
            return failure
        raise AssertionError(f"{tool} should have failed")


@dataclass
class Env:
    # Plain REST as the local user (no token), to set up state.
    rest: httpx.AsyncClient
    write: McpSession
    read: McpSession
    write_api: ApiClient
    read_api: ApiClient

    async def project(self, **overrides: Any) -> dict[str, Any]:
        payload = {"name": "Demo", "repo_url": "https://github.com/acme/demo", **overrides}
        response = await self.rest.post("/api/v1/projects", json=payload)
        assert response.status_code == 201, response.text
        body: dict[str, Any] = response.json()
        return body

    async def delivery(self, project_id: str, title: str = "Auth") -> dict[str, Any]:
        response = await self.rest.post(f"/api/v1/projects/{project_id}/deliveries", json={"title": title})
        assert response.status_code == 201, response.text
        body: dict[str, Any] = response.json()
        return body


async def _issue(owner: str, scope: str) -> str:
    async with db.session() as session:
        data = PersonalTokenCreate(name=f"mcp-{scope}", scope=scope)
        return (await personal_tokens.issue(session, owner, data)).token


def _api(transport: httpx.ASGITransport, token: str) -> ApiClient:
    return ApiClient(Settings(url=BASE_URL, token=token), transport=transport)


@pytest.fixture
async def env(tmp_path: Path) -> AsyncIterator[Env]:
    db.configure(f"sqlite+aiosqlite:///{tmp_path / 'mcp.db'}")
    assert db.engine is not None
    async with db.engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    manager._runners.clear()
    manager._clients.clear()
    transport = httpx.ASGITransport(app=create_app())
    write_api = _api(transport, await _issue("local", "write"))
    read_api = _api(transport, await _issue("local", "read"))
    async with (
        httpx.AsyncClient(transport=transport, base_url=BASE_URL) as rest,
        Client(build_server(write_api)) as write_client,
        Client(build_server(read_api)) as read_client,
    ):
        yield Env(rest, McpSession(write_client), McpSession(read_client), write_api, read_api)
    await write_api.aclose()
    await read_api.aclose()
    await db.dispose()
