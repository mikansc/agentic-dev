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

from sqlalchemy import or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.database import db
from app.models import Agent, AgentRun, KanbanBoard, PipelineScope, TaskCard, UsageRecord, UsageRecordPromptParts, UsageRecordStep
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
    # Modo de comparação original × cópia (US-08).
    original: str | None = None
    copy: str | None = None
    switch_at: datetime | None = None
    reference_runs: int | None = None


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
    prompt_parts: dict[str, int] | None = None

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


def parse_switch(value: str, tz: ZoneInfo) -> datetime:
    try:
        day = date.fromisoformat(value)
    except ValueError:
        raise ReportError(f"--switch-at {value!r}: data inválida (use AAAA-MM-DD)") from None
    try:
        return local_day_range(day, day, tz)[0]
    except ValidationFailed:
        raise ReportError(f"--switch-at {value!r}: data fora do intervalo suportado") from None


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
            UsageRecordPromptParts.scheme,
            UsageRecordPromptParts.agent_chars,
            UsageRecordPromptParts.card_chars,
            UsageRecordPromptParts.epic_chars,
            UsageRecordPromptParts.instructions_chars,
            UsageRecordPromptParts.handoff_chars,
            UsageRecordPromptParts.chained_chars,
            UsageRecordPromptParts.context_chars,
            UsageRecordPromptParts.platform_notices_chars,
        )
        .select_from(UsageRecord)
        .outerjoin(AgentRun, AgentRun.id == UsageRecord.agent_run_id)
        .outerjoin(first, (first.usage_record_id == UsageRecord.id) & (first.position == 1))
        .outerjoin(UsageRecordPromptParts, UsageRecordPromptParts.usage_record_id == UsageRecord.id)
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
        (run_pk, scope, card_id, snapshot, fallback, outcome, s_in, s_read, s_write, step_id) = row[11:21]
        (p_scheme, p_agent, p_card, p_epic, p_instr, p_handoff, p_chained, p_context, p_notices) = row[21:]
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
        prompt_parts: dict[str, int] | None = None
        if p_scheme is not None:
            if p_scheme == 2:
                prompt_parts = {
                    "scheme": 2,
                    "agent": int(p_agent or 0),
                    "card": int(p_card or 0),
                    "epic": int(p_epic or 0),
                    "instructions": int(p_instr or 0),
                    "context": int(p_context or 0),
                    "platform_notices": int(p_notices or 0),
                }
            else:
                prompt_parts = {
                    "scheme": int(p_scheme),
                    "agent": int(p_agent or 0),
                    "card": int(p_card or 0),
                    "epic": int(p_epic or 0),
                    "instructions": int(p_instr or 0),
                    "handoff": int(p_handoff or 0),
                    "chained": int(p_chained or 0),
                }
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
                prompt_parts=prompt_parts,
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
    groups: dict[tuple[str, str], list[tuple[int, int, int]]] = defaultdict(list)
    for period, call in pairs:
        if call.first_step is not None:
            groups[(period.label, call.agent_name)].append(call.first_step)
    rows = [
        (
            label,
            agent,
            len(steps),
            _med([sum(s) for s in steps]),
            _med([s[0] for s in steps]),
            _med([s[1] for s in steps]),
            _med([s[2] for s in steps]),
        )
        for (label, agent), steps in sorted(groups.items())
    ]
    return [
        "## Primeiro turno por agente",
        "",
        "Medianas da posição 1, por período e agente; total = entrada + leitura de cache + gravação de cache.",
        "",
        *_table(["Período", "Agente", "Execuções", "Total", "Entrada", "Leitura de cache", "Gravação de cache"], rows),
    ]


REVIEW_TARGET = "review"


@dataclass(frozen=True)
class ReviewJob:
    card_key: str
    job_id: uuid.UUID
    outcome: str  # "success" | "error" | "sem outcome"


