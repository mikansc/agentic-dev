import time
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    AgentRun,
    AgentRunStatus,
    DeliveryArchiveAction,
    DeliveryArchiveEvent,
    DeliveryStageData,
    PipelineScope,
)
from app.core.database import db
from app.services.delivery_report import build_report
from tests.conftest import make_agent, make_project, run_db

T0 = datetime(2026, 10, 24, 10, 0, tzinfo=UTC)


def _create(client: TestClient) -> tuple[str, dict[str, Any]]:
    project = make_project(client)
    delivery = client.post(
        f"/api/v1/projects/{project['id']}/deliveries", json={"title": "Auth", "objective": "Login"}
    ).json()
    return project["id"], delivery


def _report(client: TestClient, project_id: str, delivery_id: str) -> dict[str, Any]:
    response = client.get(f"/api/v1/projects/{project_id}/deliveries/{delivery_id}/report")
    assert response.status_code == 200, response.text
    return response.json()


def _run(
    project_id: str,
    status: AgentRunStatus,
    minute: int,
    *,
    delivery_id: str | None = None,
    card_id: str | None = None,
    target: str = "discovery",
    agent_id: str | None = None,
    name: str = "Analyst",
    seconds: int = 60,
    output: str = "",
) -> AgentRun:
    started = T0 + timedelta(minutes=minute) if status not in (AgentRunStatus.PENDING, AgentRunStatus.SKIPPED) else None
    return AgentRun(
        project_id=uuid.UUID(project_id),
        job_id=uuid.uuid4(),
        delivery_id=uuid.UUID(delivery_id) if delivery_id else None,
        card_id=uuid.UUID(card_id) if card_id else None,
        scope=PipelineScope.PHASE if delivery_id else PipelineScope.COLUMN,
        target=target,
        step_index=0,
        agent_id=uuid.UUID(agent_id) if agent_id else None,
        agent_snapshot={"name": name},
        status=status,
        output=output,
        started_at=started,
        finished_at=started + timedelta(seconds=seconds) if started else None,
        created_at=T0 + timedelta(minutes=minute),
    )


def _add(*rows: Any) -> None:
    async def work(session: AsyncSession) -> None:
        session.add_all(rows)

    run_db(work)


def test_report_of_a_new_delivery(client: TestClient) -> None:
    project_id, delivery = _create(client)
    report = _report(client, project_id, delivery["id"])

    assert report["delivery"]["title"] == "Auth"
    assert report["project"]["id"] == project_id
    assert [(s["phase"], s["status"]) for s in report["stages"]] == [
        ("discovery", "draft"),
        ("technical_studies", "not_started"),
        ("technical_decisions", "not_started"),
        ("task_breakdown", "not_started"),
        ("execution", "not_started"),
    ]
    assert report["run_summary"] == []
    assert report["cards"] == []
    assert report["archive"] is None
    assert report["archive_history"] == []


def test_summary_counts_every_run_but_shows_only_the_latest_result(client: TestClient) -> None:
    project_id, delivery = _create(client)
    agent = make_agent(client, project_id, name="Analyst")
    d = delivery["id"]
    _add(
        _run(project_id, AgentRunStatus.FAILED, 0, delivery_id=d, agent_id=agent["id"], output="first"),
        _run(project_id, AgentRunStatus.FAILED, 5, delivery_id=d, agent_id=agent["id"], output="second"),
        _run(project_id, AgentRunStatus.SUCCESS, 10, delivery_id=d, agent_id=agent["id"], output="final", seconds=30),
        _run(project_id, AgentRunStatus.SKIPPED, 20, delivery_id=d, agent_id=agent["id"]),
        _run(project_id, AgentRunStatus.PENDING, 21, delivery_id=d, agent_id=agent["id"]),
    )
    report = _report(client, project_id, d)

    assert report["run_summary"] == [
        {
            "scope": "phase",
            "target": "discovery",
            "target_name": "Discovery",
            "total": 5,
            "success": 1,
            "failed": 2,
            "cancelled": 0,
            "skipped": 1,
            "duration_seconds": 150.0,
        }
    ]
    latest = report["stages"][0]["latest_runs"]
    assert [(r["agent_name"], r["status"], r["output"]) for r in latest] == [("Analyst", "success", "final")]
    assert latest[0]["agent_id"] == agent["id"]


