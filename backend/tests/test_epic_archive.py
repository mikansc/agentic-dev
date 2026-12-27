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
    Epic,
    EpicArchiveEvent,
    EpicDeletion,
    PipelineScope,
    TaskCard,
)
from app.services import epic_report as epic_report_service
from app.services.epic_archive import backfill_report_snapshots
from tests.conftest import get_user, make_agent, make_project, put_inline_pipeline, run_db

REASON = "Replaced by the SSO epic"


def _create(client: TestClient, title: str = "Auth") -> tuple[str, dict[str, Any]]:
    project = make_project(client)
    response = client.post(f"/api/v1/projects/{project['id']}/epics", json={"title": title, "prd": f"PRD of {title}"})
    assert response.status_code == 201, response.text
    return project["id"], response.json()


def _base(project_id: str, epic_id: str) -> str:
    return f"/api/v1/projects/{project_id}/epics/{epic_id}"


def _archive(client: TestClient, project_id: str, epic_id: str, reason: str = REASON) -> Any:
    return client.post(f"{_base(project_id, epic_id)}/archive", json={"reason": reason})


def _add_card(client: TestClient, epic_id: str, title: str = "Setup auth") -> dict[str, Any]:
    response = client.post(f"/api/v1/epics/{epic_id}/cards", json={"title": title})
    assert response.status_code == 201, response.text
    return response.json()


def _set_card(card_id: str, **values: Any) -> None:
    async def work(session: AsyncSession) -> None:
        card = await session.get(TaskCard, uuid.UUID(card_id))
        assert card is not None
        for key, value in values.items():
            setattr(card, key, value)

    run_db(work)


def _add_run(project_id: str, status: AgentRunStatus, *, epic_id: str | None = None, card_id: str | None = None) -> None:
    async def work(session: AsyncSession) -> None:
        session.add(
            AgentRun(
                project_id=uuid.UUID(project_id),
                job_id=uuid.uuid4(),
                epic_id=uuid.UUID(epic_id) if epic_id else None,
                card_id=uuid.UUID(card_id) if card_id else None,
                scope=PipelineScope.CARD_GENERATION if epic_id else PipelineScope.COLUMN,
                target="card_generation" if epic_id else "doing",
                step_index=0,
                agent_snapshot={"name": "Dev"},
                status=status,
            )
        )

    run_db(work)


def _events(epic_id: str) -> list[tuple[str, str | None, str, str]]:
    async def work(session: AsyncSession) -> list[tuple[str, str | None, str, str]]:
        rows = await session.scalars(
            select(EpicArchiveEvent)
            .where(EpicArchiveEvent.epic_id == uuid.UUID(epic_id))
            .order_by(EpicArchiveEvent.created_at)
        )
        return [(e.action.value, e.reason, e.actor, e.status) for e in rows]

    return run_db(work)


# ---------- archive (US1) ----------


@pytest.mark.parametrize("reason", ["", "   ", "x" * 1001])
def test_archive_requires_a_reason_up_to_1000_chars(client: TestClient, reason: str) -> None:
    project_id, epic = _create(client)
    assert _archive(client, project_id, epic["id"], reason).status_code == 422
    assert client.get(f"{_base(project_id, epic['id'])}").json()["archived_at"] is None


def test_archive_moves_epic_to_the_archive(client: TestClient) -> None:
    project_id, older = _create(client, "Older")
    newer = client.post(f"/api/v1/projects/{project_id}/epics", json={"title": "Newer"}).json()
    kept = client.post(f"/api/v1/projects/{project_id}/epics", json={"title": "Kept"}).json()

    response = _archive(client, project_id, older["id"], f"  {REASON}  ")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["archived_at"] is not None
    assert body["archived_by"] == "admin"
    assert body["archive_reason"] == REASON
    assert _archive(client, project_id, newer["id"]).status_code == 200

    active = client.get(f"/api/v1/projects/{project_id}/epics").json()
    assert [d["id"] for d in active] == [kept["id"]]
    archived = client.get(f"/api/v1/projects/{project_id}/epics/archived").json()
    assert [d["id"] for d in archived] == [newer["id"], older["id"]]
    assert archived[1]["archive_reason"] == REASON

    assert _events(older["id"]) == [("archive", REASON, "admin", "planning")]


