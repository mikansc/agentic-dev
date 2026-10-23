import asyncio
import os
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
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


def make_project(client: TestClient, **overrides: Any) -> dict[str, Any]:
    payload = {"name": "Demo", "repo_url": "https://github.com/acme/demo", **overrides}
    response = client.post("/api/v1/projects", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


AGENT = {"name": "Backend Senior Developer", "model": "claude-sonnet", "prompt": "Implement it", "skills": ["git"]}
