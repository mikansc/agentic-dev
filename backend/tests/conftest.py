import asyncio
import os
from collections.abc import Awaitable, Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.pool import NullPool

import app.models  # noqa: F401
from app.core.config import get_settings
from app.core.database import Base, db
from app.main import create_app
from app.services.connection_manager import manager


@pytest.fixture
def database_url(tmp_path: Path) -> str:
    # Set AGENTIC_TEST_DATABASE_URL (e.g. postgresql+asyncpg://.../agentic_test) to run against PostgreSQL.
    return os.environ.get("AGENTIC_TEST_DATABASE_URL") or f"sqlite+aiosqlite:///{tmp_path / 'test.db'}"


@pytest.fixture
def client(database_url: str) -> Iterator[TestClient]:
    settings = get_settings()
    original = (settings.heartbeat_timeout_seconds, settings.heartbeat_check_interval_seconds)
    original_users = (settings.admin_users, settings.local_username)
    settings.heartbeat_timeout_seconds = 30.0
    settings.heartbeat_check_interval_seconds = 0.2
    # NullPool: the schema is created on a different event loop than the one TestClient runs the app on.
    db.configure(database_url, poolclass=NullPool)

    async def create_schema() -> None:
        assert db.engine is not None
        async with db.engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(create_schema())
    manager._runners.clear()
    manager._clients.clear()
    with TestClient(create_app()) as test_client:
        yield test_client
    settings.heartbeat_timeout_seconds, settings.heartbeat_check_interval_seconds = original
    settings.admin_users, settings.local_username = original_users


def run_db[T](work: Callable[[AsyncSession], Awaitable[T]]) -> T:
    """Runs `work` in its own session and event loop, to set up or inspect state the API cannot reach."""

    async def run() -> T:
        async with db.session() as session:
            result = await work(session)
            await session.commit()
            return result

    return asyncio.run(run())


def make_project(client: TestClient, **overrides: Any) -> dict[str, Any]:
    payload = {"name": "Demo", "repo_url": "https://github.com/acme/demo", **overrides}
    response = client.post("/api/v1/projects", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


AGENT = {"name": "Backend Senior Developer", "model": "claude-sonnet", "prompt": "Implement it", "skills": ["git"]}


def make_agent(client: TestClient, project_id: str, **overrides: Any) -> dict[str, Any]:
    payload = {**AGENT, **overrides}
    payload.setdefault("prompt", f"You are {payload['name']}.")
    response = client.post(f"/api/v1/projects/{project_id}/agents", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def put_inline_pipeline(
    client: TestClient,
    project_id: str,
    *,
    phases: dict[str, list[dict[str, Any]]] | None = None,
    columns: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Sets pipelines written in the old inline style (`{"agents": [{name, ...}]}`) by creating
    catalog agents on the fly (reused by name) and referencing them as steps."""
    ids: dict[str, str] = {a["name"]: a["id"] for a in client.get(f"/api/v1/projects/{project_id}/agents").json()}

    def steps(specs: list[dict[str, Any]]) -> list[dict[str, Any]]:
        out = []
        for spec in specs:
            if spec["name"] not in ids:
                fields = {k: spec[k] for k in ("model", "prompt", "skills", "command", "can_write") if k in spec}
                agent = make_agent(client, project_id, **{"model": None, "skills": [], **fields, "name": spec["name"]})
                ids[spec["name"]] = agent["id"]
            out.append({"agent_id": ids[spec["name"]], "chain_previous": spec.get("chain_previous", False)})
        return out

    body: dict[str, Any] = {
        "phases": {phase: steps(specs) for phase, specs in (phases or {}).items()},
        "columns": {
            col: {"steps": steps(cfg.get("agents", [])), "auto_advance": cfg.get("auto_advance", False)}
            for col, cfg in (columns or {}).items()
        },
    }
    response = client.put(f"/api/v1/projects/{project_id}/pipeline", json=body)
    assert response.status_code == 200, response.text
    return response.json()