def test_archiving_twice_is_refused(client: TestClient) -> None:
    project_id, epic = _create(client)
    assert _archive(client, project_id, epic["id"]).status_code == 200
    response = _archive(client, project_id, epic["id"])
    assert response.status_code == 409
    assert response.json()["code"] == "epic_archived"


def test_archive_records_the_user(client: TestClient) -> None:
    project_id, epic = _create(client)
    body = _archive(client, project_id, epic["id"]).json()
    assert (body["archived_by"], body["archived_by_id"], body["archived_by_legacy"]) == ("admin", str(get_user().id), False)


def test_archives_from_before_user_accounts_are_legacy(client: TestClient) -> None:
    project_id, epic = _create(client)
    _archive(client, project_id, epic["id"])

    async def forget_user(session: AsyncSession) -> None:
        await session.execute(update(Epic).where(Epic.id == uuid.UUID(epic["id"])).values(archived_by_id=None))

    run_db(forget_user)
    body = client.get(_base(project_id, epic["id"])).json()
    assert (body["archived_by"], body["archived_by_legacy"]) == ("admin", True)


# ---------- blocked by active work ----------


def _queued_card(project_id: str, epic: dict[str, Any], client: TestClient) -> tuple[list[str], list[str]]:
    card = _add_card(client, epic["id"])
    _set_card(card["id"], status=CardStatus.QUEUED)
    return [], [card["id"]]


def _waiting_card(project_id: str, epic: dict[str, Any], client: TestClient) -> tuple[list[str], list[str]]:
    card = _add_card(client, epic["id"])
    _set_card(card["id"], status=CardStatus.WAITING_SLOT, queued_at=datetime.now())
    return [], [card["id"]]


def _running_card(project_id: str, epic: dict[str, Any], client: TestClient) -> tuple[list[str], list[str]]:
    card = _add_card(client, epic["id"])
    _set_card(card["id"], status=CardStatus.RUNNING)
    return [], [card["id"]]


def _pending_epic_run(project_id: str, epic: dict[str, Any], client: TestClient) -> tuple[list[str], list[str]]:
    _add_run(project_id, AgentRunStatus.PENDING, epic_id=epic["id"])
    return ["card_generation"], []


def _running_card_run(project_id: str, epic: dict[str, Any], client: TestClient) -> tuple[list[str], list[str]]:
    card = _add_card(client, epic["id"])
    _add_run(project_id, AgentRunStatus.RUNNING, card_id=card["id"])
    return [], [card["id"]]


@pytest.mark.parametrize(
    "make_busy",
    [_queued_card, _running_card, _pending_epic_run, _running_card_run, _waiting_card],
)
def test_archive_is_blocked_while_agents_work(client: TestClient, make_busy: Any) -> None:
    project_id, epic = _create(client)
    jobs, cards = make_busy(project_id, epic, client)
    response = _archive(client, project_id, epic["id"])
    assert response.status_code == 409
    body = response.json()
    assert body["code"] == "epic_busy"
    assert body["active"] == {"jobs": jobs, "cards": cards}
    assert client.get(_base(project_id, epic["id"])).json()["archived_at"] is None


def test_delete_is_blocked_while_cards_wait_for_a_slot(client: TestClient) -> None:
    project_id, epic = _create(client)
    jobs, cards = _waiting_card(project_id, epic, client)
    response = client.request("DELETE", _base(project_id, epic["id"]), json={"confirm_title": epic["title"]})
    assert response.status_code == 409, response.text
    assert response.json()["active"] == {"jobs": jobs, "cards": cards}


# ---------- read-only ----------


def _mutations(project_id: str, epic_id: str, card_id: str) -> list[tuple[str, str, dict[str, Any] | None]]:
    base = _base(project_id, epic_id)
    return [
        ("PATCH", base, {"prd": "x"}),
        ("POST", f"/api/v1/epics/{epic_id}/cards", {"title": "New"}),
        ("POST", f"/api/v1/cards/{card_id}/move", {"column": "todo"}),
        ("POST", f"/api/v1/cards/{card_id}/retry", None),
        ("POST", f"/api/v1/cards/{card_id}/run", None),
        ("POST", f"/api/v1/cards/{card_id}/cancel", None),
        ("POST", f"/api/v1/cards/{card_id}/archive", None),
        # A non-archived card of an archived epic stays read-only even for its type (D2).
        ("PATCH", f"/api/v1/cards/{card_id}", {"type": "bug"}),
        ("PATCH", f"/api/v1/cards/{card_id}", {"title": "New", "type": "bug"}),
    ]


