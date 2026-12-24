"""Relatório de base do primeiro turno dos agentes (épico 1cc2aba3, D1 e D14, etapa 1).

Lê `usage_records` e `usage_record_steps` e imprime Markdown com o peso do primeiro turno (posição 1) dos
passos de coluna que rodaram no Claude. Não grava nada: no PostgreSQL a transação é somente leitura e termina
em rollback; a URL do banco nunca é impressa.

Uso, a partir de `backend/` (com o `.env` apontando para o banco a medir):

    uv run python -m app.scripts.first_turn_report \\
        --period antes=2026-12-01:2026-12-10 --period depois=2026-12-11:2026-12-20 [--tz America/Sao_Paulo] \\
        [--agent NOME ...] [--project NOME_OU_UUID]

Códigos de saída: 0 ok; 2 argumento inválido (data, fuso, período) ou erro de uso, sem traceback.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
import uuid
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from decimal import Decimal
from statistics import mean, median
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.database import db
from app.models import AgentRun, PipelineScope, UsageRecord, UsageRecordStep
from app.models.enums import AgentRunOutcome, AgentRunStatus, UsageSource, UsageState
from app.services.errors import ValidationFailed
from app.services.local_days import load_timezone, local_day_range

DEFAULT_TZ = "America/Sao_Paulo"
CLAUDE = "claude"
ALL_PERIODS = "tudo"


class ReportError(Exception):
    """Argumento ou dado inválido: vira a mensagem de saída com código 2, sem traceback."""


@dataclass(frozen=True)
class Period:
    label: str
    start: datetime | None
    end: datetime | None

    def contains(self, moment: datetime) -> bool:
        return (self.start is None or moment >= self.start) and (self.end is None or moment < self.end)


@dataclass
class Options:
    periods: list[Period] = field(default_factory=lambda: [Period(ALL_PERIODS, None, None)])
    tz: ZoneInfo = field(default_factory=lambda: ZoneInfo(DEFAULT_TZ))
    agents: list[str] = field(default_factory=list)
    project: str | None = None


@dataclass(frozen=True)
class Call:
    """Uma tentativa de um passo de coluna (um `usage_record`) já resolvida para o relatório."""

    record_id: uuid.UUID
    run_id: uuid.UUID
    project_id: uuid.UUID
    card_id: uuid.UUID
    agent_name: str
    agent_version: int | None
    attempt: int
    run_status: str
    run_outcome: str | None
    state: str
    cost: Decimal | None
    occurred_at: datetime
    is_retry: bool
    harness: str | None
    first_step: tuple[int, int, int] | None  # (input, cache_read, cache_write) da posição 1

    @property
    def first_turn_total(self) -> int | None:
        return sum(self.first_step) if self.first_step else None

    @property
    def succeeded(self) -> bool:
        return self.run_status == AgentRunStatus.SUCCESS.value and self.run_outcome != AgentRunOutcome.ERROR.value


@dataclass
class Loaded:
    calls: list[Call]
    excluded: dict[str, int]


def parse_period(value: str, tz: ZoneInfo) -> Period:
    label, sep, span = value.partition("=")
    start_text, sep2, end_text = span.partition(":")
    if not (sep and sep2 and label.strip()):
        raise ReportError(f"período inválido {value!r}: use ROTULO=AAAA-MM-DD:AAAA-MM-DD")
    try:
        day_from, day_to = date.fromisoformat(start_text), date.fromisoformat(end_text)
    except ValueError:
        raise ReportError(f"período {label!r}: data inválida (use AAAA-MM-DD)") from None
    if day_to < day_from:
        raise ReportError(f"período {label!r}: o fim é anterior ao início")
    try:
        start, end = local_day_range(day_from, day_to, tz)
    except ValidationFailed:
        raise ReportError(f"período {label!r}: data fora do intervalo suportado") from None
    return Period(label.strip(), start, end)


def parse_tz(name: str) -> ZoneInfo:
    tz = load_timezone(name)
    if tz is None:
        raise ReportError(f"fuso horário desconhecido: {name!r}")
    return tz


def _aware(moment: datetime) -> datetime:
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def _harness(attempt: int, snapshot: Any, fallback_info: Any) -> str | None:
    """Harness da tentativa: a 1 é o do snapshot (ausente conta como claude); a 2 é o do fallback."""
    if attempt == 1:
        raw = snapshot.get("harness") if isinstance(snapshot, dict) else None
        return str(raw).strip() if isinstance(raw, str) and raw.strip() else CLAUDE
    if attempt == 2 and isinstance(fallback_info, dict):
        raw = fallback_info.get("harness")
        return str(raw).strip() if isinstance(raw, str) and raw.strip() else None
    return None


async def load_calls(session: AsyncSession, project: uuid.UUID | None = None) -> Loaded:
    """As tentativas de passos de coluna do Claude; o que fica de fora é contado por motivo."""
    first = UsageRecordStep
    query = (
        select(
            UsageRecord.id,
            UsageRecord.agent_run_id,
            UsageRecord.project_id,
            UsageRecord.agent_name,
            UsageRecord.agent_version,
            UsageRecord.attempt_index,
            UsageRecord.run_status,
            UsageRecord.state,
            UsageRecord.cost_usd,
            UsageRecord.occurred_at,
            UsageRecord.retry_of_run_id,
            AgentRun.id,
            AgentRun.scope,
            AgentRun.card_id,
            AgentRun.agent_snapshot,
            AgentRun.fallback_info,
            AgentRun.outcome,
            first.input_tokens,
            first.cache_read_tokens,
            first.cache_write_tokens,
            first.id,
        )
        .select_from(UsageRecord)
        .outerjoin(AgentRun, AgentRun.id == UsageRecord.agent_run_id)
        .outerjoin(first, (first.usage_record_id == UsageRecord.id) & (first.position == 1))
        .where(UsageRecord.source == UsageSource.CARD)
        .order_by(UsageRecord.occurred_at, UsageRecord.id)
    )
    if project is not None:
        query = query.where(UsageRecord.project_id == project)
    excluded: dict[str, int] = defaultdict(int)
    calls: list[Call] = []
    for raw in (await session.execute(query)).all():
        row: tuple[Any, ...] = tuple(raw)
        (rec_id, run_id, project_id, name, version, attempt, run_status, state, cost, occurred, retry_of) = row[:11]
        (run_pk, scope, card_id, snapshot, fallback, outcome, s_in, s_read, s_write, step_id) = row[11:]
        if run_pk is None:
            excluded["sem execução (agent_run apagado)"] += 1
            continue
        if scope != PipelineScope.COLUMN or card_id is None:
            excluded["execução fora de coluna"] += 1
            continue
        harness = _harness(attempt, snapshot, fallback)
        if harness != CLAUDE:
            excluded["harness diferente de claude"] += 1
            continue
        calls.append(
            Call(
                record_id=rec_id,
                run_id=run_id,
                project_id=project_id,
                card_id=card_id,
                agent_name=name,
                agent_version=version,
                attempt=attempt,
                run_status=run_status,
                run_outcome=outcome.value if outcome is not None else None,
                state=state.value if isinstance(state, UsageState) else str(state),
                cost=cost,
                occurred_at=_aware(occurred),
                is_retry=retry_of is not None,
                harness=harness,
                first_step=(int(s_in or 0), int(s_read or 0), int(s_write or 0)) if step_id is not None else None,
            )
        )
        if step_id is None:
            excluded["sem passos (fora das medianas)"] += 1
    return Loaded(calls, dict(excluded))


def _med(values: Sequence[int]) -> str:
    return f"{round(median(values)):,}".replace(",", ".") if values else "—"


def _num(value: float | None) -> str:
    return "—" if value is None else f"{round(value):,}".replace(",", ".")


def _version(version: int | None) -> str:
    return "—" if version is None else f"v{version}"


def _table(headers: Sequence[str], rows: Sequence[Sequence[object]]) -> list[str]:
    if not rows:
        return ["_Sem dados._", ""]
    lines = ["| " + " | ".join(headers) + " |", "|" + "|".join("---" for _ in headers) + "|"]
    lines += ["| " + " | ".join(str(cell) for cell in row) + " |" for row in rows]
    return [*lines, ""]


def _selected(calls: Sequence[Call], options: Options) -> list[tuple[Period, Call]]:
    wanted = set(options.agents)
    pairs: list[tuple[Period, Call]] = []
    for call in calls:
        if wanted and call.agent_name not in wanted:
            continue
        for period in options.periods:
            if period.contains(call.occurred_at):
                pairs.append((period, call))
                break
    return pairs


def section_cache_write(pairs: Sequence[tuple[Period, Call]]) -> list[str]:
    groups: dict[tuple[str, str, int | None], list[int]] = defaultdict(list)
    for period, call in pairs:
        if call.first_step is not None:
            groups[(period.label, call.agent_name, call.agent_version)].append(call.first_step[2])
    rows = [
        (label, agent, _version(version), len(values), _med(values))
        for (label, agent, version), values in sorted(groups.items(), key=lambda item: (item[0][0], item[0][1], item[0][2] or 0))
    ]
    return [
        "## Mediana de `cache_write_tokens` da posição 1",
        "",
        "Passos de coluna, harness claude, por período, agente e versão.",
        "",
        *_table(["Período", "Agente", "Versão", "Execuções", "Mediana cache_write"], rows),
    ]


def section_runs(pairs: Sequence[tuple[Period, Call]]) -> list[str]:
    groups: dict[tuple[str, str, int | None], list[Call]] = defaultdict(list)
    for period, call in pairs:
        groups[(period.label, call.agent_name, call.agent_version)].append(call)
    rows = []
    for (label, agent, version), calls in sorted(groups.items(), key=lambda item: (item[0][0], item[0][1], item[0][2] or 0)):
        costs = [c.cost for c in calls if c.cost is not None and c.state == UsageState.COMPLETE.value]
        rows.append(
            (
                label,
                agent,
                _version(version),
                len(calls),
                sum(1 for c in calls if c.succeeded),
                sum(1 for c in calls if c.is_retry),
                f"US$ {mean(costs):.4f}" if costs else "—",
            )
        )
    return [
        "## Execuções, tentativas extras e custo",
        "",
        "Concluída sem erro: execução com status `success` e sem `outcome` de erro. Tentativa extra: registro com"
        " `retry_of_run_id`. Custo médio: só das chamadas com custo completo.",
        "",
        *_table(["Período", "Agente", "Versão", "Chamadas", "Concluídas sem erro", "Tentativas extras", "Custo médio"], rows),
    ]


def section_first_turn(pairs: Sequence[tuple[Period, Call]]) -> list[str]:
    groups: dict[str, list[tuple[int, int, int]]] = defaultdict(list)
    for _, call in pairs:
        if call.first_step is not None:
            groups[call.agent_name].append(call.first_step)
    rows = [
        (
            agent,
            len(steps),
            _med([sum(s) for s in steps]),
            _med([s[0] for s in steps]),
            _med([s[1] for s in steps]),
            _med([s[2] for s in steps]),
        )
        for agent, steps in sorted(groups.items())
    ]
    return [
        "## Primeiro turno por agente",
        "",
        "Medianas da posição 1; total = entrada + leitura de cache + gravação de cache.",
        "",
        *_table(["Agente", "Execuções", "Total", "Entrada", "Leitura de cache", "Gravação de cache"], rows),
    ]


def render_report(loaded: Loaded, options: Options, extra: Sequence[list[str]] = ()) -> str:
    pairs = _selected(loaded.calls, options)
    lines = ["# Relatório do primeiro turno", ""]
    periods = ", ".join(
        p.label if p.start is None else f"{p.label} ({p.start:%Y-%m-%d %H:%M}Z–{p.end:%Y-%m-%d %H:%M}Z)"
        for p in options.periods
    )
    lines += [f"- Fuso dos dias: `{options.tz.key}`", f"- Períodos: {periods}", ""]
    lines += section_cache_write(pairs)
    lines += section_runs(pairs)
    lines += section_first_turn(pairs)
    for block in extra:
        lines += block
    lines += ["## Registros fora do relatório", ""]
    lines += _table(["Motivo", "Registros"], sorted(loaded.excluded.items()))
    return "\n".join(lines).rstrip() + "\n"


async def resolve_project(session: AsyncSession, ref: str) -> uuid.UUID:
    from app.models import Project

    try:
        found = await session.get(Project, uuid.UUID(ref))
        if found is not None:
            return found.id
    except ValueError:
        pass
    ids = list((await session.scalars(select(Project.id).where(Project.name == ref))).all())
    if len(ids) != 1:
        raise ReportError(f"projeto {ref!r}: " + ("não encontrado" if not ids else "nome ambíguo, use o UUID"))
    return ids[0]


async def build_report(session: AsyncSession, options: Options) -> str:
    """O relatório em Markdown; só leitura (no PostgreSQL a transação é `READ ONLY` e termina em rollback)."""
    try:
        if session.get_bind().dialect.name == "postgresql":
            await session.execute(text("SET TRANSACTION READ ONLY"))
        project = await resolve_project(session, options.project) if options.project else None
        loaded = await load_calls(session, project)
        return render_report(loaded, options)
    finally:
        await session.rollback()


def parse_args(argv: Sequence[str] | None) -> tuple[argparse.Namespace, Options]:
    parser = argparse.ArgumentParser(description="Relatório do peso do primeiro turno dos agentes (somente leitura).")
    parser.add_argument("--period", action="append", default=[], metavar="ROTULO=AAAA-MM-DD:AAAA-MM-DD")
    parser.add_argument("--tz", default=DEFAULT_TZ, help=f"fuso dos dias dos períodos (padrão {DEFAULT_TZ})")
    parser.add_argument("--agent", action="append", default=[], help="limita a agentes pelo nome (repetível)")
    parser.add_argument("--project", help="limita a um projeto (nome ou UUID)")
    args = parser.parse_args(argv)
    tz = parse_tz(args.tz)
    options = Options(
        periods=[parse_period(value, tz) for value in args.period] or [Period(ALL_PERIODS, None, None)],
        tz=tz,
        agents=list(args.agent),
        project=args.project,
    )
    return args, options


async def _run(options: Options) -> str:
    async with db.session() as session:
        report = await build_report(session, options)
    await db.dispose()
    return report


def main(argv: Sequence[str] | None = None) -> int:
    try:
        _, options = parse_args(argv)
        db.configure(get_settings().database_url)
        report = asyncio.run(_run(options))
    except ReportError as error:
        print(f"first_turn_report: {error}", file=sys.stderr)
        return 2
    print(report, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
