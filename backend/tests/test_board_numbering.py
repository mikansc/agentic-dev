"""Readable card keys PREFIX-N: sequential per board, never reused (feature 026, research R5)."""

import asyncio
import uuid
from typing import Any

from fastapi.testclient import TestClient

from app.core.database import db
from app.models import KanbanBoard
from app.schemas.task_card import TaskCardCreate
from app.services import boards as board_service
from app.services import cards as card_service
from tests.conftest import default_board, make_project


def _card(client: TestClient, project_id: str, title: str, **extra: str) -> dict[str, Any]:
    response = client.post(f"/api/v1/projects/{project_id}/cards", json={"title": title, **extra})
    assert response.status_code == 201, response.text
    card: dict[str, Any] = response.json()
    return card


def test_cards_are_numbered_per_board_and_numbers_are_never_reused(client: TestClient) -> None:
    project = make_project(client, name="agentic-dev")
    board = default_board(client, project["id"])
    assert board["prefix"] == "AD"
    first, second = _card(client, project["id"], "A"), _card(client, project["id"], "B")
    assert [(c["number"], c["key"]) for c in (first, second)] == [(1, "AD-1"), (2, "AD-2")]
    assert client.delete(f"/api/v1/cards/{second['id']}").status_code == 204
    assert _card(client, project["id"], "C")["key"] == "AD-3"

    other = client.post(f"/api/v1/projects/{project['id']}/boards", json={"name": "Speckit", "prefix": "spec"}).json()
    card = _card(client, project["id"], "D", board_id=other["id"])
    assert (card["board_id"], card["key"], card["column"]) == (other["id"], "SPEC-1", "backlog")
    assert client.get(f"/api/v1/cards/{card['id']}").json()["key"] == "SPEC-1"


def test_concurrent_creations_get_distinct_numbers(client: TestClient) -> None:
    project = make_project(client)
    project_id = uuid.UUID(project["id"])

    async def create(i: int) -> int:
        async with db.session() as session:
            card = await card_service.create_card(session, project_id, TaskCardCreate(title=f"Card {i}"))
            return card.number

    async def run() -> list[int]:
        return list(await asyncio.gather(*(create(i) for i in range(20))))

    assert sorted(asyncio.run(run())) == list(range(1, 21))


def test_allocate_reserves_consecutive_numbers(client: TestClient) -> None:
    project = make_project(client)
    board_id = uuid.UUID(default_board(client, project["id"])["id"])

    async def run() -> tuple[int, int]:
        async with db.session() as session:
            board = await session.get_one(KanbanBoard, board_id)
            first = await board_service.allocate_card_numbers(session, board, 5)
            following = await board_service.allocate_card_numbers(session, board, 1)
            await session.commit()
            return first, following

    assert asyncio.run(run()) == (1, 6)