def test_archived_epic_is_read_only(client: TestClient) -> None:
    project_id, epic = _create(client)
    base = _base(project_id, epic["id"])
    client.patch(base, json={"prd": "Scope"})
    card = _add_card(client, epic["id"])
    assert _archive(client, project_id, epic["id"]).status_code == 200

    for method, url, body in _mutations(project_id, epic["id"], card["id"]):
        response = client.request(method, url, json=body)
        assert response.status_code == 409, (method, url, response.text)
        assert response.json()["code"] == "epic_archived", (method, url)

    after = client.get(base).json()
    assert after["prd"] == "Scope"
    assert [(c["id"], c["column"], c["type"]) for c in after["cards"] if c["type"] != "epic"] == [
        (card["id"], "backlog", "task")
    ]

    for url in (
        base,
        f"{base}/report",
        f"{base}/progress",
        f"/api/v1/epics/{epic['id']}/cards",
        f"/api/v1/cards/{card['id']}",
        f"/api/v1/cards/{card['id']}/logs",
        f"/api/v1/cards/{card['id']}/runs",
    ):
        assert client.get(url).status_code == 200, url


def test_archived_card_of_an_archived_epic_can_change_its_type(client: TestClient) -> None:
    """The archived card is the exception to the read-only epic: only its type changes (D2, US-05)."""
    project_id, epic = _create(client)
    card = _add_card(client, epic["id"])
    assert _archive(client, project_id, epic["id"]).status_code == 200
    _set_card(card["id"], is_archived=True)

    response = client.patch(f"/api/v1/cards/{card['id']}", json={"type": "bug"})

    assert response.status_code == 200, response.text
    assert (response.json()["type"], response.json()["is_archived"]) == ("bug", True)
    assert client.get(f"/api/v1/cards/{card['id']}").json()["type"] == "bug"


def test_board_hides_cards_of_archived_epics(client: TestClient) -> None:
    project_id, archived = _create(client)
    active = client.post(f"/api/v1/projects/{project_id}/epics", json={"title": "Active"}).json()
    hidden = _add_card(client, archived["id"], "Hidden")
    shown = _add_card(client, active["id"], "Shown")
    assert _archive(client, project_id, archived["id"]).status_code == 200

    board = client.get(f"/api/v1/projects/{project_id}/board").json()
    assert [c["id"] for c in board if c["type"] != "epic"] == [shown["id"]]
    assert {c["id"] for c in board} == {active["cards"][0]["id"], shown["id"]}
    filtered = client.get(f"/api/v1/projects/{project_id}/board", params={"epic_id": archived["id"]}).json()
    assert filtered == []
    assert hidden["id"] not in {c["id"] for c in board}


def test_refused_second_archive_adds_no_event(client: TestClient) -> None:
    project_id, epic = _create(client)
    _archive(client, project_id, epic["id"])
    _archive(client, project_id, epic["id"])
    assert len(_events(epic["id"])) == 1


# ---------- permanent archive and report snapshot (007 US3) ----------


@pytest.mark.parametrize("admin", [False, True])
def test_archived_epics_cannot_be_unarchived(
    client: TestClient, login_as: Callable[..., tuple[TestClient, Any]], admin: bool
) -> None:
    project_id, epic = _create(client)
    _archive(client, project_id, epic["id"])
    actor = client if admin else login_as(role="member")[0]
    response = actor.post(f"{_base(project_id, epic['id'])}/unarchive")
    assert response.status_code == 409
    assert response.json()["code"] == "epic_archive_permanent"
    assert client.get(_base(project_id, epic["id"])).json()["archived_at"] is not None
    assert _events(epic["id"]) == [("archive", REASON, "admin", "planning")]


def test_admins_no_longer_get_the_unarchive_permission(client: TestClient) -> None:
    assert client.get("/api/v1/me").json()["permissions"] == ["epic.delete", "settings.manage", "users.manage"]


def _snapshot(epic_id: str) -> dict[str, Any] | None:
    async def work(session: AsyncSession) -> dict[str, Any] | None:
        epic = await session.get(Epic, uuid.UUID(epic_id))
        assert epic is not None
        return epic.report_snapshot

    return run_db(work)


def _clear_snapshot(epic_id: str) -> None:
    async def work(session: AsyncSession) -> None:
        # null(): SQL NULL, as migrated rows have; Python None would store a JSON null.
        await session.execute(
            update(Epic).where(Epic.id == uuid.UUID(epic_id)).values(report_snapshot=null())
        )

    run_db(work)