def test_agents_removed_from_the_catalog_keep_their_snapshot_name(client: TestClient) -> None:
    project_id, delivery = _create(client)
    _add(
        _run(project_id, AgentRunStatus.SUCCESS, 0, delivery_id=delivery["id"], name="Old reviewer", output="a"),
        _run(project_id, AgentRunStatus.FAILED, 1, delivery_id=delivery["id"], name="Writer", output="b"),
    )
    latest = _report(client, project_id, delivery["id"])["stages"][0]["latest_runs"]
    assert sorted((r["agent_id"], r["agent_name"], r["output"]) for r in latest) == [
        (None, "Old reviewer", "a"),
        (None, "Writer", "b"),
    ]


def test_cards_carry_their_latest_runs_per_column(client: TestClient) -> None:
    project_id, delivery = _create(client)
    card = client.post(f"/api/v1/deliveries/{delivery['id']}/cards", json={"title": "Login page"}).json()
    _add(
        _run(project_id, AgentRunStatus.FAILED, 0, card_id=card["id"], target="doing", name="Dev", output="try 1"),
        _run(project_id, AgentRunStatus.SUCCESS, 3, card_id=card["id"], target="doing", name="Dev", output="try 2"),
        _run(project_id, AgentRunStatus.SUCCESS, 9, card_id=card["id"], target="review", name="Reviewer", output="ok"),
    )
    report = _report(client, project_id, delivery["id"])

    assert [(c["id"], c["title"], c["column"]) for c in report["cards"]] == [(card["id"], "Login page", "backlog")]
    latest = {(r["target"], r["agent_name"]): r["output"] for r in report["cards"][0]["latest_runs"]}
    assert latest == {("doing", "Dev"): "try 2", ("review", "Reviewer"): "ok"}
    summary = {(s["scope"], s["target"]): s["total"] for s in report["run_summary"]}
    assert summary == {("column", "doing"): 2, ("column", "review"): 1}


def test_archive_header_and_history(client: TestClient) -> None:
    project_id, delivery = _create(client)
    d = uuid.UUID(delivery["id"])
    _add(
        DeliveryArchiveEvent(
            delivery_id=d, action=DeliveryArchiveAction.ARCHIVE, reason="By mistake", actor="ana",
            phase="discovery", created_at=T0,
        ),
        DeliveryArchiveEvent(
            delivery_id=d, action=DeliveryArchiveAction.UNARCHIVE, reason=None, actor="admin",
            phase="discovery", created_at=T0 + timedelta(hours=1),
        ),
    )
    archived = client.post(f"/api/v1/projects/{project_id}/deliveries/{delivery['id']}/archive", json={"reason": "Done"})
    assert archived.status_code == 200
    report = _report(client, project_id, delivery["id"])

    assert report["archive"]["reason"] == "Done"
    assert report["archive"]["actor"] == "admin"
    assert report["archive"]["phase"] == "discovery"
    assert [(e["action"], e["reason"]) for e in report["archive_history"]] == [
        ("archive", "By mistake"),
        ("unarchive", None),
        ("archive", "Done"),
    ]
    assert report["delivery"]["archive_reason"] == "Done"


def test_report_of_another_projects_delivery_is_not_found(client: TestClient) -> None:
    _, delivery = _create(client)
    other = make_project(client, name="Other")
    response = client.get(f"/api/v1/projects/{other['id']}/deliveries/{delivery['id']}/report")
    assert response.status_code == 404