async def load_review_jobs(session: AsyncSession, cards: set[uuid.UUID]) -> dict[uuid.UUID, list[ReviewJob]]:
    """Os jobs da coluna Review de cada card, com o `outcome` do job (erro se algum passo errou)."""
    if not cards:
        return {}
    query = (
        select(AgentRun.card_id, AgentRun.job_id, AgentRun.outcome, KanbanBoard.prefix, TaskCard.number)
        .join(TaskCard, TaskCard.id == AgentRun.card_id)
        .join(KanbanBoard, KanbanBoard.id == TaskCard.board_id)
        .where(AgentRun.scope == PipelineScope.COLUMN, AgentRun.target == REVIEW_TARGET)
        .order_by(KanbanBoard.prefix, TaskCard.number, AgentRun.step_index)
    )
    jobs: dict[tuple[uuid.UUID, uuid.UUID], tuple[str, list[AgentRunOutcome | None]]] = {}
    ids = list(cards)
    for start in range(0, len(ids), 500):
        for card_id, job_id, outcome, prefix, number in (
            await session.execute(query.where(AgentRun.card_id.in_(ids[start : start + 500])))
        ).all():
            assert card_id is not None
            jobs.setdefault((card_id, job_id), (f"{prefix}-{number}", []))[1].append(outcome)
    by_card: dict[uuid.UUID, list[ReviewJob]] = defaultdict(list)
    for (card_id, job_id), (key, outcomes) in jobs.items():
        if AgentRunOutcome.ERROR in outcomes:
            label = "error"
        elif AgentRunOutcome.SUCCESS in outcomes:
            label = "success"
        else:
            label = "sem outcome"
        by_card[card_id].append(ReviewJob(key, job_id, label))
    return by_card


def section_review(pairs: Sequence[tuple[Period, Call]], reviews: dict[uuid.UUID, list[ReviewJob]]) -> list[str]:
    cards_by_agent: dict[str, set[uuid.UUID]] = defaultdict(set)
    for _, call in pairs:
        cards_by_agent[call.agent_name].add(call.card_id)
    rows = []
    for agent, cards in sorted(cards_by_agent.items()):
        jobs = [job for card in cards for job in reviews.get(card, [])]
        if not jobs:
            continue
        counts = {label: sum(1 for j in jobs if j.outcome == label) for label in ("success", "error", "sem outcome")}
        rows.append(
            (
                agent,
                len(cards),
                len({j.card_key for j in jobs}),
                len(jobs),
                counts["success"],
                counts["error"],
                counts["sem outcome"],
                ", ".join(sorted({j.card_key for j in jobs if j.outcome == "error"})) or "—",
            )
        )
    return [
        "## Review nos cards do agente",
        "",
        "Jobs da coluna Review (`target = review`) dos cards em que o agente rodou. O `outcome` de um job é erro se"
        " algum passo dele terminou em erro.",
        "",
        *_table(
            ["Agente", "Cards", "Cards com Review", "Jobs de Review", "success", "error", "sem outcome", "Cards com error"],
            rows,
        ),
    ]


@dataclass(frozen=True)
class Side:
    label: str
    calls: list[Call]


def _side_row(label: str, calls: Sequence[Call]) -> tuple[object, ...]:
    steps = [c.first_step for c in calls if c.first_step is not None]
    window = f"{min(c.occurred_at for c in calls):%Y-%m-%d}…{max(c.occurred_at for c in calls):%Y-%m-%d}" if calls else "—"
    return (
        label,
        len(steps),
        window,
        _med([sum(s) for s in steps]),
        _med([s[0] for s in steps]),
        _med([s[1] for s in steps]),
        _med([s[2] for s in steps]),
    )


MIN_COPY_RUNS = 20
MIN_COPY_DAYS = 14


def _drop(original: Sequence[int], copy: Sequence[int]) -> str:
    """Queda percentual da mediana: (original − cópia) / original; negativo = aumento; sem base = —."""
    if not original or not copy:
        return "—"
    base = median(original)
    if base <= 0:
        return "—"
    return f"{(base - median(copy)) / base * 100:.1f}%"