def test_archiving_saves_the_report_snapshot(client: TestClient) -> None:
    project_id, epic = _create(client)
    assert _snapshot(epic["id"]) is None
    _archive(client, project_id, epic["id"])
    snapshot = _snapshot(epic["id"])
    assert snapshot is not None
    assert (snapshot["schema_version"], snapshot["backfilled"]) == (3, False)
    assert datetime.fromisoformat(snapshot["generated_at"])
    assert snapshot["report"] == client.get(f"{_base(project_id, epic['id'])}/report").json()
    assert snapshot["report"]["archive"]["reason"] == REASON


def test_archive_is_undone_when_the_snapshot_fails(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    project_id, epic = _create(client)

    async def broken(*_: Any) -> None:
        raise RuntimeError("report failed")

    monkeypatch.setattr(epic_report_service, "build_report", broken)
    with pytest.raises(RuntimeError):
        _archive(client, project_id, epic["id"])
    assert client.get(_base(project_id, epic["id"])).json()["archived_at"] is None
    assert _events(epic["id"]) == []
    assert _snapshot(epic["id"]) is None


def test_snapshot_survives_board_project_and_agent_changes(client: TestClient) -> None:
    project_id, epic = _create(client)
    agent = make_agent(client, project_id, name="Architect")
    put_inline_pipeline(client, project_id, columns={"doing": {"agents": [{"name": "Architect"}]}})
    _add_card(client, epic["id"])
    _archive(client, project_id, epic["id"])
    original = _snapshot(epic["id"])
    report_url = f"{_base(project_id, epic['id'])}/report"
    before = client.get(report_url).json()

    put_inline_pipeline(client, project_id, columns={"doing": {"agents": []}})
    assert client.patch(f"/api/v1/projects/{project_id}", json={"name": "Renamed"}).status_code == 200
    assert client.patch(f"/api/v1/projects/{project_id}/agents/{agent['id']}", json={"name": "Lead"}).status_code == 200

    assert _snapshot(epic["id"]) == original
    after = client.get(report_url).json()
    assert after == before
    assert after["project"]["name"] == "Demo"
    assert after["prd"] == "PRD of Auth"


def test_snapshot_freezes_the_repository_labels_after_alias_change_and_unlink(client: TestClient) -> None:
    from tests.test_usage_summary import add_record

    project = make_project(
        client,
        repositories=[
            {"repo_url": "https://github.com/acme/api", "alias": "api"},
            {"repo_url": "https://github.com/acme/web", "alias": "web"},
        ],
    )
    api, web = (repo["id"] for repo in project["repositories"])
    epic = client.post(f"/api/v1/projects/{project['id']}/epics", json={"title": "Auth"}).json()
    card = client.post(f"/api/v1/epics/{epic['id']}/cards", json={"title": "W1", "repository_id": web}).json()
    _set_card(card["id"], is_archived=True)
    add_record(project["id"], None, at=datetime(2026, 10, 1), cost="1.0", epic_id=epic["id"], repository_id=web)
    assert _archive(client, project["id"], epic["id"]).status_code == 200
    report_url = f"{_base(project['id'], epic['id'])}/report"
    before = client.get(report_url).json()
    assert [(r["label"], r["unlinked"], r["usage"]["cost_usd"]) for r in before["repositories"]] == [("web", False, 1.0)]

    base = f"/api/v1/projects/{project['id']}/repositories"
    assert client.patch(f"{base}/{web}", json={"alias": "frontend"}).status_code == 200
    response = client.delete(f"{base}/{web}")
    assert response.status_code == 204, response.text

    after = client.get(report_url).json()
    assert after == before
    assert after["cards"][0]["repository"]["label"] == "web"
    # The live report of the same data would show the new state.
    async def live(session: AsyncSession) -> list[tuple[str, bool]]:
        report = await epic_report_service.build_report(session, uuid.UUID(epic["id"]))
        return [(r.label, r.unlinked) for r in report.repositories]

    assert run_db(live) == [("frontend", True)]
    assert api


def test_deleting_an_archived_epic_removes_its_snapshot(client: TestClient) -> None:
    project_id, epic = _create(client)
    _archive(client, project_id, epic["id"])
    assert _delete(client, project_id, epic["id"], "Auth").status_code == 204

    async def work(session: AsyncSession) -> int:
        return int(await session.scalar(select(func.count()).select_from(Epic)) or 0)

    assert run_db(work) == 0


def test_backfill_fills_missing_snapshots_once(client: TestClient) -> None:
    project_id, epic = _create(client)
    _archive(client, project_id, epic["id"])
    _clear_snapshot(epic["id"])

    assert asyncio.run(backfill_report_snapshots(db.session)) == 1
    snapshot = _snapshot(epic["id"])
    assert snapshot is not None and snapshot["backfilled"] is True
    assert snapshot["report"]["archive"]["reason"] == REASON
    assert asyncio.run(backfill_report_snapshots(db.session)) == 0
    assert _snapshot(epic["id"]) == snapshot


def test_backfill_failure_on_one_epic_does_not_stop_the_others(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = make_project(client)
    ids = []
    for title in ("First", "Second"):
        epic = client.post(f"/api/v1/projects/{project['id']}/epics", json={"title": title}).json()
        _archive(client, project["id"], epic["id"])
        _clear_snapshot(epic["id"])
        ids.append(epic["id"])
    real = epic_report_service.build_report

    async def flaky(session: AsyncSession, epic_id: uuid.UUID) -> Any:
        if str(epic_id) == ids[0]:
            raise RuntimeError("broken")
        return await real(session, epic_id)

    monkeypatch.setattr(epic_report_service, "build_report", flaky)
    assert asyncio.run(backfill_report_snapshots(db.session)) == 1
    assert _snapshot(ids[0]) is None
    assert _snapshot(ids[1]) is not None


def test_report_of_an_archived_epic_without_snapshot_backfills_it(client: TestClient) -> None:
    project_id, epic = _create(client)
    _archive(client, project_id, epic["id"])
    _clear_snapshot(epic["id"])
    report = client.get(f"{_base(project_id, epic['id'])}/report").json()
    snapshot = _snapshot(epic["id"])
    assert snapshot is not None and snapshot["backfilled"] is True
    assert snapshot["report"] == report


# ---------- delete (US3) ----------


def _delete(client: TestClient, project_id: str, epic_id: str, title: str) -> Any:
    return client.request("DELETE", _base(project_id, epic_id), json={"confirm_title": title})


def _counts(epic_id: str, card_ids: list[str]) -> dict[str, int]:
    async def work(session: AsyncSession) -> dict[str, int]:
        d = uuid.UUID(epic_id)
        cards = [uuid.UUID(c) for c in card_ids]

        async def count(model: Any, *where: Any) -> int:
            return int(await session.scalar(select(func.count()).select_from(model).where(*where)) or 0)

        return {
            "epics": await count(Epic, Epic.id == d),
            "cards": await count(TaskCard, TaskCard.epic_id == d),
            "runs": await count(AgentRun, or_(AgentRun.epic_id == d, AgentRun.card_id.in_(cards))),
            "logs": await count(AgentRunLog, AgentRunLog.card_id.in_(cards)),
            "events": await count(EpicArchiveEvent, EpicArchiveEvent.epic_id == d),
        }

    return run_db(work)


def test_delete_requires_the_permission(client: TestClient, login_as: Callable[..., tuple[TestClient, Any]]) -> None:
    project_id, epic = _create(client)
    member, _ = login_as(role="member")
    response = _delete(member, project_id, epic["id"], "Auth")
    assert response.status_code == 403
    assert response.json() == {"detail": "Permission required", "code": "forbidden", "permission": "epic.delete"}
    assert client.get(_base(project_id, epic["id"])).status_code == 200


def test_delete_requires_the_exact_title(client: TestClient) -> None:
    project_id, epic = _create(client)
    assert _delete(client, project_id, epic["id"], "auth").status_code == 422
    assert client.get(_base(project_id, epic["id"])).status_code == 200


def test_delete_is_blocked_while_agents_work(client: TestClient) -> None:
    project_id, epic = _create(client)
    card = _add_card(client, epic["id"])
    _set_card(card["id"], status=CardStatus.RUNNING)
    response = _delete(client, project_id, epic["id"], "Auth")
    assert response.status_code == 409
    assert response.json()["code"] == "epic_busy"


@pytest.mark.parametrize("archived", [True, False])
def test_delete_removes_everything_and_keeps_a_trace(client: TestClient, archived: bool) -> None:
    project_id, epic = _create(client)
    cards = [_add_card(client, epic["id"], f"Card {i}")["id"] for i in range(2)]
    _add_run(project_id, AgentRunStatus.SUCCESS, epic_id=epic["id"])
    _add_run(project_id, AgentRunStatus.FAILED, card_id=cards[0])

    async def add_log(session: AsyncSession) -> None:
        card = await session.get(TaskCard, uuid.UUID(cards[0]))
        assert card is not None
        session.add(
            AgentRunLog(card_id=card.id, board_id=card.board_id, job_id=uuid.uuid4(), column="doing", chunk="hello")
        )

    run_db(add_log)
    if archived:
        _archive(client, project_id, epic["id"])

    response = _delete(client, project_id, epic["id"], "  Auth ")
    assert response.status_code == 204, response.text
    assert _counts(epic["id"], cards) == dict.fromkeys(
        ("epics", "cards", "runs", "logs", "events"), 0
    )
    assert client.get(_base(project_id, epic["id"])).status_code == 404

    async def deletions(session: AsyncSession) -> list[tuple[str, str, str, str]]:
        rows = await session.scalars(select(EpicDeletion))
        return [(str(r.epic_id), str(r.project_id), r.title, r.deleted_by) for r in rows]

    assert run_db(deletions) == [(epic["id"], project_id, "Auth", "admin")]


def test_delete_removes_the_archived_technical_epic_too(client: TestClient) -> None:
    from app.models import DiscoverIdea, IdeaKind, TechDecision, TechDecisionVersion, TechRound
    from tests.conftest import runner_online
    from tests.test_epic_technical import NEW_PRD, confirm, refined_epic, reopen_product, start

    project = make_project(client)
    with runner_online(client, project) as runner:
        epic, _ = refined_epic(client, project, runner)
        assert confirm(client, reopen_product(epic)).status_code == 201
        start(client, epic)  # a new conversation and round next to the archived ones
    epic_id = uuid.UUID(epic["id"])

    async def technical(session: AsyncSession) -> dict[str, int]:
        async def count(model: Any, *where: Any) -> int:
            return int(await session.scalar(select(func.count()).select_from(model).where(*where)) or 0)

        return {
            "conversations": await count(
                DiscoverIdea, DiscoverIdea.epic_id == epic_id, DiscoverIdea.kind == IdeaKind.TECHNICAL
            ),
            "rounds": await count(TechRound, TechRound.epic_id == epic_id),
            "decisions": await count(TechDecision, TechDecision.epic_id == epic_id),
            "versions": await count(TechDecisionVersion),
        }

    assert run_db(technical) == {"conversations": 2, "rounds": 2, "decisions": 3, "versions": 3}
    response = _delete(client, project["id"], epic["id"], NEW_PRD["title"])
    assert response.status_code == 204, response.text
    assert run_db(technical) == dict.fromkeys(("conversations", "rounds", "decisions", "versions"), 0)


def test_archiving_controller_card_directly_respects_preconditions(client: TestClient) -> None:
    project_id, epic = _create(client, "Checkout")
    controller = next(c for c in epic["cards"] if c["type"] == "epic")
    _set_card(controller["id"], column="production")

    # Blocked while epic is in planning
    res_planning = client.post(f"/api/v1/cards/{controller['id']}/archive")
    assert res_planning.status_code == 409
    assert res_planning.json()["code"] == "epic_completion_blocked"
    assert client.get(f"/api/v1/cards/{controller['id']}").json()["is_archived"] is False

    # Move epic to executing with an active child card -> still blocked
    child = _add_card(client, epic["id"], "Child task")

    async def set_executing(session: AsyncSession) -> None:
        row = await session.get(Epic, uuid.UUID(epic["id"]))
        assert row is not None
        row.status = "executing"

    run_db(set_executing)
    res_child = client.post(f"/api/v1/cards/{controller['id']}/archive")
    assert res_child.status_code == 409
    assert res_child.json()["code"] == "epic_completion_blocked"

    # Archive child -> archiving controller now completes the epic
    _set_card(child["id"], column="production")
    assert client.post(f"/api/v1/cards/{child['id']}/archive").status_code == 200
    res_ok = client.post(f"/api/v1/cards/{controller['id']}/archive")
    assert res_ok.status_code == 200, res_ok.text
    assert res_ok.json()["is_archived"] is True
    completed = client.get(_base(project_id, epic["id"])).json()
    assert completed["status"] == "completed"
    assert completed["completed_at"] is not None
