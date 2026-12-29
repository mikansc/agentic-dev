"""GET /usage/handoff-metrics: executions, failures and rework by column (epic 3d19367b, D9/D10)."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AgentRun, AgentRunContext, AgentRunStatus, CardHandoff, HandoffOrigin, PipelineScope
from app.models.enums import AgentRunOutcome
from tests.conftest import default_board, make_agent, make_project, run_db

URL = "/api/v1/usage/handoff-metrics"
DAY = datetime(2026, 12, 10, 12, tzinfo=UTC)
PERIOD = {"from": "2026-12-02", "to": "2026-12-23", "tz": "UTC"}


@pytest.fixture
def setup(client: TestClient) -> dict[str, Any]:
    project = make_project(client, name="Metrics", repo_url="https://github.com/acme/metrics")
    agent = make_agent(client, project["id"], name="Coder")
    board = default_board(client, project["id"])
    cards = [client.post(f"/api/v1/projects/{project['id']}/cards", json={"title": f"Card {i}"}).json() for i in range(2)]
    return {"project": project, "agent": agent, "board": board, "cards": cards}


def add_job(
    s: dict[str, Any],
    column: str,
    *,
    card: int = 0,
    at: datetime = DAY,
    status: str = "success",
    outcome: str | None = None,
    error: str | None = None,
    isolated: bool = False,
    retry: bool = False,
    warnings: list[dict[str, str]] | None = None,
    chars: int | None = None,
) -> None:
    async def work(session: AsyncSession) -> None:
        retry_of = None
        if retry:
            retry_of = AgentRun(
                project_id=uuid.UUID(s["project"]["id"]), job_id=uuid.uuid4(), card_id=uuid.UUID(s["cards"][card]["id"]),
                scope=PipelineScope.COLUMN, target=column, step_index=0, status=AgentRunStatus.FAILED,
                created_at=datetime(2026, 11, 1, tzinfo=UTC),
            )
            session.add(retry_of)
            await session.flush()
        session.add(
            AgentRun(
                project_id=uuid.UUID(s["project"]["id"]), job_id=uuid.uuid4(), card_id=uuid.UUID(s["cards"][card]["id"]),
                board_id=uuid.UUID(s["board"]["id"]), scope=PipelineScope.COLUMN, target=column, step_index=0,
                agent_id=uuid.UUID(s["agent"]["id"]), agent_snapshot={"name": "Coder"}, status=AgentRunStatus(status),
                outcome=AgentRunOutcome(outcome) if outcome else None, error=error, isolated=isolated,
                retry_of_run_id=retry_of.id if retry_of else None, warnings=warnings or [],
                consumed_handoff_chars=chars, created_at=at,
            )
        )

    run_db(work)


def metrics(client: TestClient, **extra: str) -> dict[str, dict[str, Any]]:
    response = client.get(URL, params={**PERIOD, **extra})
    assert response.status_code == 200, response.text
    return {c["column_key"]: c for c in response.json()["columns"]}


def test_failure_definition(client: TestClient, setup: dict[str, Any]) -> None:
    add_job(setup, "doing", status="success")
    add_job(setup, "doing", status="failed", outcome="error", error="boom")  # failed with outcome=error: verdict
    add_job(setup, "doing", status="failed", outcome=None, error="crash")  # no outcome: counts
    add_job(setup, "doing", status="failed", outcome="error", error="Invalid handoff: missing")  # irrecoverable
    add_job(setup, "doing", status="cancelled")
    doing = metrics(client)["doing"]
    assert doing["executions"] == 4
    assert doing["failures"] == 2
    assert doing["failures_per_100"] == 50.0
    assert doing["unrecoverable"] == 1


def test_review_error_verdict_is_not_a_failure(client: TestClient, setup: dict[str, Any]) -> None:
    add_job(setup, "review", status="success", outcome="error")
    review = metrics(client)["review"]
    assert (review["executions"], review["failures"]) == (1, 0)


def test_play_and_open_jobs_are_not_executions(client: TestClient, setup: dict[str, Any]) -> None:
    add_job(setup, "doing", isolated=True)
    add_job(setup, "doing", status="running")
    add_job(setup, "doing", status="cancelled")
    assert metrics(client) == {}


def test_retry_and_column_return_are_rework(client: TestClient, setup: dict[str, Any]) -> None:
    t = DAY
    add_job(setup, "doing", at=t)
    add_job(setup, "review", at=t + timedelta(hours=1))
    add_job(setup, "doing", at=t + timedelta(hours=2))  # sent back from review
    add_job(setup, "doing", at=t + timedelta(hours=3), retry=True)  # retry, same column: counted once
    result = metrics(client)
    assert result["doing"]["executions"] == 3  # the retry's origin ran before the period
    assert result["doing"]["rework"] == 2
    assert result["doing"]["rework_per_card"] == 2.0


def test_column_return_sees_the_execution_before_the_period(client: TestClient, setup: dict[str, Any]) -> None:
    add_job(setup, "review", at=datetime(2026, 11, 20, tzinfo=UTC))
    add_job(setup, "doing", at=DAY)
    assert metrics(client)["doing"]["rework"] == 1


def test_aggregations(client: TestClient, setup: dict[str, Any]) -> None:
    for chars in (100, 200, 300, 400, 1000):
        add_job(setup, "review", chars=chars, card=1)
    add_job(
        setup, "review", warnings=[{"code": "handoff_refs_discarded", "reason": "too_many"}, {"code": "handoff_retried"},
                                   {"code": "handoff_refs_discarded"}],
    )
    project, board, card = setup["project"], setup["board"], setup["cards"][0]

    async def work(session: AsyncSession) -> None:
        for version, (status, refs) in enumerate(
            [("accepted", {"files": [{"path": "a.py", "access": "read"}]}), ("discarded", None)], start=1
        ):
            session.add(
                CardHandoff(
                    project_id=uuid.UUID(project["id"]), card_id=uuid.UUID(card["id"]), board_id=uuid.UUID(board["id"]),
                    column_key="review", version=version, seq=version, content={}, origin=HandoffOrigin.HUMAN, refs=refs,
                    agent_refs_status=status, created_at=DAY,
                )
            )

    run_db(work)
    review = metrics(client)["review"]
    assert review["consumed_chars"] == {"samples": 5, "median": 300, "p90": 1000, "max": 1000}
    assert review["discards_by_reason"] == [{"reason": "too_many", "count": 1}, {"reason": "unknown", "count": 1}]
    assert review["retries"] == 1
    assert (review["versions"], review["accepted_pct"], review["files_read_pct"]) == (2, 50.0, 50.0)
    assert review["versions_by_agent"] == [{"agent_id": None, "agent_name": None, "versions": 2}]


def test_local_days_follow_tz(client: TestClient, setup: dict[str, Any]) -> None:
    add_job(setup, "doing", at=datetime(2026, 12, 3, 2, tzinfo=UTC))  # Dec 2 at 23:00 in São Paulo
    one_day = {"from": "2026-12-02", "to": "2026-12-02"}
    assert metrics(client, **one_day, tz="America/Sao_Paulo")["doing"]["executions"] == 1
    assert "doing" not in metrics(client, **one_day, tz="UTC")


def test_filters_and_validation(client: TestClient, setup: dict[str, Any]) -> None:
    add_job(setup, "doing")
    assert metrics(client, project_id=str(uuid.uuid4())) == {}
    assert metrics(client, board_id=setup["board"]["id"])["doing"]["executions"] == 1
    assert client.get(URL, params={**PERIOD, "tz": "Nope/Zone"}).status_code == 422
    assert client.get(URL, params={**PERIOD, "from": "2026-12-30"}).status_code == 422


def add_handoff(s: dict[str, Any], column: str, version: int, *, run_id: uuid.UUID | None = None, board: str | None = None,
                project: str | None = None, card: int = 0) -> None:
    async def work(session: AsyncSession) -> None:
        session.add(
            CardHandoff(
                project_id=uuid.UUID(project or s["project"]["id"]), card_id=uuid.UUID(s["cards"][card]["id"]),
                board_id=uuid.UUID(board or s["board"]["id"]), column_key=column, version=version, seq=version, content={},
                origin=HandoffOrigin.HUMAN, agent_run_id=run_id, created_at=DAY,
            )
        )

    run_db(work)


def run_id_of(s: dict[str, Any], column: str) -> uuid.UUID:
    async def work(session: AsyncSession) -> uuid.UUID:
        stmt = select(AgentRun.id).where(AgentRun.target == column, AgentRun.card_id == uuid.UUID(s["cards"][0]["id"]))
        return (await session.scalars(stmt)).one()

    return run_db(work)


def test_versions_by_agent_join_the_run_agent(client: TestClient, setup: dict[str, Any]) -> None:
    add_job(setup, "doing")
    run = run_id_of(setup, "doing")
    add_handoff(setup, "doing", 1, run_id=run)
    add_handoff(setup, "doing", 2, run_id=run)
    add_handoff(setup, "doing", 3)  # saved by a human: no run, no agent
    by_agent = {a["agent_id"]: a for a in metrics(client)["doing"]["versions_by_agent"]}
    assert by_agent[setup["agent"]["id"]] == {"agent_id": setup["agent"]["id"], "agent_name": "Coder", "versions": 2}
    assert by_agent[None]["versions"] == 1


def test_project_filter_keeps_its_own_runs_and_versions(client: TestClient, setup: dict[str, Any]) -> None:
    add_job(setup, "doing")
    add_handoff(setup, "doing", 1)
    doing = metrics(client, project_id=setup["project"]["id"])["doing"]
    assert (doing["executions"], doing["versions"]) == (1, 1)


def test_removed_column_falls_back_to_its_key(client: TestClient, setup: dict[str, Any]) -> None:
    add_job(setup, "ghost")
    add_job(setup, "doing")
    result = metrics(client)
    assert result["ghost"]["column_name"] == "ghost"
    assert result["doing"]["column_name"] != "doing"


def test_several_boards_are_separate_rows(client: TestClient, setup: dict[str, Any]) -> None:
    other = client.post(f"/api/v1/projects/{setup['project']['id']}/boards", json={"name": "Spec", "prefix": "SPEC"}).json()
    add_job(setup, "doing")
    add_job({**setup, "board": other}, "doing")
    response = client.get(URL, params=PERIOD).json()["columns"]
    assert sorted(c["board_id"] for c in response) == sorted([setup["board"]["id"], other["id"]])
    assert [c["executions"] for c in response] == [1, 1]
    assert metrics(client, board_id=other["id"])["doing"]["board_id"] == other["id"]


def test_job_with_only_skipped_runs_is_an_execution(client: TestClient, setup: dict[str, Any]) -> None:
    add_job(setup, "doing", status="skipped")
    doing = metrics(client)["doing"]
    assert (doing["executions"], doing["failures"]) == (1, 0)


def test_many_cards_do_not_overflow_the_bound_parameters(client: TestClient, setup: dict[str, Any]) -> None:
    """33k cards with runs in the period: a materialized IN list would pass SQLite's 32766-variable limit."""
    project, board = uuid.UUID(setup["project"]["id"]), uuid.UUID(setup["board"]["id"])

    async def work(session: AsyncSession) -> None:
        await session.execute(
            insert(AgentRun),
            [
                {
                    "project_id": project, "job_id": uuid.uuid4(), "card_id": uuid.uuid4(), "board_id": board,
                    "scope": PipelineScope.COLUMN, "target": "doing", "step_index": 0, "status": AgentRunStatus.SUCCESS,
                    "created_at": DAY,
                }
                for _ in range(33_000)
            ],
        )

    run_db(work)
    assert metrics(client)["doing"]["executions"] == 33_000