def _drop_row(reference: Sequence[Call], after: Sequence[Call]) -> tuple[object, ...]:
    ref_steps = [c.first_step for c in reference if c.first_step is not None]
    new_steps = [c.first_step for c in after if c.first_step is not None]
    return (
        "queda (original → cópia)",
        "",
        "",
        _drop([sum(s) for s in ref_steps], [sum(s) for s in new_steps]),
        _drop([s[0] for s in ref_steps], [s[0] for s in new_steps]),
        _drop([s[1] for s in ref_steps], [s[1] for s in new_steps]),
        _drop([s[2] for s in ref_steps], [s[2] for s in new_steps]),
    )


def _failure_rates(calls: Sequence[Call]) -> tuple[float | None, float | None]:
    """(falhas técnicas, reprovações) como fração das chamadas: técnica = status != success; reprovação =
    success com outcome error."""
    if not calls:
        return None, None
    technical = sum(1 for c in calls if c.run_status != AgentRunStatus.SUCCESS.value)
    rejected = sum(
        1
        for c in calls
        if c.run_status == AgentRunStatus.SUCCESS.value and c.run_outcome == AgentRunOutcome.ERROR.value
    )
    return technical / len(calls), rejected / len(calls)


def copy_worsening(original: Sequence[Call], copy: Sequence[Call]) -> list[str]:
    flags = worsening(_side_signals(original), _side_signals(copy))
    if not original or not copy:
        return flags
    (tech_before, rej_before), (tech_after, rej_after) = _failure_rates(original), _failure_rates(copy)
    if tech_before is not None and tech_after is not None and tech_after > tech_before:
        flags.append("mais falhas técnicas")
    if rej_before is not None and rej_after is not None and rej_after > rej_before:
        flags.append("maior taxa de reprovação")
    return flags


def _pct(value: float | None) -> str:
    return "—" if value is None else f"{value:.0%}"


def section_validation(
    original_calls: Sequence[Call], after: Sequence[Call], switch: datetime, options: Options
) -> list[str]:
    """Sinais da validação (RF-21 a RF-27): todas as chamadas da janela, não só as com posição 1 (D17)."""
    rows = []
    for label, side in ((f"original `{options.original}`", original_calls), (f"cópia `{options.copy}`", after)):
        data = _side_signals(side)
        technical, rejected = _failure_rates(side)
        rows.append(
            (
                label,
                len(side),
                _pct(data["success"]),
                _pct(data["retry"]),
                "—" if data["cost"] is None else f"US$ {data['cost']:.4f}",
                _pct(technical),
                _pct(rejected),
            )
        )
    last = max((c.occurred_at for c in after), default=None)
    days = (last - switch).days if last is not None else 0
    flags = copy_worsening(original_calls, after)
    enough_runs, enough_days = len(after) >= MIN_COPY_RUNS, days >= MIN_COPY_DAYS
    if not (enough_runs and enough_days):
        verdict = (
            f"validação incompleta: {len(after)} de {MIN_COPY_RUNS} execuções e {days} de {MIN_COPY_DAYS} dias"
            " desde a troca"
        )
    else:
        verdict = f"mínimo atingido ({len(after)} execuções, {days} dias)"
    return [
        "### Sinais da validação",
        "",
        f"Todas as chamadas de coluna da janela (a do original vai do início da referência até a troca; a da cópia não é limitada por `--reference-runs`). Falha técnica:"
        f" `run_status` diferente de `success`. Reprovação: `success` com `outcome` de erro (só aparece se o Review marcar"
        f" a reprovação como erro). Mínimo: {MIN_COPY_RUNS} execuções da cópia e {MIN_COPY_DAYS} dias entre a troca e a"
        " última execução.",
        "",
        *_table(["Lado", "Chamadas", "Concluídas sem erro", "Tentativas extras", "Custo médio", "Falhas técnicas", "Reprovações"], rows),
        f"- **Mínimo:** {verdict}.",
        "- **Piora:** "
        + (
            "indeterminada: o original não tem chamadas na janela, sem base de comparação"
            if not original_calls
            else (("; ".join(flags) + " → devolver a coluna ao original, com o motivo") if flags else "nenhuma")
        ),
        "",
    ]


