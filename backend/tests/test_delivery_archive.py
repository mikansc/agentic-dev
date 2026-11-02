import asyncio
import uuid
from datetime import datetime
from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, null, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import db
from app.models import (
    AgentRun,
    AgentRunLog,
    AgentRunStatus,
    CardStatus,
    Delivery,
    DeliveryArchiveEvent,
    DeliveryDeletion,
    DeliveryStageData,
    PipelineScope,
    StageStatus,
    TaskCard,
)
from app.services import delivery_report as delivery_report_service
from app.services.delivery_archive import backfill_report_snapshots
from tests.conftest import get_user, make_agent, make_project, put_inline_pipeline, run_db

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
        return [(e.action.value, e.reason, e.actor, e.phase) for e in rows]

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
    assert body["archived_by"] == "admin"
    assert body["archive_reason"] == REASON
    assert _archive(client, project_id, newer["id"]).status_code == 200

    active = client.get(f"/api/v1/projects/{project_id}/deliveries").json()
    assert [d["id"] for d in active] == [kept["id"]]
    archived = client.get(f"/api/v1/projects/{project_id}/deliveries/archived").json()
    assert [d["id"] for d in archived] == [newer["id"], older["id"]]
    assert archived[1]["archive_reason"] == REASON

    assert _events(older["id"]) == [("archive", REASON, "admin", "discovery")]


def test_archiving_twice_is_refused(client: TestClient) -> None:
    project_id, delivery = _create(client)
    assert _archive(client, project_id, delivery["id"]).status_code == 200
    response = _archive(client, project_id, delivery["id"])
    assert response.status_code == 409
    assert response.json()["code"] == "delivery_archived"


def test_archive_records_the_user(client: TestClient) -> None:
    project_id, delivery = _create(client)
    body = _archive(client, project_id, delivery["id"]).json()
    assert (body["archived_by"], body["archived_by_id"], body["archived_by_legacy"]) == ("admin", str(get_user().id), False)


def test_archives_from_before_user_accounts_are_legacy(client: TestClient) -> None:
    project_id, delivery = _create(client)
    _archive(client, project_id, delivery["id"])

    async def forget_user(session: AsyncSession) -> None:
        await session.execute(update(Delivery).where(Delivery.id == uuid.UUID(delivery["id"])).values(archived_by_id=None))

    run_db(forget_user)
    body = client.get(_base(project_id, delivery["id"])).json()
    assert (body["archived_by"], body["archived_by_legacy"]) == ("admin", True)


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


def _waiting_stage(project_id: str, delivery: dict[str, Any], client: TestClient) -> tuple[list[str], list[str]]:
    """A phase waiting for a free runner slot starts on its own (feature 028, T056)."""

    async def work(session: AsyncSession) -> None:
        stage = await session.scalar(
            select(DeliveryStageData).where(DeliveryStageData.delivery_id == uuid.UUID(delivery["id"]))
        )
        assert stage is not None
        stage.status = StageStatus.WAITING_SLOT
        stage.queued_at = datetime.now()

    run_db(work)
    return ["discovery"], []


def _waiting_card(project_id: str, delivery: dict[str, Any], client: TestClient) -> tuple[list[str], list[str]]:
    card = _add_card(client, delivery["id"])
    _set_card(card["id"], status=CardStatus.WAITING_SLOT, queued_at=datetime.now())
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
    "make_busy",
    [_busy_stage, _queued_card, _running_card, _pending_stage_run, _running_card_run, _waiting_stage, _waiting_card],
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


@pytest.mark.parametrize("make_busy", [_waiting_stage, _waiting_card])
def test_delete_is_blocked_while_items_wait_for_a_slot(client: TestClient, make_busy: Any) -> None:
    project_id, delivery = _create(client)
    stages, cards = make_busy(project_id, delivery, client)
    response = client.request("DELETE", _base(project_id, delivery["id"]), json={"confirm_title": delivery["title"]})
    assert response.status_code == 409, response.text
    assert response.json()["active"] == {"stages": stages, "cards": cards}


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


# ---------- permanent archive and report snapshot (007 US3) ----------