def test_step_metrics_group_by_column_and_step_across_agent_copies(client: TestClient, setup: dict[str, Any]) -> None:
    """Copies of an agent share the same (board, column, step_index) bucket and are listed separately inside it."""
    copy = make_agent(client, setup["project"]["id"], name="Coder Copy")
    hid = str(uuid.uuid4())

    async def work(session: AsyncSession) -> None:
        # Pre-rollout run (no AgentRunContext) using consumed_handoff_chars.
        pre_run = AgentRun(
            project_id=uuid.UUID(setup["project"]["id"]),
            job_id=uuid.uuid4(),
            card_id=uuid.UUID(setup["cards"][0]["id"]),
            board_id=uuid.UUID(setup["board"]["id"]),
            scope=PipelineScope.COLUMN,
            target="doing",
            step_index=0,
            agent_id=uuid.UUID(setup["agent"]["id"]),
            agent_snapshot={"name": "Coder", "version": 1},
            status=AgentRunStatus.SUCCESS,
            consumed_handoff_chars=500,
            warnings=[{"code": "handoff_normalized", "detail": "recovered"}],
            created_at=DAY,
        )
        # Post-rollout run (with AgentRunContext) from the copied agent at the same column and step_index.
        post_run = AgentRun(
            project_id=uuid.UUID(setup["project"]["id"]),
            job_id=uuid.uuid4(),
            card_id=uuid.UUID(setup["cards"][1]["id"]),
            board_id=uuid.UUID(setup["board"]["id"]),
            scope=PipelineScope.COLUMN,
            target="doing",
            step_index=0,
            agent_id=uuid.UUID(copy["id"]),
            agent_snapshot={"name": "Coder Copy", "version": 2},
            status=AgentRunStatus.FAILED,
            error="Invalid handoff: missing summary",
            consumed_handoff_chars=999,  # ignored in post-rollout series because AgentRunContext exists
            warnings=[{"code": "handoff_extra_truncated", "detail": "cut"}],
            created_at=DAY + timedelta(hours=1),
        )
        session.add_all([pre_run, post_run])
        await session.flush()
        session.add(
            AgentRunContext(
                agent_run_id=post_run.id,
                sources=[{"handoff_id": hid, "agent_name": "Planner", "agent_version": 3, "seq": 1, "column_key": "todo"}],
                fields={"received": ["summary"], "missing": ["risks"], "truncated": ["context_truncated"]},
                chars=220,
                warnings=[
                    {"code": "context_section_missing", "section": "risks"},
                    {"code": "context_truncated", "detail": "over cap"},
                ],
            )
        )

    run_db(work)

    payload = client.get(URL, params=PERIOD).json()
    [step] = payload["steps"]
    assert (step["column_key"], step["step_index"], step["executions"]) == ("doing", 0, 2)
    assert step["pre_rollout_chars"] == {"samples": 1, "median": 500, "p90": 500, "max": 500}
    assert step["post_rollout_chars"] == {"samples": 1, "median": 220, "p90": 220, "max": 220}
    assert step["missing_input_warnings"] == 1
    assert step["extras_truncated"] == 2
    assert step["handoff_invalid"] == 1
    assert step["handoff_recoveries"] == 1
    assert {(a["agent_name"], a["agent_version"], a["runs"]) for a in step["agents"]} == {
        ("Coder", 1, 1),
        ("Coder Copy", 2, 1),
    }
    assert step["consumed_versions"] == [
        {"handoff_id": hid, "agent_name": "Planner", "agent_version": 3, "seq": 1, "column_key": "todo", "count": 1}
    ]
    [col] = payload["columns"]
    assert col["pre_rollout_chars"] == {"samples": 1, "median": 500, "p90": 500, "max": 500}
    assert col["post_rollout_chars"] == {"samples": 1, "median": 220, "p90": 220, "max": 220}
    assert (col["missing_input_warnings"], col["extras_truncated"], col["handoff_invalid"], col["handoff_recoveries"]) == (
        1, 2, 1, 1
    )


