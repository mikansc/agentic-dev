"""Relatório do primeiro turno (épico 1cc2aba3, D1): cálculo, filtros, datas e CLI de `app.scripts.first_turn_report`."""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Agent, AgentRun, PipelineScope, TaskCard, UsageRecord, UsageRecordPromptParts, UsageRecordStep
from app.models.enums import AgentRunOutcome, AgentRunStatus, UsageSource, UsageState
from app.scripts import first_turn_report as report
from tests.conftest import default_board, make_agent, make_project, run_db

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
    assert "| tudo | Dev | 2 | 2.220 | 20 | 200 | 2.000 |" in text


def test_first_turn_is_separated_by_period(client: TestClient) -> None:
    seed = seed_project(client)
    add_call(seed, when=d(5), first=(0, 0, 1000))
    add_call(seed, when=d(20), first=(0, 0, 3000))
    options = report.Options(
        periods=[report.parse_period("a=2026-12-01:2026-12-10", SP), report.parse_period("b=2026-12-11:2026-12-30", SP)]
    )
    section = make_report(options).split("## Primeiro turno por agente")[1]
    assert "| a | Dev | 1 | 1.000 | 0 | 0 | 1.000 |" in section
    assert "| b | Dev | 1 | 3.000 | 0 | 0 | 3.000 |" in section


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


# ---------- Review e comparação original × cópia ----------


def test_review_outcomes_are_listed_for_cards_where_the_agent_ran(client: TestClient) -> None:
    seed = seed_project(client)
    add_call(seed, agent="Dev", when=d(5))
    job = uuid.uuid4()
    add_call(seed, agent="Reviewer", when=d(6), target="review", job_id=job, outcome=AgentRunOutcome.SUCCESS)
    # Segundo passo do mesmo job com erro: o job inteiro conta como erro.
    add_call(seed, agent="Reviewer", when=d(6), target="review", job_id=job, outcome=AgentRunOutcome.ERROR)
    add_call(seed, agent="Reviewer", when=d(7), target="review", outcome=AgentRunOutcome.SUCCESS)
    add_call(seed, agent="Reviewer", when=d(7), target="review", outcome=None, status=AgentRunStatus.CANCELLED)
    other = seed_project(client, "Outro")
    add_call(other, agent="Reviewer", when=d(7), target="doing")  # coluna diferente não conta
    text = make_report(report.Options(agents=["Dev"]))
    # O Dev rodou em 1 card; os jobs de Review desse card: 1 com erro, 1 success, 1 sem outcome.
    line = row_of(text, "| Dev | 1 | 1 | 3 |")
    assert "| 1 | 1 | 1 |" in line


def test_review_section_ignores_jobs_of_cards_the_agent_never_ran_in(client: TestClient) -> None:
    seed = seed_project(client)
    other_card = run_db(_second_card(seed))
    add_call(seed, agent="Dev", when=d(5))
    add_call(seed, agent="Reviewer", when=d(6), target="review", card_id=other_card, outcome=AgentRunOutcome.ERROR)
    text = make_report(report.Options(agents=["Dev"]))
    section = text.split("## Review nos cards do agente")[1].split("\n## ")[0]
    assert "_Sem dados._" in section and "Dev" not in section


def _second_card(seed: Seed):  # noqa: ANN202 - helper local do teste
    async def work(session: AsyncSession) -> uuid.UUID:
        card = TaskCard(
            project_id=seed.project_id,
            board_id=seed.board_id,
            repository_id=seed.repository_id,
            number=2,
            column="review",
            position=1,
            title="T2",
        )
        session.add(card)
        await session.flush()
        return card.id

    return work


def test_comparison_uses_the_window_before_the_switch_with_the_same_volume(client: TestClient) -> None:
    seed = seed_project(client)
    # Original: 3 execuções antigas (fora da janela) e 2 imediatamente antes da troca.
    for day, write in ((1, 90000), (2, 90000), (3, 90000), (8, 4000), (9, 6000)):
        add_call(seed, agent="Orig", when=d(day), first=(0, 0, write))
    for day, write in ((10, 1000), (11, 3000)):
        add_call(seed, agent="Copy", when=d(day), first=(0, 0, write))
    text = make_report(report.Options(original="Orig", copy="Copy", project=str(seed.project_id)))
    section = text.split("## Comparação original × cópia")[1]
    assert "as 2 últimas execuções do original" in section
    assert "antes da troca, no mesmo projeto." in section
    assert "Troca em 2026-12-10 09:00 (America/Sao_Paulo)." in section
    assert "| original `Orig` | 2 | 2026-12-08…2026-12-09 | 5.000 | 0 | 0 | 5.000 |" in section
    assert "| cópia `Copy` | 2 | 2026-12-10…2026-12-11 | 2.000 | 0 | 0 | 2.000 |" in section
    assert "| queda (original → cópia) |  |  | 60.0% | — | — | 60.0% |" in section