def test_report_of_a_large_delivery_is_fast_and_uses_few_queries(client: TestClient) -> None:
    project_id, delivery = _create(client)
    cards = [
        client.post(f"/api/v1/deliveries/{delivery['id']}/cards", json={"title": f"Card {i}"}).json()["id"]
        for i in range(50)
    ]
    runs = [
        _run(project_id, AgentRunStatus.SUCCESS, i, card_id=cards[i % 50], target="doing", name=f"Agent {i % 3}")
        for i in range(450)
    ]
    runs += [_run(project_id, AgentRunStatus.FAILED, i, delivery_id=delivery["id"]) for i in range(50)]
    _add(*runs)

    async def measure(session: AsyncSession) -> tuple[float, int, int]:
        statements: list[str] = []

        def count(*args: Any) -> None:
            statements.append(str(args[2]))

        assert db.engine is not None
        event.listen(db.engine.sync_engine, "before_cursor_execute", count)
        try:
            started = time.perf_counter()
            report = await build_report(session, uuid.UUID(delivery["id"]))
            elapsed = time.perf_counter() - started
        finally:
            event.remove(db.engine.sync_engine, "before_cursor_execute", count)
        return elapsed, len(statements), sum(item.total for item in report.run_summary)

    elapsed, queries, total = run_db(measure)
    assert total == 500
    assert elapsed < 3.0
    # Delivery+project, stages, archive events, cards, runs, project phases, board columns:
    # constant, not one per card.
    assert queries <= 7


# ---------- self-contained report (007 US3) ----------


def test_stages_follow_the_project_phases_with_names_and_positions(client: TestClient) -> None:
    project = make_project(client)
    pid = project["id"]
    body = {
        "version": 0,
        "phases": [
            {"key": "discovery", "name": "Descoberta"},
            {"name": "Segurança"},
            {"key": "task_breakdown", "name": "Tarefas"},
            {"key": "execution", "name": "Kanban"},
        ],
    }
    assert client.put(f"/api/v1/projects/{pid}/phases", json=body).status_code == 200
    delivery = client.post(f"/api/v1/projects/{pid}/deliveries", json={"title": "Auth"}).json()
    stages = _report(client, pid, delivery["id"])["stages"]
    assert [(s["name"], s["position"]) for s in stages] == [
        ("Descoberta", 0),
        ("Segurança", 1),
        ("Tarefas", 2),
        ("Kanban", 3),
    ]


def test_stage_of_an_unknown_phase_goes_last_under_its_key(client: TestClient) -> None:
    project_id, delivery = _create(client)
    _add(DeliveryStageData(delivery_id=uuid.UUID(delivery["id"]), phase="legacy_review", content="old", artifacts={}))
    stages = _report(client, project_id, delivery["id"])["stages"]
    assert (stages[-1]["phase"], stages[-1]["name"], stages[-1]["content"]) == ("legacy_review", "legacy_review", "old")
    assert len(stages) == 6


def test_runs_and_archive_history_carry_names(client: TestClient) -> None:
    project_id, delivery = _create(client)
    d = delivery["id"]
    card = client.post(f"/api/v1/deliveries/{d}/cards", json={"title": "Login page"}).json()
    _add(
        _run(project_id, AgentRunStatus.SUCCESS, 0, delivery_id=d, output="ok"),
        _run(project_id, AgentRunStatus.SUCCESS, 1, card_id=card["id"], target="doing", name="Dev", output="done"),
    )
    assert client.post(f"/api/v1/projects/{project_id}/deliveries/{d}/archive", json={"reason": "Done"}).status_code == 200
    report = _report(client, project_id, d)
    assert {(s["target"], s["target_name"]) for s in report["run_summary"]} == {
        ("discovery", "Discovery"),
        ("doing", "Doing"),
    }
    assert report["stages"][0]["latest_runs"][0]["target_name"] == "Discovery"
    assert report["cards"][0]["latest_runs"][0]["target_name"] == "Doing"
    assert (report["cards"][0]["column"], report["cards"][0]["column_name"]) == ("backlog", "Backlog")
    assert [(e["phase"], e["phase_name"]) for e in report["archive_history"]] == [("discovery", "Discovery")]
    assert report["archive"]["phase_name"] == "Discovery"
