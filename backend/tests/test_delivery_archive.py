import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models import (
    AgentRun,
    AgentRunLog,
    AgentRunStatus,
    CardStatus,
    Delivery,
    DeliveryArchiveEvent,
    DeliveryDeletion,
    DeliveryStageData,
    KanbanColumn,
    PipelineScope,
    StageStatus,
    TaskCard,
)
from tests.conftest import make_project, run_db

REASON = "Replaced by the SSO delivery"


def _create(client: TestClient, title: str = "Auth") -> tuple[str, dict[str, Any]]:
    project = make_project(client)
    response = client.post(f"/api/v1/projects/{project['id']}/deliveries", json={"title": title})
    assert response.status_code == 201, response.text
    return project["id"], response.json()


def _base(project_id: str, delivery_id: str) -> str:
    return f"/api/v1/projects/{project_id}/deliveries/{delivery_id}"


def _archive(client: TestClient, project_id: str, delivery_id: str, reason: str = REASON) -> Any:
    return client.post(f"{_base(project_id, delivery_id)}/archive", json={"reason": reason})


def _add_card(client: TestClient, delivery_id: str, title: str = "Setup auth") -> dict[str, Any]:
    response = client.post(f"/api/v1/deliveries/{delivery_id}/cards", json={"title": title})
    assert response.status_code == 201, response.text
    return response.json()


def _set_card(card_id: str, **values: Any) -> None:
    async def work(session: AsyncSession) -> None:
        card = await session.get(TaskCard, uuid.UUID(card_id))
        assert card is not None
        for key, value in values.items():
            setattr(card, key, value)

    run_db(work)


def _add_run(project_id: str, status: AgentRunStatus, *, delivery_id: str | None = None, card_id: str | None = None) -> None:
    async def work(session: AsyncSession) -> None:
        session.add(
            AgentRun(
                project_id=uuid.UUID(project_id),
                job_id=uuid.uuid4(),
                delivery_id=uuid.UUID(delivery_id) if delivery_id else None,
                card_id=uuid.UUID(card_id) if card_id else None,
                scope=PipelineScope.PHASE if delivery_id else PipelineScope.COLUMN,
                target="discovery" if delivery_id else "doing",
                step_index=0,
                agent_snapshot={"name": "Dev"},
                status=status,
            )
        )

    run_db(work)


def _events(delivery_id: str) -> list[tuple[str, str | None, str, str]]:
    async def work(session: AsyncSession) -> list[tuple[str, str | None, str, str]]:
        rows = await session.scalars(
            select(DeliveryArchiveEvent)
            .where(DeliveryArchiveEvent.delivery_id == uuid.UUID(delivery_id))
            .order_by(DeliveryArchiveEvent.created_at)
        )
        return [(e.action.value, e.reason, e.actor, e.phase.value) for e in rows]

    return run_db(work)


# ---------- archive (US1) ----------


@pytest.mark.parametrize("reason", ["", "   ", "x" * 1001])
def test_archive_requires_a_reason_up_to_1000_chars(client: TestClient, reason: str) -> None:
    project_id, delivery = _create(client)
    assert _archive(client, project_id, delivery["id"], reason).status_code == 422
    assert client.get(f"{_base(project_id, delivery['id'])}").json()["archived_at"] is None


def test_archive_moves_delivery_to_the_archive(client: TestClient) -> None:
    project_id, older = _create(client, "Older")
    newer = client.post(f"/api/v1/projects/{project_id}/deliveries", json={"title": "Newer"}).json()
    kept = client.post(f"/api/v1/projects/{project_id}/deliveries", json={"title": "Kept"}).json()

    response = _archive(client, project_id, older["id"], f"  {REASON}  ")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["archived_at"] is not None
    assert body["archived_by"] == "local"
    assert body["archive_reason"] == REASON
    assert _archive(client, project_id, newer["id"]).status_code == 200

    active = client.get(f"/api/v1/projects/{project_id}/deliveries").json()
    assert [d["id"] for d in active] == [kept["id"]]
    archived = client.get(f"/api/v1/projects/{project_id}/deliveries/archived").json()
    assert [d["id"] for d in archived] == [newer["id"], older["id"]]
    assert archived[1]["archive_reason"] == REASON

    assert _events(older["id"]) == [("archive", REASON, "local", "discovery")]