def test_comparison_of_a_global_original_uses_other_projects(client: TestClient) -> None:
    seed = seed_project(client, "A")
    other = seed_project(client, "B")
    from app.models import Agent

    async def make_global(session: AsyncSession) -> None:
        session.add(Agent(project_id=None, name="Orig", prompt="p"))

    run_db(make_global)
    add_call(other, agent="Orig", when=d(1), first=(0, 0, 8000))
    add_call(seed, agent="Orig", when=d(2), first=(0, 0, 70000))  # mesmo projeto da cópia: fora da referência
    add_call(seed, agent="Copy", when=d(5), first=(0, 0, 2000))
    text = make_report(report.Options(original="Orig", copy="Copy", project=str(seed.project_id)))
    section = text.split("## Comparação original × cópia")[1]
    assert "outros projetos" in section
    assert "| original `Orig` | 1 | 2026-12-01…2026-12-01 | 8.000 |" in section


def test_comparison_switch_at_and_reference_runs_override_the_defaults(client: TestClient) -> None:
    seed = seed_project(client)
    for day, write in ((1, 100), (2, 200), (3, 300), (6, 5000)):
        add_call(seed, agent="Orig", when=d(day), first=(0, 0, write))
    add_call(seed, agent="Copy", when=d(4), first=(0, 0, 10))  # antes da troca informada: não é da cópia "depois"
    add_call(seed, agent="Copy", when=d(7), first=(0, 0, 20))
    options = report.Options(
        original="Orig",
        copy="Copy",
        project=str(seed.project_id),
        switch_at=report.parse_switch("2026-12-05", SP),
        reference_runs=3,
    )
    section = make_report(options).split("## Comparação original × cópia")[1]
    assert "as 3 últimas execuções" in section
    assert "| original `Orig` | 3 | 2026-12-02…2026-12-06 | 1.833" not in section  # 2026-12-06 é depois da troca
    assert "| original `Orig` | 3 | 2026-12-01…2026-12-03 | 200 |" in section
    assert "| cópia `Copy` | 1 | 2026-12-07…2026-12-07 | 20 |" in section


def test_comparison_drop_is_negative_when_the_copy_grew(client: TestClient) -> None:
    seed = seed_project(client)
    add_call(seed, agent="Orig", when=d(1), first=(0, 0, 1000))
    add_call(seed, agent="Copy", when=d(5), first=(0, 0, 1500))
    section = make_report(report.Options(original="Orig", copy="Copy", project=str(seed.project_id))).split(
        "## Comparação original × cópia"
    )[1]
    assert "| queda (original → cópia) |  |  | -50.0% | — | — | -50.0% |" in section


def test_validation_signals_flag_worsening_and_the_minimum(client: TestClient) -> None:
    seed = seed_project(client)
    for day in (1, 2):
        add_call(seed, agent="Orig", when=d(day), cost="1.00")
    # Cópia: 1 reprovação (success com outcome error) e 1 falha técnica; sem posição 1 também conta nos sinais.
    add_call(seed, agent="Copy", when=d(5), cost="0.50")
    add_call(seed, agent="Copy", when=d(6), outcome=AgentRunOutcome.ERROR)
    add_call(seed, agent="Copy", when=d(7), status=AgentRunStatus.FAILED, outcome=None, first=None)
    section = make_report(report.Options(original="Orig", copy="Copy", project=str(seed.project_id))).split(
        "### Sinais da validação"
    )[1]
    assert "| original `Orig` | 2 | 100% | 0% | US$ 1.0000 | 0% | 0% |" in section
    assert "| cópia `Copy` | 3 | 33% | 0% | US$ 0.5000 | 33% | 33% |" in section
    assert "validação incompleta: 3 de 20 execuções e 2 de 14 dias" in section
    for flag in ("menos concluídas sem erro", "mais falhas técnicas", "maior taxa de reprovação"):
        assert flag in section
    assert "devolver a coluna ao original" in section