@pytest.mark.parametrize("admin", [False, True])
def test_archived_deliveries_cannot_be_unarchived(
    client: TestClient, login_as: Callable[..., tuple[TestClient, Any]], admin: bool
) -> None:
    project_id, delivery = _create(client)
    _archive(client, project_id, delivery["id"])
    actor = client if admin else login_as(role="member")[0]
    response = actor.post(f"{_base(project_id, delivery['id'])}/unarchive")
    assert response.status_code == 409
    assert response.json()["code"] == "delivery_archive_permanent"
    assert client.get(_base(project_id, delivery["id"])).json()["archived_at"] is not None
    assert _events(delivery["id"]) == [("archive", REASON, "admin", "discovery")]


def test_admins_no_longer_get_the_unarchive_permission(client: TestClient) -> None:
    assert client.get("/api/v1/me").json()["permissions"] == ["delivery.delete", "settings.manage", "users.manage"]


def _snapshot(delivery_id: str) -> dict[str, Any] | None:
    async def work(session: AsyncSession) -> dict[str, Any] | None:
        delivery = await session.get(Delivery, uuid.UUID(delivery_id))
        assert delivery is not None
        return delivery.report_snapshot

    return run_db(work)


def _clear_snapshot(delivery_id: str) -> None:
    async def work(session: AsyncSession) -> None:
        # null(): SQL NULL, as migrated rows have; Python None would store a JSON null.
        await session.execute(
            update(Delivery).where(Delivery.id == uuid.UUID(delivery_id)).values(report_snapshot=null())
        )

    run_db(work)


def test_archiving_saves_the_report_snapshot(client: TestClient) -> None:
    project_id, delivery = _create(client)
    assert _snapshot(delivery["id"]) is None
    _archive(client, project_id, delivery["id"])
    snapshot = _snapshot(delivery["id"])
    assert snapshot is not None
    assert (snapshot["schema_version"], snapshot["backfilled"]) == (1, False)
    assert datetime.fromisoformat(snapshot["generated_at"])
    assert snapshot["report"] == client.get(f"{_base(project_id, delivery['id'])}/report").json()
    assert snapshot["report"]["archive"]["reason"] == REASON