def test_archiving_twice_is_refused(client: TestClient) -> None:
    project_id, delivery = _create(client)
    assert _archive(client, project_id, delivery["id"]).status_code == 200
    response = _archive(client, project_id, delivery["id"])
    assert response.status_code == 409
    assert response.json()["code"] == "delivery_archived"


def test_archive_uses_the_configured_local_username(client: TestClient) -> None:
    get_settings().local_username = "dev"
    project_id, delivery = _create(client)
    assert _archive(client, project_id, delivery["id"]).json()["archived_by"] == "dev"


# ---------- blocked by active work ----------


def _busy_stage(project_id: str, delivery: dict[str, Any], client: TestClient) -> tuple[list[str], list[str]]:
    async def work(session: AsyncSession) -> None:
        stage = await session.scalar(
            select(DeliveryStageData).where(DeliveryStageData.delivery_id == uuid.UUID(delivery["id"]))
        )
        assert stage is not None
        stage.status = StageStatus.RUNNING

    run_db(work)
    return ["discovery"], []


def _queued_card(project_id: str, delivery: dict[str, Any], client: TestClient) -> tuple[list[str], list[str]]:
    card = _add_card(client, delivery["id"])
    _set_card(card["id"], status=CardStatus.QUEUED)
    return [], [card["id"]]


def _running_card(project_id: str, delivery: dict[str, Any], client: TestClient) -> tuple[list[str], list[str]]:
    card = _add_card(client, delivery["id"])
    _set_card(card["id"], status=CardStatus.RUNNING)
    return [], [card["id"]]


def _pending_stage_run(project_id: str, delivery: dict[str, Any], client: TestClient) -> tuple[list[str], list[str]]:
    _add_run(project_id, AgentRunStatus.PENDING, delivery_id=delivery["id"])
    return ["discovery"], []


def _running_card_run(project_id: str, delivery: dict[str, Any], client: TestClient) -> tuple[list[str], list[str]]:
    card = _add_card(client, delivery["id"])
    _add_run(project_id, AgentRunStatus.RUNNING, card_id=card["id"])
    return [], [card["id"]]


@pytest.mark.parametrize(
    "make_busy", [_busy_stage, _queued_card, _running_card, _pending_stage_run, _running_card_run]
)
def test_archive_is_blocked_while_agents_work(client: TestClient, make_busy: Any) -> None:
    project_id, delivery = _create(client)
    stages, cards = make_busy(project_id, delivery, client)
    response = _archive(client, project_id, delivery["id"])
    assert response.status_code == 409
    body = response.json()
    assert body["code"] == "delivery_busy"
    assert body["active"] == {"stages": stages, "cards": cards}
    assert client.get(_base(project_id, delivery["id"])).json()["archived_at"] is None


# ---------- read-only ----------


def _mutations(project_id: str, delivery_id: str, card_id: str) -> list[tuple[str, str, dict[str, Any] | None]]:
    base = _base(project_id, delivery_id)
    return [
        ("PUT", f"{base}/stages/discovery", {"content": "x"}),
        ("POST", f"{base}/stages/discovery/approve", None),
        ("POST", f"{base}/stages/discovery/run", None),
        ("POST", f"{base}/advance", None),
        ("POST", f"/api/v1/deliveries/{delivery_id}/cards", {"title": "New"}),
        ("POST", f"/api/v1/cards/{card_id}/move", {"column": "todo"}),
        ("POST", f"/api/v1/cards/{card_id}/retry", None),
        ("POST", f"/api/v1/cards/{card_id}/cancel", None),
        ("POST", f"/api/v1/cards/{card_id}/archive", None),
    ]


