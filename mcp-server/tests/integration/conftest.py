"""An MCP session in memory against the real backend app (SQLite), through httpx.ASGITransport."""

import os

# The backend refuses to start without these (feature 012). Same values as backend/tests/settings_env.py,
# which is not installed with the backend package; set before the app module is imported.
for _key, _value in {
    "AGENTIC_PUBLIC_URL": "http://testserver",
    "AGENTIC_ROOT_ADMIN_EMAIL": "root@example.com",
    "AGENTIC_GITHUB_CLIENT_ID": "Iv23test",
    "AGENTIC_GITHUB_CLIENT_SECRET": "test-secret",
    "AGENTIC_GITHUB_APP_SLUG": "agentic-dev-test",
    "AGENTIC_TOKEN_ENCRYPTION_KEY": "rf0cGPJwGvNL3WNBqqEI7wYDMg9KkY7bYiIphbe9AyE=",
}.items():
    os.environ.setdefault(_key, _value)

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
from app.models import User, UserRole, UserStatus
from app.schemas.personal_token import PersonalTokenCreate
from app.services import personal_tokens, repo_access, sessions
from app.services.connection_manager import manager
from app.services.github_client import GitHubRepo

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
    # Plain REST as a signed-in admin (session cookie), to set up state.
    rest: httpx.AsyncClient
    write: McpSession
    read: McpSession
    write_api: ApiClient
    read_api: ApiClient
    # A member's write token: same tools, no admin permission.
    member_api: ApiClient

    async def project(self, **overrides: Any) -> dict[str, Any]:
        payload = {"name": "Demo", "repo_url": "https://github.com/acme/demo", **overrides}
        response = await self.rest.post("/api/v1/projects", json=payload)
        assert response.status_code == 201, response.text
        body: dict[str, Any] = response.json()
        return body

    async def epic(self, project_id: str, title: str = "Auth") -> dict[str, Any]:
        response = await self.rest.post(f"/api/v1/projects/{project_id}/epics", json={"title": title, "prd": "# PRD"})
        assert response.status_code == 201, response.text
        body: dict[str, Any] = response.json()
        return body


async def _user(login: str, role: UserRole) -> User:
    async with db.session() as session:
        user = User(
            email=f"{login}@example.com",
            github_id=2,
            github_login=login,
            role=role,
            status=UserStatus.ACTIVE,
        )
        session.add(user)
        await session.commit()
        return user


async def _admin() -> tuple[User, str]:
    """An active admin linked to GitHub, and the cookie of a session of theirs."""
    async with db.session() as session:
        user = User(
            email="admin@example.com",
            github_id=1,
            github_login="admin",
            role=UserRole.ADMIN,
            status=UserStatus.ACTIVE,
        )
        session.add(user)
        await session.flush()
        cookie = await sessions.create(session, user.id, "pytest")
        await session.commit()
        return user, cookie


async def _issue(owner: User, scope: str) -> str:
    async with db.session() as session:
        data = PersonalTokenCreate(name=f"mcp-{scope}", scope=scope)
        return (await personal_tokens.issue(session, owner.id, data)).token


async def _granted(session: Any, user: Any, repo_url: str) -> GitHubRepo:
    """Every repository is accessible: these flows are not about GitHub (the backend tests cover it)."""
    owner, repo = repo_access.parse_repo_url(repo_url)
    return GitHubRepo(f"{owner}/{repo}", f"https://github.com/{owner}/{repo}", "main", False, owner)


def _api(transport: httpx.ASGITransport, token: str) -> ApiClient:
    return ApiClient(Settings(url=BASE_URL, token=token), transport=transport)


@pytest.fixture
async def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[Env]:
    db.configure(f"sqlite+aiosqlite:///{tmp_path / 'mcp.db'}")
    assert db.engine is not None
    async with db.engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    manager._runners.clear()
    manager._clients.clear()
    monkeypatch.setattr(repo_access, "require_access", _granted)
    transport = httpx.ASGITransport(app=create_app())
    admin, cookie = await _admin()
    write_api = _api(transport, await _issue(admin, "write"))
    read_api = _api(transport, await _issue(admin, "read"))
    member_api = _api(transport, await _issue(await _user("member", UserRole.MEMBER), "write"))
    async with (
        httpx.AsyncClient(
            transport=transport,
            base_url=BASE_URL,
            cookies={sessions.SESSION_COOKIE: cookie},
            headers={"Origin": BASE_URL},
        ) as rest,
        Client(build_server(write_api)) as write_client,
        Client(build_server(read_api)) as read_client,
    ):
        yield Env(rest, McpSession(write_client), McpSession(read_client), write_api, read_api, member_api)
    await write_api.aclose()
    await read_api.aclose()
    await member_api.aclose()
    await db.dispose()
