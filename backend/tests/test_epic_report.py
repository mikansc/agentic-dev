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
    EpicArchiveAction,
    EpicArchiveEvent,
    PipelineScope,
)
from app.core.database import db
from app.schemas.epic_report import SNAPSHOT_SCHEMAS
from app.services.epic_report import build_report
from tests.conftest import make_agent, make_project, run_db

T0 = datetime(2026, 10, 24, 10, 0, tzinfo=UTC)


def _create(client: TestClient) -> tuple[str, dict[str, Any]]:
    project = make_project(client)
    epic = client.post(
        f"/api/v1/projects/{project['id']}/epics", json={"title": "Auth", "objective": "Login", "prd": "# PRD"}
    ).json()
    return project["id"], epic


def _report(client: TestClient, project_id: str, epic_id: str) -> dict[str, Any]:
    response = client.get(f"/api/v1/projects/{project_id}/epics/{epic_id}/report")
    assert response.status_code == 200, response.text
    return response.json()


def _run(
    project_id: str,
    status: AgentRunStatus,
    minute: int,
    *,
    epic_id: str | None = None,
    card_id: str | None = None,
    target: str = "card_generation",
    agent_id: str | None = None,
    name: str = "Analyst",
    seconds: int = 60,
    output: str = "",
    effort: str | None = None,
) -> AgentRun:
    started = T0 + timedelta(minutes=minute) if status not in (AgentRunStatus.PENDING, AgentRunStatus.SKIPPED) else None
    # Legacy snapshots have no `effort` key; the report then omits it (D13).
    snapshot = {"name": name, **({"effort": effort} if effort is not None else {})}
    return AgentRun(
        project_id=uuid.UUID(project_id),
        job_id=uuid.uuid4(),
        epic_id=uuid.UUID(epic_id) if epic_id else None,
        card_id=uuid.UUID(card_id) if card_id else None,
        scope=PipelineScope.CARD_GENERATION if epic_id else PipelineScope.COLUMN,
        target=target,
        step_index=0,
        agent_id=uuid.UUID(agent_id) if agent_id else None,
        agent_snapshot=snapshot,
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


def test_report_of_a_new_epic(client: TestClient) -> None:
    project_id, epic = _create(client)
    report = _report(client, project_id, epic["id"])

    assert report["epic"]["title"] == "Auth"
    assert report["epic"]["status"] == "planning"
    assert report["project"]["id"] == project_id
    assert (report["prd"], report["technical_summary"], report["decisions"]) == ("# PRD", None, [])
    assert report["run_summary"] == []
    assert report["cards"] == []
    assert report["epic"]["cards_total"] == 0
    assert report["epic"]["cards_done"] == 0
    assert report["archive"] is None
    assert report["archive_history"] == []


def test_summary_counts_every_run_but_shows_only_the_latest_result(client: TestClient) -> None:
    project_id, epic = _create(client)
    agent = make_agent(client, project_id, name="Analyst")
    d = epic["id"]
    _add(
        _run(project_id, AgentRunStatus.FAILED, 0, epic_id=d, agent_id=agent["id"], output="first"),
        _run(project_id, AgentRunStatus.FAILED, 5, epic_id=d, agent_id=agent["id"], output="second"),
        _run(project_id, AgentRunStatus.SUCCESS, 10, epic_id=d, agent_id=agent["id"], output="final", seconds=30),
        _run(project_id, AgentRunStatus.SKIPPED, 20, epic_id=d, agent_id=agent["id"]),
        _run(project_id, AgentRunStatus.PENDING, 21, epic_id=d, agent_id=agent["id"]),
    )
    report = _report(client, project_id, d)

    assert report["run_summary"] == [
        {
            "scope": "card_generation",
            "target": "card_generation",
            "target_name": "card_generation",
            "total": 5,
            "success": 1,
            "failed": 2,
            "cancelled": 0,
            "skipped": 1,
            "duration_seconds": 150.0,
        }
    ]


def test_agents_removed_from_the_catalog_keep_their_snapshot_name(client: TestClient) -> None:
    project_id, epic = _create(client)
    card = client.post(f"/api/v1/epics/{epic['id']}/cards", json={"title": "Login page"}).json()
    _add(
        _run(project_id, AgentRunStatus.SUCCESS, 0, card_id=card["id"], target="doing", name="Old reviewer", output="a"),
        _run(project_id, AgentRunStatus.FAILED, 1, card_id=card["id"], target="doing", name="Writer", output="b"),
    )
    cards = [c for c in _report(client, project_id, epic["id"])["cards"] if c["id"] == card["id"]]
    latest = cards[0]["latest_runs"]
    assert sorted((r["agent_id"], r["agent_name"], r["output"]) for r in latest) == [
        (None, "Old reviewer", "a"),
        (None, "Writer", "b"),
    ]


def test_cards_carry_their_latest_runs_per_column(client: TestClient) -> None:
    project_id, epic = _create(client)
    card = client.post(f"/api/v1/epics/{epic['id']}/cards", json={"title": "Login page"}).json()
    _add(
        _run(project_id, AgentRunStatus.FAILED, 0, card_id=card["id"], target="doing", name="Dev", output="try 1"),
        _run(project_id, AgentRunStatus.SUCCESS, 3, card_id=card["id"], target="doing", name="Dev", output="try 2"),
        _run(project_id, AgentRunStatus.SUCCESS, 9, card_id=card["id"], target="review", name="Reviewer", output="ok"),
    )
    report = _report(client, project_id, epic["id"])

    task_cards = [c for c in report["cards"] if c["id"] == card["id"]]
    assert [(c["id"], c["title"], c["column"]) for c in task_cards] == [(card["id"], "Login page", "backlog")]
    latest = {(r["target"], r["agent_name"]): r["output"] for r in task_cards[0]["latest_runs"]}
    assert latest == {("doing", "Dev"): "try 2", ("review", "Reviewer"): "ok"}
    summary = {(s["scope"], s["target"]): s["total"] for s in report["run_summary"]}
    assert summary == {("column", "doing"): 2, ("column", "review"): 1}


def test_report_ignores_epic_controller_card_and_its_runs(client: TestClient) -> None:
    project_id, epic = _create(client)
    controller_id = epic["cards"][0]["id"]
    child = client.post(f"/api/v1/epics/{epic['id']}/cards", json={"title": "Child delivery"}).json()
    _add(
        _run(project_id, AgentRunStatus.SUCCESS, 0, card_id=controller_id, target="backlog", name="Bot", output="ignored"),
        _run(project_id, AgentRunStatus.SUCCESS, 1, card_id=child["id"], target="doing", name="Dev", output="done"),
    )
    report = _report(client, project_id, epic["id"])

    assert report["epic"]["cards_total"] == 1
    assert report["epic"]["cards_done"] == 0
    assert [c["id"] for c in report["cards"]] == [child["id"]]
    assert [(s["scope"], s["target"], s["total"]) for s in report["run_summary"]] == [("column", "doing", 1)]


def test_latest_runs_carry_the_snapshot_effort_and_omit_it_when_absent(client: TestClient) -> None:
    """D13: the report exposes the effort of the run's snapshot, and nothing for legacy snapshots."""
    project_id, epic = _create(client)
    card = client.post(f"/api/v1/epics/{epic['id']}/cards", json={"title": "Login page"}).json()
    _add(
        _run(project_id, AgentRunStatus.SUCCESS, 0, card_id=card["id"], target="doing", name="Dev", effort="high"),
        _run(project_id, AgentRunStatus.SUCCESS, 1, card_id=card["id"], target="review", name="Reviewer"),
    )
    task_card = [c for c in _report(client, project_id, epic["id"])["cards"] if c["id"] == card["id"]][0]
    latest = {(r["target"], r["agent_name"]): r["effort"] for r in task_card["latest_runs"]}
    assert latest == {("doing", "Dev"): "high", ("review", "Reviewer"): None}


def test_archive_header_and_history(client: TestClient) -> None:
    project_id, epic = _create(client)
    d = uuid.UUID(epic["id"])
    _add(
        EpicArchiveEvent(
            epic_id=d, action=EpicArchiveAction.ARCHIVE, reason="By mistake", actor="ana",
            status="planning", created_at=T0,
        ),
        EpicArchiveEvent(
            epic_id=d, action=EpicArchiveAction.UNARCHIVE, reason=None, actor="admin",
            status="planning", created_at=T0 + timedelta(hours=1),
        ),
    )
    archived = client.post(f"/api/v1/projects/{project_id}/epics/{epic['id']}/archive", json={"reason": "Done"})
    assert archived.status_code == 200
    report = _report(client, project_id, epic["id"])

    assert report["archive"]["reason"] == "Done"
    assert report["archive"]["actor"] == "admin"
    assert report["archive"]["status"] == "planning"
    assert [(e["action"], e["reason"]) for e in report["archive_history"]] == [
        ("archive", "By mistake"),
        ("unarchive", None),
        ("archive", "Done"),
    ]
    assert report["epic"]["archive_reason"] == "Done"


def test_report_of_another_projects_epic_is_not_found(client: TestClient) -> None:
    _, epic = _create(client)
    other = make_project(client, name="Other")
    response = client.get(f"/api/v1/projects/{other['id']}/epics/{epic['id']}/report")
    assert response.status_code == 404


def test_report_of_a_large_epic_is_fast_and_uses_few_queries(client: TestClient) -> None:
    project_id, epic = _create(client)
    cards = [
        client.post(f"/api/v1/epics/{epic['id']}/cards", json={"title": f"Card {i}"}).json()["id"]
        for i in range(50)
    ]
    runs = [
        _run(project_id, AgentRunStatus.SUCCESS, i, card_id=cards[i % 50], target="doing", name=f"Agent {i % 3}")
        for i in range(450)
    ]
    runs += [_run(project_id, AgentRunStatus.FAILED, i, epic_id=epic["id"]) for i in range(50)]
    _add(*runs)

    async def measure(session: AsyncSession) -> tuple[float, int, int]:
        statements: list[str] = []

        def count(*args: Any) -> None:
            statements.append(str(args[2]))

        assert db.engine is not None
        event.listen(db.engine.sync_engine, "before_cursor_execute", count)
        try:
            started = time.perf_counter()
            report = await build_report(session, uuid.UUID(epic["id"]))
            elapsed = time.perf_counter() - started
        finally:
            event.remove(db.engine.sync_engine, "before_cursor_execute", count)
        return elapsed, len(statements), sum(item.total for item in report.run_summary)

    elapsed, queries, total = run_db(measure)
    assert total == 500
    assert elapsed < 3.0
    # Epic+project, archive events, cards, runs, decisions (+ versions), board columns, and the repository
    # section (links, epic repositories, usage per repository): constant, not one per card.
    assert queries <= 10


# ---------- self-contained report (007 US3) ----------


def test_runs_and_archive_history_carry_names(client: TestClient) -> None:
    project_id, epic = _create(client)
    d = epic["id"]
    card = client.post(f"/api/v1/epics/{d}/cards", json={"title": "Login page"}).json()
    _add(
        _run(project_id, AgentRunStatus.SUCCESS, 0, epic_id=d, output="ok"),
        _run(project_id, AgentRunStatus.SUCCESS, 1, card_id=card["id"], target="doing", name="Dev", output="done"),
    )
    assert client.post(f"/api/v1/projects/{project_id}/epics/{d}/archive", json={"reason": "Done"}).status_code == 200
    report = _report(client, project_id, d)
    assert {(s["target"], s["target_name"]) for s in report["run_summary"]} == {
        ("card_generation", "card_generation"),
        ("doing", "Doing"),
    }
    task_card = [c for c in report["cards"] if c["id"] == card["id"]][0]
    assert task_card["latest_runs"][0]["target_name"] == "Doing"
    assert (task_card["column"], task_card["column_name"]) == ("backlog", "Backlog")
    assert [e["status"] for e in report["archive_history"]] == ["planning"]


# ---------- snapshots of former epics (feature 029) ----------


def test_delivery_snapshots_read_as_epic_reports() -> None:
    """Version 1 snapshots were written for deliveries: the phases become the PRD and the technical summary."""
    epic = {
        "id": str(uuid.uuid4()),
        "project_id": str(uuid.uuid4()),
        "title": "Auth",
        "objective": "Login",
        "phase": "execution",
        "phase_name": "Execução",
        "archived_at": T0.isoformat(),
        "archived_by": "ana",
        "archived_by_id": None,
        "archive_reason": "Done",
        "created_at": T0.isoformat(),
        "updated_at": T0.isoformat(),
    }
    event = {"action": "archive", "reason": "Done", "actor": "ana", "actor_id": None, "phase": "execution",
             "phase_name": "Execução", "created_at": T0.isoformat()}
    stage = {"status": "approved", "artifacts": {}, "latest_runs": []}
    report = SNAPSHOT_SCHEMAS[1](
        {
            "delivery": epic,
            "project": {"id": epic["project_id"], "name": "Demo"},
            "archive": event,
            "archive_history": [event],
            "stages": [
                {**stage, "phase": "discovery", "name": "Discovery", "position": 0, "content": "# PRD"},
                {**stage, "phase": "technical_studies", "name": "Estudos Técnicos", "position": 1, "content": "Spike"},
                {**stage, "phase": "technical_decisions", "name": "Decisões Técnicas", "position": 2, "content": " "},
                {**stage, "phase": "task_breakdown", "name": "Lista de Tarefas", "position": 3, "content": "- [ ] A"},
            ],
            "run_summary": [
                {"scope": "phase", "target": "discovery", "target_name": "Discovery", "total": 1, "success": 1,
                 "failed": 0, "cancelled": 0, "skipped": 0, "duration_seconds": 1.0}
            ],
            "cards": [],
        }
    )
    assert (report.epic.title, report.epic.archive_reason) == ("Auth", "Done")
    assert report.prd == "# PRD"
    assert report.technical_summary == "## Estudos Técnicos\n\nSpike"
    assert report.archive is not None and report.archive.status == "Execução"
    assert report.run_summary[0].scope == PipelineScope.LEGACY_PHASE


def test_report_after_a_reconfirmed_prd(client: TestClient) -> None:
    from tests.conftest import finish_discover_turn, runner_online
    from tests.test_epic_technical import NEW_PRD, THREE, close_with, confirm, conversation, reopen_product, start

    turn_usage = {"state": "complete", "input_tokens": 10, "output_tokens": 20, "cache_read_tokens": 0,
                  "cache_write_tokens": 0, "cost_usd": 0.25, "models": []}
    project = make_project(client)
    project_id = project["id"]
    epic = client.post(
        f"/api/v1/projects/{project_id}/epics", json={"title": "Auth", "objective": "Login", "prd": "# PRD"}
    ).json()
    with runner_online(client, project) as runner:
        idea = conversation(client, start(client, epic))
        finish_discover_turn(client, idea, {"type": "text", "text": "ok"}, runner=runner, usage=turn_usage)
        assert client.post(f"/api/v1/projects/{project_id}/epics/{epic['id']}/technical/close").status_code == 202
        finish_discover_turn(client, idea, THREE, runner=runner, usage=turn_usage)
        assert len(_report(client, project_id, epic["id"])["decisions"]) == 3
        before = client.get(f"/api/v1/projects/{project_id}/epics/{epic['id']}/usage").json()
        assert confirm(client, reopen_product(epic)).status_code == 201
        report = _report(client, project_id, epic["id"])
        # The new technical refinement is the only one the report shows.
        new = conversation(client, start(client, epic))
        close_with(client, epic, new, runner, {**THREE, "decisions": THREE["decisions"][:1]})
        refined = _report(client, project_id, epic["id"])
    usage = client.get(f"/api/v1/projects/{project_id}/epics/{epic['id']}/usage").json()

    assert (report["epic"]["title"], report["prd"]) == (NEW_PRD["title"], NEW_PRD["prd"])
    assert report["technical_summary"] is None and report["decisions"] == []
    assert [d["key"] for d in refined["decisions"]] == ["D1"]
    # Usage and cost keep the archived technical turns and add the new ones (RF-16, CA-14).
    assert (before["runs"], before["cost_usd"]) == (2, 0.5)
    assert (usage["runs"], usage["cost_usd"]) == (2 + 2, 0.5)


def test_v2_snapshot_normalizes_ready_for_merge_to_executing() -> None:
    import uuid
    from datetime import UTC, datetime

    from app.models.enums import EpicStatus

    now = datetime(2026, 10, 1, tzinfo=UTC).isoformat()
    payload = {
        "epic": {
            "id": str(uuid.uuid4()),
            "project_id": str(uuid.uuid4()),
            "title": "Auth",
            "objective": "Login",
            "status": "ready_for_merge",
            "feature_pr_state": "open",
            "created_at": now,
            "updated_at": now,
        },
        "project": {"id": str(uuid.uuid4()), "name": "Demo"},
        "prd": "# PRD",
        "technical_summary": None,
        "decisions": [],
        "archive": None,
        "archive_history": [],
        "run_summary": [],
        "cards": [],
    }
    report = SNAPSHOT_SCHEMAS[2](payload)
    assert report.epic.status == EpicStatus.EXECUTING
    assert payload["epic"]["status"] == "ready_for_merge"  # type: ignore[index]


# ---------- repositories (epic 1e9a218d, D18) ----------


def test_report_has_the_card_repository_and_a_section_per_repository(client: TestClient) -> None:
    from app.models import EpicRepository, FeaturePrState, PrepareStatus
    from tests.test_usage_summary import add_record

    project = make_project(
        client,
        repositories=[
            {"repo_url": "https://github.com/acme/api", "alias": "api"},
            {"repo_url": "https://github.com/acme/web", "alias": "web"},
            {"repo_url": "https://github.com/acme/docs", "alias": "docs"},
        ],
    )
    api, web, _ = (repo["id"] for repo in project["repositories"])
    epic = client.post(f"/api/v1/projects/{project['id']}/epics", json={"title": "Auth"}).json()
    cards = [
        client.post(f"/api/v1/epics/{epic['id']}/cards", json={"title": title, "repository_id": repo}).json()
        for title, repo in (("A1", api), ("A2", api), ("W1", web))
    ]
    _add(EpicRepository(
        epic_id=uuid.UUID(epic["id"]), repository_id=uuid.UUID(api), position=0, prepare_status=PrepareStatus.DONE,
        feature_pr_url="https://github.com/acme/api/pull/7", feature_pr_state=FeaturePrState.OPEN,
    ))
    agent = make_agent(client, project["id"])
    add_record(project["id"], agent["id"], at=T0, cost="2.0", epic_id=epic["id"], repository_id=api)
    add_record(project["id"], agent["id"], at=T0, cost="1.0", epic_id=epic["id"], repository_id=web)
    add_record(project["id"], agent["id"], at=T0, source="discover", cost="0.5", epic_id=epic["id"])

    report = _report(client, project["id"], epic["id"])
    assert [(c["title"], c["repository"]["label"]) for c in report["cards"]] == [
        ("A1", "api"), ("A2", "api"), ("W1", "web"),
    ]
    assert cards[0]["id"] == report["cards"][0]["id"]
    # Prepared first, then the project's order; docs has no card, preparation or usage.
    assert [
        (r["label"], r["prepare_status"], r["feature_pr_url"], r["feature_pr_state"], r["cards_total"],
         r["usage"]["cost_usd"], r["usage"]["tokens"]["total"])
        for r in report["repositories"]
    ] == [
        ("api", "done", "https://github.com/acme/api/pull/7", "open", 2, 2.0, 1000),
        ("web", None, None, None, 1, 1.0, 1000),
    ]
    assert report["project_level_usage"]["cost_usd"] == 0.5


def test_report_without_planning_usage_has_no_project_level_usage(client: TestClient) -> None:
    project_id, epic = _create(client)
    report = _report(client, project_id, epic["id"])
    assert (report["repositories"], report["project_level_usage"]) == ([], None)


def test_v2_snapshot_reads_without_the_repository_section() -> None:
    now = datetime(2026, 10, 1, tzinfo=UTC).isoformat()
    card = {
        "id": str(uuid.uuid4()), "title": "C", "column": "doing", "status": "idle", "branch_name": None,
        "commit_hash": None, "archived_at": None, "latest_runs": [],
    }
    payload = {
        "epic": {
            "id": str(uuid.uuid4()), "project_id": str(uuid.uuid4()), "title": "Auth", "objective": "",
            "status": "completed", "created_at": now, "updated_at": now,
        },
        "project": {"id": str(uuid.uuid4()), "name": "Demo"},
        "prd": "", "technical_summary": None, "decisions": [], "archive": None, "archive_history": [],
        "run_summary": [], "cards": [card],
    }
    report = SNAPSHOT_SCHEMAS[2](payload)
    assert (report.repositories, report.project_level_usage, report.cards[0].repository) == ([], None, None)


def test_report_marks_removed_decisions_after_the_active_ones(client: TestClient) -> None:
    from tests.conftest import make_epic_cards, seed_decisions

    project_id, epic = _create(client)
    seed_decisions(epic["id"], ["D1", "D2", "D3"], removed=("D1",))
    card = make_epic_cards(client, project_id, epic["id"], ["Implementar"])[0]
    from tests.conftest import set_card

    set_card(card["id"], decision_keys=["D1", "D2"], requirement_refs=["RF-01"])

    report = _report(client, project_id, epic["id"])

    # The removed decision stays as history, flagged, after the active ones.
    assert [(d["key"], d["removed"]) for d in report["decisions"]] == [("D2", False), ("D3", False), ("D1", True)]
    assert [(c["decision_keys"], c["requirement_refs"]) for c in report["cards"]] == [(["D1", "D2"], ["RF-01"])]