def test_archived_delivery_is_read_only(client: TestClient) -> None:
    project_id, delivery = _create(client)
    base = _base(project_id, delivery["id"])
    client.put(f"{base}/stages/discovery", json={"content": "Scope"})
    card = _add_card(client, delivery["id"])
    assert _archive(client, project_id, delivery["id"]).status_code == 200

    for method, url, body in _mutations(project_id, delivery["id"], card["id"]):
        response = client.request(method, url, json=body)
        assert response.status_code == 409, (method, url, response.text)
        assert response.json()["code"] == "delivery_archived", (method, url)

    after = client.get(base).json()
    assert after["stages"][0]["content"] == "Scope"
    assert after["stages"][0]["status"] == "draft"
    assert [(c["id"], c["column"]) for c in after["cards"]] == [(card["id"], "backlog")]

    for url in (
        base,
        f"{base}/stages/discovery/runs",
        f"/api/v1/deliveries/{delivery['id']}/cards",
        f"/api/v1/cards/{card['id']}",
        f"/api/v1/cards/{card['id']}/logs",
        f"/api/v1/cards/{card['id']}/runs",
    ):
        assert client.get(url).status_code == 200, url


def test_board_hides_cards_of_archived_deliveries(client: TestClient) -> None:
    project_id, archived = _create(client)
    active = client.post(f"/api/v1/projects/{project_id}/deliveries", json={"title": "Active"}).json()
    hidden = _add_card(client, archived["id"], "Hidden")
    shown = _add_card(client, active["id"], "Shown")
    assert _archive(client, project_id, archived["id"]).status_code == 200

    board = client.get(f"/api/v1/projects/{project_id}/board").json()
    assert [c["id"] for c in board] == [shown["id"]]
    filtered = client.get(f"/api/v1/projects/{project_id}/board", params={"delivery_id": archived["id"]}).json()
    assert filtered == []
    assert hidden["id"] not in {c["id"] for c in board}


def test_refused_second_archive_adds_no_event(client: TestClient) -> None:
    project_id, delivery = _create(client)
    _archive(client, project_id, delivery["id"])
    _archive(client, project_id, delivery["id"])
    assert len(_events(delivery["id"])) == 1


# ---------- unarchive (US3) ----------


def _as_admin() -> None:
    get_settings().admin_users = ["local"]


def test_unarchive_requires_the_permission(client: TestClient) -> None:
    project_id, delivery = _create(client)
    _archive(client, project_id, delivery["id"])
    response = client.post(f"{_base(project_id, delivery['id'])}/unarchive")
    assert response.status_code == 403
    assert response.json()["code"] == "forbidden"
    assert client.get(_base(project_id, delivery["id"])).json()["archived_at"] is not None


def test_unarchive_of_an_active_delivery_is_a_conflict(client: TestClient) -> None:
    _as_admin()
    project_id, delivery = _create(client)
    response = client.post(f"{_base(project_id, delivery['id'])}/unarchive")
    assert response.status_code == 409
    assert response.json()["code"] == "conflict"


def test_unarchive_restores_the_delivery_as_it_was(client: TestClient) -> None:
    _as_admin()
    project_id, delivery = _create(client)
    doing = _add_card(client, delivery["id"], "Doing")
    review = _add_card(client, delivery["id"], "Review")
    assert client.post(f"/api/v1/cards/{doing['id']}/move", json={"column": "doing"}).status_code == 200
    assert client.post(f"/api/v1/cards/{review['id']}/move", json={"column": "review"}).status_code == 200
    _archive(client, project_id, delivery["id"])

    response = client.post(f"{_base(project_id, delivery['id'])}/unarchive")
    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["archived_at"], body["archived_by"], body["archive_reason"]) == (None, None, None)
    assert body["phase"] == "discovery"
    assert {c["title"]: c["column"] for c in body["cards"]} == {"Doing": "doing", "Review": "review"}
    board = client.get(f"/api/v1/projects/{project_id}/board").json()
    assert {c["id"] for c in board} == {doing["id"], review["id"]}
    assert client.put(f"{_base(project_id, delivery['id'])}/stages/discovery", json={"content": "x"}).status_code == 200
    assert _events(delivery["id"]) == [
        ("archive", REASON, "local", "discovery"),
        ("unarchive", None, "local", "discovery"),
    ]
    assert _archive(client, project_id, delivery["id"]).status_code == 200


