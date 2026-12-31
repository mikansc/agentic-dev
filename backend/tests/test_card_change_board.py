"""Moving a card to another board of the same project (D1, D7)."""

import uuid
from datetime import datetime, timezone
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    AgentRun,
    AgentRunStatus,
    BoardColumn,
    CardHandoff,
    HandoffOrigin,
    KanbanBoard,
    PipelineScope,
    TaskCard,
)
from app.models.mixins import utcnow
from app.schemas.handoff import HandoffContent
from app.services import handoffs as handoff_service
from app.services.errors import (
    BoardNotFoundError,
    ColumnNotInBoardError,
    ConflictError,
    JobRunningError,
    ValidationFailed,
)
from app.services.orchestrator import orchestrator
from tests.conftest import make_project, run_db, run_in_app, set_card
from tests.test_websocket_protocol import receive_until

API = "/api/v1"


def _board(client: TestClient, project_id: str, name: str = "Speckit", prefix: str = "SPK") -> dict[str, Any]:
    response = client.post(f"{API}/projects/{project_id}/boards", json={"name": name, "prefix": prefix})
    assert response.status_code == 201, response.text
    return response.json()


def _card(
    client: TestClient, project_id: str, board_id: str | None = None, title: str = "Card"
) -> dict[str, Any]:
    payload: dict[str, Any] = {"title": title}
    if board_id is not None:
        payload["board_id"] = board_id
    response = client.post(f"{API}/projects/{project_id}/cards", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def _read(client: TestClient, card_id: str) -> dict[str, Any]:
    response = client.get(f"{API}/cards/{card_id}")
    assert response.status_code == 200, response.text
    return response.json()


def _row(card_id: str) -> TaskCard:
    async def work(session: AsyncSession) -> TaskCard:
        row = await session.get(TaskCard, uuid.UUID(card_id))
        assert row is not None
        return row

    return run_db(work)


def _change_board(
    client: TestClient, card_id: str, board_id: str, column: str = "doing", *, force: bool = False
) -> None:
    async def work(session: AsyncSession) -> None:
        card = await session.get(TaskCard, uuid.UUID(card_id))
        assert card is not None
        await orchestrator.change_board(session, card, uuid.UUID(board_id), column, force=force)

    run_in_app(client, work)


def _set_board_next_number(board_id: str, number: int) -> None:
    async def work(session: AsyncSession) -> None:
        board = await session.get(KanbanBoard, uuid.UUID(board_id))
        assert board is not None
        board.next_card_number = number

    run_db(work)


def _remove_column(board_id: str, key: str) -> None:
    async def work(session: AsyncSession) -> None:
        column = await session.scalar(
            select(BoardColumn).where(BoardColumn.board_id == uuid.UUID(board_id), BoardColumn.key == key)
        )
        assert column is not None
        column.removed_at = utcnow()

    run_db(work)


def _add_run(card: dict[str, Any], job_id: uuid.UUID) -> None:
    async def work(session: AsyncSession) -> None:
        session.add(
            AgentRun(
                project_id=uuid.UUID(card["project_id"]),
                job_id=job_id,
                card_id=uuid.UUID(card["id"]),
                board_id=uuid.UUID(card["board_id"]),
                scope=PipelineScope.COLUMN,
                target=card["column"],
                step_index=0,
                agent_snapshot={},
                status=AgentRunStatus.RUNNING,
            )
        )

    run_db(work)


def _add_handoff(card: dict[str, Any]) -> None:
    async def work(session: AsyncSession) -> None:
        row = await session.get(TaskCard, uuid.UUID(card["id"]))
        assert row is not None
        await handoff_service.create_version(
            session,
            row,
            "doing",
            HandoffContent(summary="Handoff do quadro antigo", decisions=[], pending=[], risks=[]),
            origin=HandoffOrigin.HUMAN,
        )

    run_db(work)


def _handoff_rows(card_id: str) -> list[tuple[uuid.UUID, str]]:
    async def work(session: AsyncSession) -> list[tuple[uuid.UUID, str]]:
        rows = await session.scalars(select(CardHandoff).where(CardHandoff.card_id == uuid.UUID(card_id)))
        return [(row.board_id, row.column_key) for row in rows]

    return run_db(work)


# ---------- service ----------


def test_change_board_moves_the_card_and_keeps_its_traceability(client: TestClient) -> None:
    project = make_project(client)
    target = _board(client, project["id"])
    blocker = _card(client, project["id"], target["id"], title="Blocker")
    set_card(blocker["id"], column="doing", position=0)
    card = _card(client, project["id"])
    merged_at = datetime(2026, 1, 2, 3, 4, 5, tzinfo=timezone.utc)
    set_card(
        card["id"],
        branch_name="feature/old",
        commit_hash="abc123",
        pr_url="https://github.com/acme/demo/pull/1",
        pr_merged_at=merged_at,
    )

    _change_board(client, card["id"], target["id"])

    moved = _read(client, card["id"])
    assert moved["board_id"] == target["id"]
    assert moved["number"] == 2
    assert moved["key"] == f"{target['prefix']}-2"
    assert moved["key"] != card["key"]
    assert moved["column"] == "doing"
    assert moved["position"] == 1
    assert moved["status"] == "idle"
    assert moved["agentic_execution"] is False
    assert moved["branch_name"] == "feature/old"
    assert moved["commit_hash"] == "abc123"
    assert moved["pr_url"] == "https://github.com/acme/demo/pull/1"
    assert moved["pr_merged_at"] is not None
    assert moved["repository_id"] == card["repository_id"] == project["repositories"][0]["id"]
    assert moved["repository"]["slug"] == "acme/demo"

    # The old board's number is not reused after the card leaves.
    replacement = _card(client, project["id"])
    assert replacement["number"] == 2
    assert replacement["number"] != card["number"]


def test_two_cards_moved_to_the_same_board_get_distinct_numbers(client: TestClient) -> None:
    project = make_project(client)
    target = _board(client, project["id"])
    first = _card(client, project["id"], title="First")
    second = _card(client, project["id"], title="Second")

    _change_board(client, first["id"], target["id"])
    _change_board(client, second["id"], target["id"])

    first_moved = _read(client, first["id"])
    second_moved = _read(client, second["id"])
    assert first_moved["number"] == 1
    assert second_moved["number"] == 2
    assert first_moved["number"] != second_moved["number"]
    assert first_moved["key"] == f"{target['prefix']}-1"
    assert second_moved["key"] == f"{target['prefix']}-2"


def test_running_card_needs_force_and_force_cancels_the_job(client: TestClient) -> None:
    project = make_project(client)
    target = _board(client, project["id"])
    card = _card(client, project["id"])
    job_id = uuid.uuid4()
    set_card(card["id"], status="running", current_job_id=job_id)
    _add_run(card, job_id)

    with pytest.raises(JobRunningError):
        _change_board(client, card["id"], target["id"])
    unchanged = _read(client, card["id"])
    assert unchanged["board_id"] == card["board_id"]
    assert unchanged["status"] == "running"

    _change_board(client, card["id"], target["id"], force=True)
    moved = _read(client, card["id"])
    assert moved["board_id"] == target["id"]
    assert moved["status"] == "idle"
    assert moved["current_job_id"] is None
    runs = client.get(f"{API}/cards/{card['id']}/runs").json()
    assert [run["status"] for run in runs] == ["cancelled"]


@pytest.mark.parametrize("status", ["queued", "waiting_slot"])
def test_queued_or_waiting_card_leaves_the_queue(client: TestClient, status: str) -> None:
    project = make_project(client)
    target = _board(client, project["id"])
    card = _card(client, project["id"])
    set_card(card["id"], status=status, queued_at=utcnow())

    _change_board(client, card["id"], target["id"])

    moved = _read(client, card["id"])
    assert moved["board_id"] == target["id"]
    assert moved["status"] == "idle"
    assert _row(card["id"]).queued_at is None


def test_waiting_slot_move_broadcasts_the_slot_queue(client: TestClient) -> None:
    project = make_project(client)
    target = _board(client, project["id"])
    card = _card(client, project["id"])
    set_card(card["id"], status="waiting_slot", queued_at=utcnow())

    with client.websocket_connect(f"/ws/clients?project_id={project['id']}") as browser:
        # The server subscribes the browser after accepting it and only then sends RUNNER_STATUS: moving the card
        # before reading it could broadcast the queue to no one.
        assert browser.receive_json()["type"] == "RUNNER_STATUS"
        _change_board(client, card["id"], target["id"])
        event = receive_until(browser, lambda message: message["type"] == "SLOT_QUEUE")
    assert event["items"] == []


def test_archived_card_cannot_change_board(client: TestClient) -> None:
    project = make_project(client)
    target = _board(client, project["id"])
    card = _card(client, project["id"])
    set_card(card["id"], is_archived=True)

    with pytest.raises(ConflictError):
        _change_board(client, card["id"], target["id"])

    unchanged = _read(client, card["id"])
    assert unchanged["board_id"] == card["board_id"]
    assert unchanged["is_archived"] is True


def test_board_of_another_project_is_rejected(client: TestClient) -> None:
    project = make_project(client)
    other = make_project(client, name="Other")
    target = _board(client, other["id"], name="Other Board", prefix="OTH")
    card = _card(client, project["id"])

    with pytest.raises(BoardNotFoundError):
        _change_board(client, card["id"], target["id"])

    assert _read(client, card["id"])["board_id"] == card["board_id"]


def test_unknown_board_is_rejected(client: TestClient) -> None:
    project = make_project(client)
    card = _card(client, project["id"])

    with pytest.raises(BoardNotFoundError):
        _change_board(client, card["id"], str(uuid.uuid4()))

    assert _read(client, card["id"])["board_id"] == card["board_id"]


def test_final_column_is_rejected(client: TestClient) -> None:
    project = make_project(client)
    target = _board(client, project["id"])
    card = _card(client, project["id"])

    with pytest.raises(ValidationFailed) as excinfo:
        _change_board(client, card["id"], target["id"], "production")
    assert excinfo.value.code == "validation_error"

    unchanged = _read(client, card["id"])
    assert unchanged["board_id"] == card["board_id"]
    assert unchanged["column"] == card["column"]


def test_missing_column_is_rejected(client: TestClient) -> None:
    project = make_project(client)
    target = _board(client, project["id"])
    card = _card(client, project["id"])

    with pytest.raises(ColumnNotInBoardError):
        _change_board(client, card["id"], target["id"], "nope")

    assert _read(client, card["id"])["board_id"] == card["board_id"]


def test_removed_column_is_rejected(client: TestClient) -> None:
    project = make_project(client)
    target = _board(client, project["id"])
    _remove_column(target["id"], "todo")
    card = _card(client, project["id"])

    with pytest.raises(ColumnNotInBoardError):
        _change_board(client, card["id"], target["id"], "todo")

    assert _read(client, card["id"])["board_id"] == card["board_id"]


def test_failure_does_not_leave_the_card_partially_moved(client: TestClient) -> None:
    project = make_project(client)
    target = _board(client, project["id"])
    _card(client, project["id"], target["id"], title="Occupies number 1")
    _set_board_next_number(target["id"], 1)
    card = _card(client, project["id"])

    with pytest.raises(IntegrityError):
        _change_board(client, card["id"], target["id"])

    unchanged = _read(client, card["id"])
    assert unchanged["board_id"] == card["board_id"]
    assert unchanged["number"] == card["number"]
    assert unchanged["column"] == card["column"]


def test_handoffs_of_the_old_board_are_not_consumed_on_the_destination(client: TestClient) -> None:
    project = make_project(client)
    target = _board(client, project["id"])
    card = _card(client, project["id"])
    _add_handoff(card)

    _change_board(client, card["id"], target["id"])

    handoffs = client.get(f"{API}/cards/{card['id']}/handoffs").json()
    assert handoffs["agents"] == []
    # The old handoff stays stored and tied to the board it was produced on.
    assert _handoff_rows(card["id"]) == [(uuid.UUID(card["board_id"]), "doing")]


def test_handoff_version_of_old_board_is_not_readable_on_destination(client: TestClient) -> None:
    project = make_project(client)
    target = _board(client, project["id"])
    card = _card(client, project["id"])
    _add_handoff(card)
    before = client.get(f"{API}/cards/{card['id']}/handoffs/doing/1")
    assert before.status_code == 200, f"Expected 200 before board change, got {before.status_code}: {before.text}"

    _change_board(client, card["id"], target["id"])

    response = client.get(f"{API}/cards/{card['id']}/handoffs/doing/1")
    assert response.status_code == 404, (
        f"Expected 404 after board change, got {response.status_code}: {response.text}"
    )
