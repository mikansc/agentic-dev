"""Relatório do primeiro turno (épico 1cc2aba3, D1): cálculo, filtros, datas e CLI de `app.scripts.first_turn_report`."""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AgentRun, PipelineScope, TaskCard, UsageRecord, UsageRecordStep
from app.models.enums import AgentRunOutcome, AgentRunStatus, UsageSource, UsageState
from app.scripts import first_turn_report as report
from tests.conftest import default_board, make_project, run_db

SP = report.parse_tz("America/Sao_Paulo")


@dataclass
class Seed:
    project_id: uuid.UUID
    board_id: uuid.UUID
    repository_id: uuid.UUID
    card_id: uuid.UUID


def seed_project(client: TestClient, name: str = "Proj") -> Seed:
    project = make_project(client, name=name)
    board = default_board(client, project["id"])

    async def make_card(session: AsyncSession) -> uuid.UUID:
        card = TaskCard(
            project_id=uuid.UUID(project["id"]),
            board_id=uuid.UUID(board["id"]),
            repository_id=uuid.UUID(project["repositories"][0]["id"]),
            number=1,
            column="doing",
            position=0,
            title="T",
        )
        session.add(card)
        await session.flush()
        return card.id

    return Seed(
        uuid.UUID(project["id"]),
        uuid.UUID(board["id"]),
        uuid.UUID(project["repositories"][0]["id"]),
        run_db(make_card),
    )


def add_call(
    seed: Seed,
    *,
    agent: str = "Dev",
    version: int | None = 1,
    when: datetime,
    first: tuple[int, int, int] | None = (10, 100, 5000),
    snapshot: dict[str, Any] | None = None,
    fallback_info: dict[str, Any] | None = None,
    attempt: int = 1,
    status: AgentRunStatus = AgentRunStatus.SUCCESS,
    outcome: AgentRunOutcome | None = AgentRunOutcome.SUCCESS,
    cost: str | None = "0.50",
    retry_of: uuid.UUID | None = None,
    target: str = "doing",
    scope: PipelineScope = PipelineScope.COLUMN,
    with_run: bool = True,
    job_id: uuid.UUID | None = None,
    card_id: uuid.UUID | None = None,
    source: UsageSource = UsageSource.CARD,
) -> uuid.UUID:
    """Grava uma execução (AgentRun + UsageRecord + passo 1) e devolve o id do run."""

    async def work(session: AsyncSession) -> uuid.UUID:
        run = AgentRun(
            project_id=seed.project_id,
            job_id=job_id or uuid.uuid4(),
            card_id=card_id or seed.card_id,
            board_id=seed.board_id,
            scope=scope,
            target=target,
            step_index=0,
            agent_snapshot=snapshot if snapshot is not None else {"name": agent, "harness": "claude"},
            fallback_info=fallback_info,
            status=status,
            outcome=outcome,
        )
        session.add(run)
        await session.flush()
        record = UsageRecord(
            agent_run_id=run.id if with_run else None,
            attempt_index=attempt,
            project_id=seed.project_id,
            source=source,
            agent_name=agent,
            agent_version=version,
            run_status=status.value,
            occurred_at=when,
            state=UsageState.COMPLETE if cost is not None else UsageState.PARTIAL,
            cost_usd=Decimal(cost) if cost is not None else None,
            retry_of_run_id=retry_of,
        )
        session.add(record)
        await session.flush()
        if first is not None:
            session.add(
                UsageRecordStep(
                    usage_record_id=record.id,
                    position=1,
                    input_tokens=first[0],
                    cache_read_tokens=first[1],
                    cache_write_tokens=first[2],
                )
            )
            session.add(UsageRecordStep(usage_record_id=record.id, position=2, cache_write_tokens=999_999))
        return run.id

    return run_db(work)


def make_report(options: report.Options | None = None, project: uuid.UUID | None = None) -> str:
    async def work(session: AsyncSession) -> str:
        if project is None:
            return await report.build_report(session, options or report.Options())
        loaded = await report.load_calls(session, project)
        return report.render_report(loaded, options or report.Options())

    return run_db(work)


def d(day: int, hour: int = 12) -> datetime:
    return datetime(2026, 12, day, hour, tzinfo=UTC)


def row_of(text: str, *needles: str) -> str:
    return next(line for line in text.splitlines() if all(n in line for n in needles))


def test_median_cache_write_uses_position_one_only(client: TestClient) -> None:
    seed = seed_project(client)
    for write in (1000, 3000, 9000):
        add_call(seed, when=d(5), first=(1, 2, write))
    text = make_report()
    # Mediana de 1000/3000/9000, sem o passo 2 (999.999) e com separador de milhar.
    assert "| tudo | Dev | v1 | 3 | 3.000 |" in text


def test_groups_by_period_agent_and_version_with_local_days(client: TestClient) -> None:
    seed = seed_project(client)
    # 2026-12-10 02:00Z é 23:00 de 09/12 em São Paulo (UTC-3): cai no período "a", não no "b".
    add_call(seed, when=datetime(2026, 12, 10, 2, tzinfo=UTC), first=(0, 0, 100))
    add_call(seed, when=d(10, 15), first=(0, 0, 400))
    add_call(seed, when=d(10, 16), first=(0, 0, 600), version=2)
    add_call(seed, when=d(10, 17), first=(0, 0, 50), agent="Other")
    options = report.Options(
        periods=[report.parse_period("a=2026-12-01:2026-12-09", SP), report.parse_period("b=2026-12-10:2026-12-10", SP)]
    )
    text = make_report(options)
    assert "| a | Dev | v1 | 1 | 100 |" in text
    assert "| b | Dev | v1 | 1 | 400 |" in text
    assert "| b | Dev | v2 | 1 | 600 |" in text
    assert "| b | Other | v1 | 1 | 50 |" in text


