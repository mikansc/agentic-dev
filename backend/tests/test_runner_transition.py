"""AD-134 transition: the real runner authentication fails closed and the schema matches the card.

The rest of the suite talks to `/ws/runners` through the `runner_auth_seam` fixture. This module keeps
a reference to the production function imported before that fixture patches the module, so it tests the
fail-closed path itself (D08/D16).
"""

import uuid

from fastapi.testclient import TestClient

from app.api.websocket import authenticate_runner_token
from app.models import DiscoverTurn, Epic, Project, Runner, TaskCard
from tests.conftest import run_db


def test_production_runner_authentication_fails_closed(client: TestClient) -> None:
    async def work(session):
        return await authenticate_runner_token(session, f"test-{uuid.uuid4()}")

    assert run_db(work) is None


def test_runner_model_is_per_machine() -> None:
    columns = set(Runner.__table__.columns.keys())
    assert columns == {
        "id",
        "owner_id",
        "token_id",
        "name",
        "max_parallel",
        "version",
        "system_info",
        "online",
        "last_seen_at",
        "created_at",
        "updated_at",
    }
    unique_index = any(
        index.unique and [column.name for column in index.columns] == ["token_id"]
        for index in Runner.__table__.indexes
    )
    assert Runner.__table__.c.token_id.unique or unique_index


def test_projects_no_longer_limit_parallelism() -> None:
    assert "max_parallel" not in Project.__table__.columns


def test_requested_by_id_exists_on_the_three_tables() -> None:
    for model in (TaskCard, Epic, DiscoverTurn):
        column = model.__table__.c.requested_by_id
        assert column.nullable is True