def test_archive_is_undone_when_the_snapshot_fails(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    project_id, delivery = _create(client)

    async def broken(*_: Any) -> None:
        raise RuntimeError("report failed")

    monkeypatch.setattr(delivery_report_service, "build_report", broken)
    with pytest.raises(RuntimeError):
        _archive(client, project_id, delivery["id"])
    assert client.get(_base(project_id, delivery["id"])).json()["archived_at"] is None
    assert _events(delivery["id"]) == []
    assert _snapshot(delivery["id"]) is None


def test_snapshot_survives_phase_pipeline_project_and_agent_changes(client: TestClient) -> None:
    project_id, delivery = _create(client)
    agent = make_agent(client, project_id, name="Architect")
    put_inline_pipeline(client, project_id, phases={"technical_decisions": [{"name": "Architect"}]})
    _archive(client, project_id, delivery["id"])
    original = _snapshot(delivery["id"])
    report_url = f"{_base(project_id, delivery['id'])}/report"
    before = client.get(report_url).json()

    phases = client.put(
        f"/api/v1/projects/{project_id}/phases",
        json={
            "version": 0,
            "phases": [
                {"key": "discovery", "name": "Descoberta"},
                {"key": "task_breakdown", "name": "Tarefas"},
                {"key": "execution", "name": "Kanban"},
            ],
        },
    )
    assert phases.status_code == 200, phases.text
    assert client.put(f"/api/v1/projects/{project_id}/pipeline", json={"phases": {}}).status_code == 200
    assert client.patch(f"/api/v1/projects/{project_id}", json={"name": "Renamed"}).status_code == 200
    assert client.patch(f"/api/v1/projects/{project_id}/agents/{agent['id']}", json={"name": "Lead"}).status_code == 200

    assert _snapshot(delivery["id"]) == original
    after = client.get(report_url).json()
    assert after == before
    assert [s["name"] for s in after["stages"]] == [
        "Discovery",
        "Estudos Técnicos",
        "Decisões Técnicas",
        "Lista de Tarefas",
        "Execução",
    ]
    assert after["project"]["name"] == "Demo"


def test_deleting_an_archived_delivery_removes_its_snapshot(client: TestClient) -> None:
    project_id, delivery = _create(client)
    _archive(client, project_id, delivery["id"])
    assert _delete(client, project_id, delivery["id"], "Auth").status_code == 204

    async def work(session: AsyncSession) -> int:
        return int(await session.scalar(select(func.count()).select_from(Delivery)) or 0)

    assert run_db(work) == 0


def test_backfill_fills_missing_snapshots_once(client: TestClient) -> None:
    project_id, delivery = _create(client)
    _archive(client, project_id, delivery["id"])
    _clear_snapshot(delivery["id"])

    assert asyncio.run(backfill_report_snapshots(db.session)) == 1
    snapshot = _snapshot(delivery["id"])
    assert snapshot is not None and snapshot["backfilled"] is True
    assert snapshot["report"]["archive"]["reason"] == REASON
    assert asyncio.run(backfill_report_snapshots(db.session)) == 0
    assert _snapshot(delivery["id"]) == snapshot


def test_backfill_failure_on_one_delivery_does_not_stop_the_others(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = make_project(client)
    ids = []
    for title in ("First", "Second"):
        delivery = client.post(f"/api/v1/projects/{project['id']}/deliveries", json={"title": title}).json()
        _archive(client, project["id"], delivery["id"])
        _clear_snapshot(delivery["id"])
        ids.append(delivery["id"])
    real = delivery_report_service.build_report

    async def flaky(session: AsyncSession, delivery_id: uuid.UUID) -> Any:
        if str(delivery_id) == ids[0]:
            raise RuntimeError("broken")
        return await real(session, delivery_id)

    monkeypatch.setattr(delivery_report_service, "build_report", flaky)
    assert asyncio.run(backfill_report_snapshots(db.session)) == 1
    assert _snapshot(ids[0]) is None
    assert _snapshot(ids[1]) is not None


def test_report_of_an_archived_delivery_without_snapshot_backfills_it(client: TestClient) -> None:
    project_id, delivery = _create(client)
    _archive(client, project_id, delivery["id"])
    _clear_snapshot(delivery["id"])
    report = client.get(f"{_base(project_id, delivery['id'])}/report").json()
    snapshot = _snapshot(delivery["id"])
    assert snapshot is not None and snapshot["backfilled"] is True
    assert snapshot["report"] == report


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


def test_delete_requires_the_permission(client: TestClient, login_as: Callable[..., tuple[TestClient, Any]]) -> None:
    project_id, delivery = _create(client)
    member, _ = login_as(role="member")
    response = _delete(member, project_id, delivery["id"], "Auth")
    assert response.status_code == 403
    assert response.json() == {"detail": "Permission required", "code": "forbidden", "permission": "delivery.delete"}
    assert client.get(_base(project_id, delivery["id"])).status_code == 200


def test_delete_requires_the_exact_title(client: TestClient) -> None:
    project_id, delivery = _create(client)
    assert _delete(client, project_id, delivery["id"], "auth").status_code == 422
    assert client.get(_base(project_id, delivery["id"])).status_code == 200


def test_delete_is_blocked_while_agents_work(client: TestClient) -> None:
    project_id, delivery = _create(client)
    card = _add_card(client, delivery["id"])
    _set_card(card["id"], status=CardStatus.RUNNING)
    response = _delete(client, project_id, delivery["id"], "Auth")
    assert response.status_code == 409
    assert response.json()["code"] == "delivery_busy"


@pytest.mark.parametrize("archived", [True, False])
def test_delete_removes_everything_and_keeps_a_trace(client: TestClient, archived: bool) -> None:
    project_id, delivery = _create(client)
    cards = [_add_card(client, delivery["id"], f"Card {i}")["id"] for i in range(2)]
    _add_run(project_id, AgentRunStatus.SUCCESS, delivery_id=delivery["id"])
    _add_run(project_id, AgentRunStatus.FAILED, card_id=cards[0])

    async def add_log(session: AsyncSession) -> None:
        card = await session.get(TaskCard, uuid.UUID(cards[0]))
        assert card is not None
        session.add(
            AgentRunLog(card_id=card.id, board_id=card.board_id, job_id=uuid.uuid4(), column="doing", chunk="hello")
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

    assert run_db(deletions) == [(delivery["id"], project_id, "Auth", "admin")]