def test_only_column_steps_of_the_claude_harness_count(client: TestClient) -> None:
    seed = seed_project(client)
    add_call(seed, when=d(5), first=(0, 0, 1000))
    add_call(seed, when=d(5), first=(0, 0, 7), snapshot={"harness": "agy"})
    add_call(seed, when=d(5), first=(0, 0, 8), scope=PipelineScope.DISCOVER, target="discover")
    add_call(seed, when=d(5), first=(0, 0, 9), with_run=False)
    add_call(seed, when=d(5), first=(0, 0, 10), source=UsageSource.EPIC)
    # Sem `harness` no snapshot conta como claude; a tentativa 2 usa o harness do fallback.
    add_call(seed, when=d(5), first=(0, 0, 3000), snapshot={})
    add_call(seed, when=d(5), first=(0, 0, 11), attempt=2, fallback_info={"harness": "agy"})
    add_call(seed, when=d(5), first=(0, 0, 5000), attempt=2, fallback_info={"harness": "claude"})
    add_call(seed, when=d(5), first=(0, 0, 12), attempt=2, fallback_info=None)
    text = make_report()
    assert "| tudo | Dev | v1 | 3 | 3.000 |" in text  # 1000, 3000, 5000
    assert "| harness diferente de claude | 3 |" in text
    assert "| execução fora de coluna | 1 |" in text
    assert "| sem execução (agent_run apagado) | 1 |" in text


def test_calls_without_steps_are_counted_and_left_out_of_the_median(client: TestClient) -> None:
    seed = seed_project(client)
    add_call(seed, when=d(5), first=(0, 0, 400))
    add_call(seed, when=d(5), first=None)
    text = make_report()
    assert "| tudo | Dev | v1 | 1 | 400 |" in text
    assert "| sem passos (fora das medianas) | 1 |" in text
    # A chamada sem passos ainda conta como execução.
    assert "| tudo | Dev | v1 | 2 | 2 | 0 |" in text


def test_runs_retries_and_mean_cost(client: TestClient) -> None:
    seed = seed_project(client)
    first = add_call(seed, when=d(5), cost="1.00")
    add_call(seed, when=d(5), cost="3.00", retry_of=first)
    add_call(seed, when=d(5), cost=None, status=AgentRunStatus.FAILED, outcome=AgentRunOutcome.ERROR)
    add_call(seed, when=d(5), cost="2.00", outcome=AgentRunOutcome.ERROR)  # status success, mas outcome de erro
    text = make_report()
    # 4 chamadas, 2 concluídas sem erro, 1 tentativa extra, custo médio de 1+3+2.
    assert "| tudo | Dev | v1 | 4 | 2 | 1 | US$ 2.0000 |" in text


def test_first_turn_per_agent_sums_the_three_token_kinds(client: TestClient) -> None:
    seed = seed_project(client)
    add_call(seed, when=d(5), first=(10, 100, 1000))
    add_call(seed, when=d(5), first=(30, 300, 3000))
    text = make_report()
    assert "| Dev | 2 | 2.220 | 20 | 200 | 2.000 |" in text


def test_agent_filter_limits_every_section(client: TestClient) -> None:
    seed = seed_project(client)
    add_call(seed, when=d(5), agent="Dev")
    add_call(seed, when=d(5), agent="Other")
    text = make_report(report.Options(agents=["Other"]))
    assert "Other" in text and "| Dev |" not in text


def test_period_without_matching_calls_says_so(client: TestClient) -> None:
    seed = seed_project(client)
    add_call(seed, when=d(5))
    text = make_report(report.Options(periods=[report.parse_period("x=2026-01-01:2026-01-02", SP)]))
    assert "_Sem dados._" in text


@pytest.mark.parametrize(
    "value",
    ["semrotulo", "a=2026-13-01:2026-13-02", "a=2026-12-10:2026-12-01", "a=9999-12-01:9999-12-31", "=2026-12-01:2026-12-02"],
)
def test_invalid_or_extreme_periods_are_report_errors(value: str) -> None:
    with pytest.raises(report.ReportError):
        report.parse_period(value, SP)


def test_cli_rejects_bad_arguments_with_exit_code_2_and_no_traceback(capsys: pytest.CaptureFixture[str]) -> None:
    assert report.main(["--period", "a=9999-12-01:9999-12-31"]) == 2
    assert report.main(["--tz", "Nowhere/Land"]) == 2
    err = capsys.readouterr().err
    assert "Traceback" not in err and "first_turn_report:" in err


def test_cli_prints_the_report_without_the_database_url(
    client: TestClient, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    seed = seed_project(client)
    add_call(seed, when=d(5))
    # O engine de teste já está configurado: o CLI só não pode reconfigurá-lo nem imprimir a URL.
    monkeypatch.setattr(report.db, "configure", lambda url: None)
    monkeypatch.setattr(report.db, "dispose", _async_noop)
    assert report.main([]) == 0
    out = capsys.readouterr().out
    assert "# Relatório do primeiro turno" in out
    assert "sqlite" not in out and "://" not in out


async def _async_noop() -> None:
    return None