# ---------- delete (US3) ----------


def _delete(client: TestClient, project_id: str, delivery_id: str, title: str) -> Any:
    return client.request("DELETE", _base(project_id, delivery_id), json={"confirm_title": title})


def _counts(delivery_id: str, card_ids: list[str]) -> dict[str, int]:
    async def work(session: AsyncSession) -> dict[str, int]:
        d = uuid.UUID(delivery_id)
        cards = [uuid.UUID(c) for c in card_ids]

        async def count(model: Any, *where: Any) -> int:
            return int(await session.scalar(select(func.count()).select_from(model).where(*where)) or 0)

        return {
            "deliveries": await count(Delivery, Delivery.id == d),
            "stages": await count(DeliveryStageData, DeliveryStageData.delivery_id == d),
            "cards": await count(TaskCard, TaskCard.delivery_id == d),
            "runs": await count(AgentRun, or_(AgentRun.delivery_id == d, AgentRun.card_id.in_(cards))),
            "logs": await count(AgentRunLog, AgentRunLog.card_id.in_(cards)),
            "events": await count(DeliveryArchiveEvent, DeliveryArchiveEvent.delivery_id == d),
        }

    return run_db(work)


def test_delete_requires_the_permission(client: TestClient) -> None:
    project_id, delivery = _create(client)
    response = _delete(client, project_id, delivery["id"], "Auth")
    assert response.status_code == 403
    assert response.json() == {"detail": "Permission required", "code": "forbidden", "permission": "delivery.delete"}
    assert client.get(_base(project_id, delivery["id"])).status_code == 200


def test_delete_requires_the_exact_title(client: TestClient) -> None:
    _as_admin()
    project_id, delivery = _create(client)
    assert _delete(client, project_id, delivery["id"], "auth").status_code == 422
    assert client.get(_base(project_id, delivery["id"])).status_code == 200


def test_delete_is_blocked_while_agents_work(client: TestClient) -> None:
    _as_admin()
    project_id, delivery = _create(client)
    card = _add_card(client, delivery["id"])
    _set_card(card["id"], status=CardStatus.RUNNING)
    response = _delete(client, project_id, delivery["id"], "Auth")
    assert response.status_code == 409
    assert response.json()["code"] == "delivery_busy"


@pytest.mark.parametrize("archived", [True, False])
def test_delete_removes_everything_and_keeps_a_trace(client: TestClient, archived: bool) -> None:
    _as_admin()
    project_id, delivery = _create(client)
    cards = [_add_card(client, delivery["id"], f"Card {i}")["id"] for i in range(2)]
    _add_run(project_id, AgentRunStatus.SUCCESS, delivery_id=delivery["id"])
    _add_run(project_id, AgentRunStatus.FAILED, card_id=cards[0])

    async def add_log(session: AsyncSession) -> None:
        session.add(
            AgentRunLog(card_id=uuid.UUID(cards[0]), job_id=uuid.uuid4(), column=KanbanColumn.DOING, chunk="hello")
        )

    run_db(add_log)
    if archived:
        _archive(client, project_id, delivery["id"])

    response = _delete(client, project_id, delivery["id"], "  Auth ")
    assert response.status_code == 204, response.text
    assert _counts(delivery["id"], cards) == dict.fromkeys(
        ("deliveries", "stages", "cards", "runs", "logs", "events"), 0
    )
    assert client.get(_base(project_id, delivery["id"])).status_code == 404

    async def deletions(session: AsyncSession) -> list[tuple[str, str, str, str]]:
        rows = await session.scalars(select(DeliveryDeletion))
        return [(str(r.delivery_id), str(r.project_id), r.title, r.deleted_by) for r in rows]

    assert run_db(deletions) == [(delivery["id"], project_id, "Auth", "local")]