def test_validation_without_original_calls_in_the_window_is_not_reported_as_no_worsening(client: TestClient) -> None:
    seed = seed_project(client)
    add_call(seed, agent="Copy", when=d(5), cost="0.50")
    options = report.Options(
        original="Orig",
        copy="Copy",
        project=str(seed.project_id),
        switch_at=report.parse_switch("2026-12-04", SP),
        reference_runs=1,
    )
    section = make_report(options).split("### Sinais da validação")[1]
    assert "**Piora:** nenhuma" not in section
    assert "sem base de comparação" in section


def test_validation_minimum_is_reached_with_20_runs_and_14_days(client: TestClient) -> None:
    seed = seed_project(client)
    add_call(seed, agent="Orig", when=d(1))
    for i in range(20):
        add_call(seed, agent="Copy", when=d(5 + i // 2, 12 + i % 2))
    section = make_report(report.Options(original="Orig", copy="Copy", project=str(seed.project_id))).split(
        "### Sinais da validação"
    )[1]
    assert "mínimo atingido (20 execuções, 9 dias)" not in section  # 9 dias < 14
    assert "validação incompleta: 20 de 20 execuções e 9 de 14 dias" in section
    add_call(seed, agent="Copy", when=d(25))
    section = make_report(report.Options(original="Orig", copy="Copy", project=str(seed.project_id))).split(
        "### Sinais da validação"
    )[1]
    assert "**Mínimo:** mínimo atingido (21 execuções, 20 dias)" in section
    assert "**Piora:** nenhuma" in section


def test_comparison_errors_are_report_errors(client: TestClient) -> None:
    seed = seed_project(client)
    with pytest.raises(report.ReportError, match="exige"):
        make_report(report.Options(original="Orig", copy="Copy"))
    with pytest.raises(report.ReportError, match="não tem execuções"):
        make_report(report.Options(original="Orig", copy="Copy", project=str(seed.project_id)))
    assert report.main(["--original", "A", "--copy", "B"]) == 2
    assert report.main(["--original", "A", "--copy", "B", "--project", "P", "--switch-at", "abc"]) == 2
    assert report.main(["--reference-runs", "0"]) == 2


_SUMMARY_0063 = {
    "rollout": "0063",
    "version": 4,
    "window": {"days": 90, "from": "2026-09-26T00:00:00+00:00", "to": "2026-12-25T00:00:00+00:00"},
    "previous_skills": [],
    "filled": {"actions": ["get_card"], "skills": []},
    "removed_forbidden": [],
    "no_history": False,
}


def _roll_out(agent_id: str, version: int, **summary: Any) -> None:
    async def work(session: AsyncSession) -> None:
        agent = await session.get(Agent, uuid.UUID(agent_id))
        assert agent is not None
        agent.version = version
        agent.rollout_summary = {
            "rollout": "0063",
            "version": version,
            "window": {"days": 90, "from": "2026-09-26T00:00:00+00:00", "to": "2026-12-25T00:00:00+00:00"},
            "previous_skills": [],
            "filled": {"actions": [], "skills": []},
            "removed_forbidden": [],
            "no_history": False,
            **summary,
        }

    run_db(work)


def test_rollout_section_lists_the_summary_of_every_agent(client: TestClient) -> None:
    seed = seed_project(client)
    used = make_agent(client, str(seed.project_id), name="Used")
    empty = make_agent(client, str(seed.project_id), name="Empty")
    make_agent(client, str(seed.project_id), name="Untouched")
    _roll_out(
        used["id"],
        4,
        previous_skills=["old"],
        filled={"actions": ["get_card", "move_card"], "skills": ["s-a"]},
        removed_forbidden=["delete_card"],
    )
    _roll_out(empty["id"], 2, no_history=True)

    text = make_report()
    used_row = row_of(text, "| Used |")
    assert "| v4 | v4 | com histórico | `old` | `get_card`, `move_card` | `s-a` | `delete_card` | 2026-09-26…2026-12-25 (90 dias) |" in used_row
    assert "sem histórico" in row_of(text, "| Empty |")
    assert "| Untouched |" not in text.split("## Sinais de piora")[0]


def test_rollout_section_reads_the_0063_summary_kept_by_the_manifest_rollout(client: TestClient) -> None:
    seed = seed_project(client)
    wrapped = make_agent(client, str(seed.project_id), name="Wrapped")
    bare = make_agent(client, str(seed.project_id), name="Bare")

    async def work(session: AsyncSession) -> None:
        for agent_id, previous in ((wrapped["id"], _SUMMARY_0063), (bare["id"], None)):
            agent = await session.get(Agent, uuid.UUID(agent_id))
            assert agent is not None
            agent.version = 5
            agent.rollout_summary = {"rollout": "0068", "version": 5, "kind": "converted", "previous_summary": previous}

    run_db(work)

    section = make_report().split("## Sinais de piora")[0]
    assert "| Wrapped |" in section
    assert "`get_card`" in row_of(section, "| Wrapped |")
    assert "| Bare |" not in section


def test_rollout_signals_flag_the_worsening_between_before_and_the_rollout_version(client: TestClient) -> None:
    seed = seed_project(client)
    worse = make_agent(client, str(seed.project_id), name="Worse")
    steady = make_agent(client, str(seed.project_id), name="Steady")
    for agent, after_status, after_outcome in (
        ("Worse", AgentRunStatus.FAILED, AgentRunOutcome.ERROR),
        ("Steady", AgentRunStatus.SUCCESS, AgentRunOutcome.SUCCESS),
    ):
        add_call(seed, agent=agent, version=1, when=d(5), first=(1, 1, 100))
        add_call(seed, agent=agent, version=2, when=d(6), first=(1, 1, 100), status=after_status, outcome=after_outcome)
    _roll_out(worse["id"], 2)
    _roll_out(steady["id"], 2)

    text = make_report().split("## Sinais de piora")[1]
    assert "menos concluídas sem erro" in row_of(text, "| Worse | virada |")
    assert row_of(text, "| Worse | antes | v1 |").endswith("| — |")
    assert row_of(text, "| Steady | virada | v2 |").endswith("| — |")


def test_rollout_signals_without_calls_on_the_rollout_version_do_not_flag(client: TestClient) -> None:
    seed = seed_project(client)
    agent = make_agent(client, str(seed.project_id), name="Fresh")
    add_call(seed, agent="Fresh", version=1, when=d(5))
    _roll_out(agent["id"], 2)

    text = make_report().split("## Sinais de piora")[1]
    virada = row_of(text, "| Fresh | virada |")
    assert "| 0 |" in virada and virada.endswith("| — |")


def test_report_registers_the_prompt_order_and_what_could_not_be_moved() -> None:
    """Etapa 3 de D14: a seção da ordem do texto vem em todo relatório, antes dos registros deixados de fora."""
    text = make_report()
    section = text.split("## Ordem do texto do agente de card")[1].split("## Registros fora do relatório")[0]
    for needle in ("Parte fixa", "Parte variável", "cwd", "data", "git status", "--period etapa2", "--period etapa3", "Plano B"):
        assert needle in section


def test_report_summarizes_prompt_parts_schemes_1_and_2_separately(client: TestClient) -> None:
    seed = seed_project(client)
    run_1 = add_call(seed, agent="Dev", version=1, when=d(5), first=(10, 20, 300))
    run_2 = add_call(seed, agent="Dev", version=2, when=d(6), first=(10, 20, 150))

    async def attach(session: AsyncSession) -> None:
        from sqlalchemy import select

        rec1 = (await session.scalars(select(UsageRecord).where(UsageRecord.agent_run_id == run_1))).one()
        rec2 = (await session.scalars(select(UsageRecord).where(UsageRecord.agent_run_id == run_2))).one()
        session.add(
            UsageRecordPromptParts(
                usage_record_id=rec1.id, scheme=1, agent_chars=100, card_chars=50, epic_chars=0,
                instructions_chars=200, handoff_chars=80, chained_chars=40,
            )
        )
        session.add(
            UsageRecordPromptParts(
                usage_record_id=rec2.id, scheme=2, agent_chars=100, card_chars=50, epic_chars=0,
                instructions_chars=200, handoff_chars=0, chained_chars=0, context_chars=120, platform_notices_chars=15,
            )
        )

    run_db(attach)

    text = make_report()
    assert "## Tamanho das partes do prompt (caracteres)" in text
    assert "| Período | scheme | Execuções | Agente | Card | Épico | Instruções | Handoff | Saída encadeada |" in text
    assert "| tudo | 1 | 1 | 100 | 50 | 0 | 200 | 80 | 40 |" in text
    assert "| Período | scheme | Execuções | Agente | Card | Épico | Instruções | Contexto | Avisos da plataforma |" in text
    assert "| tudo | 2 | 1 | 100 | 50 | 0 | 200 | 120 | 15 |" in text