def test_step_metrics_count_failures_per_unique_job(client: TestClient, setup: dict[str, Any]) -> None:
    """Multiple failed runs within the same job/step count as a single failed execution (R1)."""
    job_id = uuid.uuid4()

    async def work(session: AsyncSession) -> None:
        for offset in (0, 1):
            session.add(
                AgentRun(
                    project_id=uuid.UUID(setup["project"]["id"]),
                    job_id=job_id,
                    card_id=uuid.UUID(setup["cards"][0]["id"]),
                    board_id=uuid.UUID(setup["board"]["id"]),
                    scope=PipelineScope.COLUMN,
                    target="doing",
                    step_index=0,
                    agent_id=uuid.UUID(setup["agent"]["id"]),
                    agent_snapshot={"name": "Coder", "version": 1},
                    status=AgentRunStatus.FAILED,
                    outcome=None,
                    error="crash",
                    created_at=DAY + timedelta(minutes=offset),
                )
            )

    run_db(work)

    payload = client.get(URL, params=PERIOD).json()
    [step] = payload["steps"]
    [col] = payload["columns"]
    assert (step["executions"], step["failures"], step["failures_per_100"]) == (1, 1, 100.0)
    assert (col["executions"], col["failures"], col["failures_per_100"]) == (1, 1, 100.0)