async def section_comparison(session: AsyncSession, loaded: Loaded, options: Options, project: uuid.UUID) -> list[str]:
    """Original × cópia: a cópia depois da troca contra as N execuções do original imediatamente antes dela."""
    assert options.original and options.copy
    copy_calls = [c for c in loaded.calls if c.agent_name == options.copy and c.project_id == project and c.first_step]
    if options.switch_at is not None:
        switch = options.switch_at
    elif copy_calls:
        switch = min(c.occurred_at for c in copy_calls)
    else:
        raise ReportError(f"a cópia {options.copy!r} não tem execuções no projeto: informe --switch-at")
    after = [c for c in copy_calls if c.occurred_at >= switch]
    volume = options.reference_runs if options.reference_runs is not None else len(after)
    if volume <= 0:
        raise ReportError("sem execuções da cópia depois da troca: informe --reference-runs")
    original = (
        await session.scalars(
            select(Agent).where(Agent.name == options.original, or_(Agent.project_id == project, Agent.project_id.is_(None)))
        )
    ).all()
    is_global = bool(original) and not any(a.project_id == project for a in original)
    candidates = [
        c
        for c in loaded.calls
        if c.agent_name == options.original
        and c.first_step is not None
        and c.occurred_at < switch
        and ((c.project_id != project) if is_global else (c.project_id == project))
    ]
    reference = sorted(candidates, key=lambda c: c.occurred_at)[-volume:]
    window_start = min((c.occurred_at for c in reference), default=None)
    original_window = [
        c
        for c in loaded.calls
        if c.agent_name == options.original
        and window_start is not None
        and window_start <= c.occurred_at < switch
        and ((c.project_id != project) if is_global else (c.project_id == project))
    ]
    all_after = [
        c for c in loaded.calls if c.agent_name == options.copy and c.project_id == project and c.occurred_at >= switch
    ]
    scope = "outros projetos (o original é global)" if is_global else "no mesmo projeto"
    copy_side = after[:volume] if options.reference_runs is not None else after
    rows = [
        _side_row(f"original `{options.original}`", reference),
        _side_row(f"cópia `{options.copy}`", copy_side),
        _drop_row(reference, copy_side),
    ]
    note = ""
    if len(reference) < volume:
        note = f" Atenção: o original só tem {len(reference)} execuções antes da troca (esperado {volume})."
    return [
        "## Comparação original × cópia",
        "",
        f"Troca em {switch.astimezone(options.tz):%Y-%m-%d %H:%M} ({options.tz.key}). Referência: as {volume} últimas execuções do original antes da troca,"
        f" {scope}.{note}",
        "",
        *_table(["Lado", "Execuções", "Janela", "Total", "Entrada", "Leitura de cache", "Gravação de cache"], rows),
        *section_validation(original_window, all_after, switch, options),
    ]


ROLLOUT_ID = "0063"
MANIFEST_ROLLOUT_ID = "0068"


@dataclass(frozen=True)
class RolloutAgent:
    """Um agente com o resumo da virada (migração 0063) gravado em `agents.rollout_summary`."""

    project_id: uuid.UUID | None
    name: str
    current_version: int
    summary: dict[str, Any]

    @property
    def version(self) -> int:
        raw = self.summary.get("version")
        return raw if isinstance(raw, int) else self.current_version


async def load_rollout_agents(session: AsyncSession, options: Options, project: uuid.UUID | None) -> list[RolloutAgent]:
    """Todos os agentes com resumo da virada, com o filtro de projeto (e globais) e de nome do relatório."""
    query = select(Agent.project_id, Agent.name, Agent.version, Agent.rollout_summary).where(Agent.rollout_summary.is_not(None))
    if project is not None:
        query = query.where(or_(Agent.project_id == project, Agent.project_id.is_(None)))
    if options.agents:
        query = query.where(Agent.name.in_(options.agents))
    found = []
    for project_id, name, version, summary in (await session.execute(query.order_by(Agent.name, Agent.id))).all():
        # The manifest rollout (0068) keeps the 0063 summary of the agent as `previous_summary`.
        if isinstance(summary, dict) and summary.get("rollout") == MANIFEST_ROLLOUT_ID:
            summary = summary.get("previous_summary")
        if isinstance(summary, dict) and summary.get("rollout") == ROLLOUT_ID:
            found.append(RolloutAgent(project_id, name, version, summary))
    return found


def _mapping(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _names(value: Any) -> str:
    items = [str(item) for item in value] if isinstance(value, list) else []
    return ", ".join(f"`{item}`" for item in items) or "—"


def section_rollout(agents: Sequence[RolloutAgent]) -> list[str]:
    rows = []
    for agent in agents:
        summary = agent.summary
        filled = _mapping(summary.get("filled"))
        window = _mapping(summary.get("window"))
        span = f"{str(window.get('from', '?'))[:10]}…{str(window.get('to', '?'))[:10]} ({window.get('days', '?')} dias)"
        rows.append(
            (
                agent.name,
                "global" if agent.project_id is None else str(agent.project_id),
                _version(agent.version),
                _version(agent.current_version),
                "sem histórico" if summary.get("no_history") else "com histórico",
                _names(summary.get("previous_skills")),
                _names(filled.get("actions")),
                _names(filled.get("skills")),
                _names(summary.get("removed_forbidden")),
                span,
            )
        )
    return [
        "## Virada das ações e skills (migração 0063)",
        "",
        "Resumo gravado em cada agente de coluna: skills de antes, ações e skills preenchidas, ações retiradas por"
        " proibidas e a janela de uso. Versão atual diferente da virada = o agente foi editado depois.",
        "",
        *_table(
            [
                "Agente",
                "Projeto",
                "Versão da virada",
                "Versão atual",
                "Histórico",
                "Skills anteriores",
                "Ações preenchidas",
                "Skills preenchidas",
                "Retiradas por proibido",
                "Janela",
            ],
            rows,
        ),
    ]


def _side_signals(calls: Sequence[Call]) -> dict[str, float | None]:
    costs = [c.cost for c in calls if c.cost is not None and c.state == UsageState.COMPLETE.value]
    totals = [c.first_turn_total for c in calls if c.first_turn_total is not None]
    total = len(calls)
    return {
        "calls": float(total),
        "success": sum(1 for c in calls if c.succeeded) / total if total else None,
        "retry": sum(1 for c in calls if c.is_retry) / total if total else None,
        "cost": float(mean(costs)) if costs else None,
        "first_turn": float(median(totals)) if totals else None,
    }


def worsening(before: dict[str, float | None], after: dict[str, float | None]) -> list[str]:
    """Os sinais que pioraram da versão anterior para a da virada; só compara lados com chamadas."""
    if not before["calls"] or not after["calls"]:
        return []
    flags = []
    if before["success"] is not None and after["success"] is not None and after["success"] < before["success"]:
        flags.append("menos concluídas sem erro")
    if before["retry"] is not None and after["retry"] is not None and after["retry"] > before["retry"]:
        flags.append("mais tentativas extras")
    if before["cost"] is not None and after["cost"] is not None and after["cost"] > before["cost"]:
        flags.append("custo médio maior")
    if before["first_turn"] is not None and after["first_turn"] is not None and after["first_turn"] > before["first_turn"]:
        flags.append("primeiro turno maior")
    return flags


def section_rollout_signals(agents: Sequence[RolloutAgent], calls: Sequence[Call]) -> list[str]:
    """Por agente e versão: as chamadas antes da virada contra as da versão da virada em diante (só Claude)."""
    rows = []
    for agent in agents:
        own = [
            c
            for c in calls
            if c.agent_name == agent.name and c.agent_version is not None and (agent.project_id in (None, c.project_id))
        ]
        sides = (("antes", [c for c in own if c.agent_version is not None and c.agent_version < agent.version]),
                 ("virada", [c for c in own if c.agent_version is not None and c.agent_version >= agent.version]))
        signals = {label: _side_signals(side) for label, side in sides}
        flags = worsening(signals["antes"], signals["virada"])
        for label, side in sides:
            versions = sorted({c.agent_version for c in side if c.agent_version is not None})
            data = signals[label]
            steps = [c.first_step for c in side if c.first_step is not None]
            rows.append(
                (
                    agent.name,
                    label,
                    ", ".join(_version(v) for v in versions) or "—",
                    len(side),
                    "—" if data["success"] is None else f"{data['success']:.0%}",
                    "—" if data["retry"] is None else f"{data['retry']:.0%}",
                    "—" if data["cost"] is None else f"US$ {data['cost']:.4f}",
                    _med([sum(s) for s in steps]),
                    "; ".join(flags) if label == "virada" and flags else "—",
                )
            )
    return [
        "## Sinais de piora: antes × virada",
        "",
        "Chamadas de passos de coluna no harness claude, por agente: versões anteriores à da virada contra a da virada"
        " em diante. Piora = menos concluídas sem erro, mais tentativas extras, custo médio ou primeiro turno maiores"
        " (só sinaliza quando os dois lados têm chamadas). Não usa o filtro de período e não cobre outros harnesses.",
        "",
        *_table(
            ["Agente", "Lado", "Versões", "Chamadas", "Concluídas sem erro", "Tentativas extras", "Custo médio", "Primeiro turno (mediana)", "Piora"],
            rows,
        ),
    ]


def section_prompt_order() -> list[str]:
    """Ordem do texto do agente de card (etapa 3 de D14, D10): o que ficou na parte fixa, o que não pôde ser
    movido e como separar o efeito desta etapa do da etapa 2."""
    return [
        "## Ordem do texto do agente de card",
        "",
        "Etapa 3: o texto do agente passou a ter a parte fixa antes da variável. No Claude, a fixa vai para o system "
        "prompt (`--append-system-prompt-file`, num arquivo da pasta do runner fora da worktree, removido no fim da "
        "execução) e a variável, para a mensagem (`{prompt}`).",
        "",
        "- **Parte fixa:** prompt do agente, regras de workspace (só quem grava), instrução de handoff (só o último "
        "agente da coluna que produz handoff) e instrução de veredito.",
        "- **Parte variável:** card, descrição, branch, coluna e quadro, contexto do épico, handoff recebido, saída do "
        "agente anterior, continuação de fallback e a frase de skills fora do Claude.",
        "- **Variáveis que não puderam ser movidas:** diretório de trabalho (cwd), data e `git status`. São seções "
        "dinâmicas do system prompt do próprio Claude Code; `--exclude-dynamic-system-prompt-sections` as tira do "
        "system prompt e as leva para a primeira mensagem, depois da parte fixa. Sem a flag elas ficariam antes dela "
        "e invalidariam o cache. Só o que o relatório justifica varia antes da parte fixa: nada além do que o Claude "
        "Code coloca no início do system prompt.",
        "- **Fora do Claude** (`agy`, comando próprio do agente, `AGENTIC_AGENT_COMMAND` sem `{system_prompt_flags}`): "
        "as duas partes seguem concatenadas na nova ordem, fixa primeiro, em `{prompt}`.",
        "",
        "Para separar o efeito das etapas 2 (virada das ações e skills) e 3 (ordem do texto), rode o relatório com três "
        "períodos pelas datas de deploy: `--period antes=…`, `--period etapa2=…`, `--period etapa3=…`. A diferença "
        "`antes → etapa2` é da virada; `etapa2 → etapa3`, da ordem. A medição só vale com a mesma versão da CLI e do "
        "modelo nos períodos. Plano B: se `etapa3` não mostrar ganho na gravação de cache (`cache_write_tokens`) ou "
        "mostrar piora nos sinais (concluídas sem erro, tentativas extras, custo), suba o runner com "
        "`AGENTIC_AGENT_COMMAND` sem `{system_prompt_flags}`: o texto volta a ir inteiro na mensagem, só reordenado.",
        "",
    ]


def section_prompt_parts(pairs: Sequence[tuple[Period, Call]]) -> list[str]:
    """Medianas das partes do prompt por período e scheme (1 e 2 nunca misturados)."""
    by_scheme: dict[tuple[str, int], list[dict[str, int]]] = defaultdict(list)
    for period, call in pairs:
        if call.prompt_parts is not None:
            by_scheme[(period.label, call.prompt_parts["scheme"])].append(call.prompt_parts)
    if not by_scheme:
        return []
    lines = [
        "## Tamanho das partes do prompt (caracteres)",
        "",
        "Medianas por período e `scheme` (schemes 1 e 2 não são misturados).",
        "",
    ]
    for (label, scheme), items in sorted(by_scheme.items()):
        if scheme == 2:
            headers = ["Período", "scheme", "Execuções", "Agente", "Card", "Épico", "Instruções", "Contexto", "Avisos da plataforma"]
            row = (
                label,
                scheme,
                len(items),
                _med([i["agent"] for i in items]),
                _med([i["card"] for i in items]),
                _med([i["epic"] for i in items]),
                _med([i["instructions"] for i in items]),
                _med([i["context"] for i in items]),
                _med([i["platform_notices"] for i in items]),
            )
        else:
            headers = ["Período", "scheme", "Execuções", "Agente", "Card", "Épico", "Instruções", "Handoff", "Saída encadeada"]
            row = (
                label,
                scheme,
                len(items),
                _med([i["agent"] for i in items]),
                _med([i["card"] for i in items]),
                _med([i["epic"] for i in items]),
                _med([i["instructions"] for i in items]),
                _med([i["handoff"] for i in items]),
                _med([i["chained"] for i in items]),
            )
        lines += _table(headers, [row])
    return lines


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
    lines += section_prompt_parts(pairs)
    for block in extra:
        lines += block
    lines += section_prompt_order()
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
        compare = bool(options.original or options.copy)
        if compare and not (options.original and options.copy and project):
            raise ReportError("a comparação exige --original, --copy e --project")
        # A comparação de um agente global olha outros projetos: carrega tudo e filtra o relatório pelo projeto.
        everything = await load_calls(session)
        loaded = (
            Loaded([c for c in everything.calls if c.project_id == project], everything.excluded)
            if project is not None
            else everything
        )
        selected = _selected(loaded.calls, options)
        extra = [section_review(selected, await load_review_jobs(session, {c.card_id for _, c in selected}))]
        rollout = await load_rollout_agents(session, options, project)
        extra += [section_rollout(rollout), section_rollout_signals(rollout, loaded.calls)]
        if compare:
            assert project is not None
            extra.append(await section_comparison(session, everything, options, project))
        return render_report(loaded, options, extra)
    finally:
        await session.rollback()


def parse_args(argv: Sequence[str] | None) -> tuple[argparse.Namespace, Options]:
    parser = argparse.ArgumentParser(description="Relatório do peso do primeiro turno dos agentes (somente leitura).")
    parser.add_argument("--period", action="append", default=[], metavar="ROTULO=AAAA-MM-DD:AAAA-MM-DD")
    parser.add_argument("--tz", default=DEFAULT_TZ, help=f"fuso dos dias dos períodos (padrão {DEFAULT_TZ})")
    parser.add_argument("--agent", action="append", default=[], help="limita a agentes pelo nome (repetível)")
    parser.add_argument("--project", help="limita a um projeto (nome ou UUID); na comparação, o projeto da cópia")
    parser.add_argument("--original", help="comparação: nome do agente original")
    parser.add_argument("--copy", help="comparação: nome da cópia")
    parser.add_argument("--switch-at", help="comparação: dia local AAAA-MM-DD da troca (padrão: 1ª execução da cópia)")
    parser.add_argument("--reference-runs", type=int, help="comparação: execuções do original (padrão: as da cópia)")
    args = parser.parse_args(argv)
    if args.reference_runs is not None and args.reference_runs < 1:
        raise ReportError("--reference-runs deve ser pelo menos 1")
    if (args.original or args.copy) and not (args.original and args.copy and args.project):
        raise ReportError("a comparação exige --original, --copy e --project")
    tz = parse_tz(args.tz)
    options = Options(
        periods=[parse_period(value, tz) for value in args.period] or [Period(ALL_PERIODS, None, None)],
        tz=tz,
        agents=list(args.agent),
        project=args.project,
        original=args.original,
        copy=args.copy,
        switch_at=parse_switch(args.switch_at, tz) if args.switch_at else None,
        reference_runs=args.reference_runs,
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
