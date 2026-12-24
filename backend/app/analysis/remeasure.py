"""Remedição de consumo de tokens, somente leitura (épico f8e061c6, D9).

    uv run python -m app.analysis.remeasure --project <uuid> --from AAAA-MM-DD --to AAAA-MM-DD --tz <zona>
        [--recorded-before <ISO>] [--format markdown|json]

Lê o banco da instância numa transação somente leitura (sem sessão do ORM e sem `flush`) e imprime um relatório
só com agregados, determinístico. O método e as fórmulas estão em `docs/runbooks/remedicao-de-consumo.md`.
"""

import argparse
import asyncio
import json
import re
import sys
import uuid
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, NoReturn

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, create_async_engine

from app.core.config import get_settings
from app.models import AgentRun, Project, ProviderProfile, UsageRecord, UsageRecordModel
from app.models.enums import UsageSource
from app.services.local_days import LocalDayOutOfRangeError, load_timezone, local_day_range

EXIT_OK = 0
EXIT_FAILURE = 1
EXIT_INVALID_INPUT = 2

DATE_FORMAT = re.compile(r"^\d{4}-\d{2}-\d{2}$")

# Provedores, na ordem do relatório; só os três primeiros aparecem sempre.
PROVIDERS: dict[str, str] = {
    "claude": "Claude",
    "gemini_agy": "Gemini (AGY)",
    "openrouter": "OpenRouter",
    "plataforma": "Plataforma",
    "nao_classificado": "Não classificado",
}
ALWAYS_LISTED = ("claude", "gemini_agy", "openrouter")
ANTHROPIC_ALIASES = ("opus", "sonnet", "haiku")


class InvalidInput(Exception):
    """A entrada da linha de comando não pode ser atendida (saída 2, mensagem em português)."""


# ---------- entrada ----------


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        if message.startswith("the following arguments are required: "):
            raise InvalidInput("Argumentos obrigatórios ausentes: " + message.split(": ", 1)[1] + ".")
        if "--format" in message:
            raise InvalidInput("Valor inválido em --format: use markdown ou json.")
        raise InvalidInput(f"Argumentos inválidos ({message}).")


def build_parser() -> argparse.ArgumentParser:
    parser = _Parser(
        prog="python -m app.analysis.remeasure",
        description="Remedição de consumo de tokens (somente leitura).",
        allow_abbrev=False,
    )
    parser.add_argument("--project", required=True, help="UUID do projeto")
    parser.add_argument("--from", dest="date_from", required=True, help="primeiro dia local (AAAA-MM-DD)")
    parser.add_argument("--to", dest="date_to", required=True, help="último dia local, inclusivo (AAAA-MM-DD)")
    parser.add_argument("--tz", required=True, help="zona IANA dos dias locais, ex.: America/Sao_Paulo")
    parser.add_argument("--recorded-before", default=None, help="ISO 8601 com fuso: ignora o que foi registrado depois")
    parser.add_argument("--format", dest="output_format", choices=("markdown", "json"), default="markdown")
    return parser


@dataclass(frozen=True)
class Params:
    project_id: uuid.UUID
    date_from: date
    date_to: date
    tz: str
    start: datetime  # UTC, inclusivo
    end: datetime  # UTC, exclusivo
    recorded_before: datetime | None  # UTC
    output_format: str


def _parse_day(value: str, option: str) -> date:
    if not DATE_FORMAT.match(value):
        raise InvalidInput(f"Data inválida em {option}: use AAAA-MM-DD (recebido: {value!r}).")
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise InvalidInput(f"Data inválida em {option}: {value!r} não existe no calendário.") from None


def parse_params(argv: Sequence[str]) -> Params:
    """Valida a entrada inteira antes de abrir o banco; qualquer problema vira `InvalidInput`."""
    args = build_parser().parse_args(list(argv))
    try:
        project_id = uuid.UUID(args.project)
    except ValueError:
        raise InvalidInput(f"Projeto inválido: --project deve ser um UUID (recebido: {args.project!r}).") from None
    date_from = _parse_day(args.date_from, "--from")
    date_to = _parse_day(args.date_to, "--to")
    if date_from > date_to:
        raise InvalidInput("Período inválido: --from não pode ser depois de --to.")
    zone = load_timezone(args.tz)
    if zone is None:
        raise InvalidInput(f"Fuso desconhecido em --tz: {args.tz!r} (use um nome IANA, ex.: America/Sao_Paulo).")
    try:
        start, end = local_day_range(date_from, date_to, zone)
    except LocalDayOutOfRangeError as error:
        raise InvalidInput(f"Período fora do intervalo suportado em --{error.field} com o fuso {args.tz}.") from None
    cutoff: datetime | None = None
    if args.recorded_before is not None:
        try:
            cutoff = datetime.fromisoformat(args.recorded_before)
        except ValueError:
            cutoff = None
        if cutoff is None or cutoff.tzinfo is None:
            raise InvalidInput(
                "Corte inválido em --recorded-before: use ISO 8601 com fuso, ex.: 2026-12-23T23:18:14Z "
                f"(recebido: {args.recorded_before!r})."
            )
        try:
            cutoff = cutoff.astimezone(UTC)
        except (OverflowError, ValueError):
            raise InvalidInput("Corte fora do intervalo suportado em --recorded-before.") from None
    return Params(project_id, date_from, date_to, args.tz, start, end, cutoff, args.output_format)


# ---------- conexão somente leitura ----------


@asynccontextmanager
async def open_readonly(engine: AsyncEngine) -> AsyncIterator[AsyncConnection]:
    """Uma conexão cujo banco recusa escritas: `SET TRANSACTION READ ONLY` (Postgres) ou `PRAGMA query_only` (SQLite).

    Só Core, sem `AsyncSession`: nada é rastreado nem enviado por `flush`. A transação termina em rollback."""
    async with engine.connect() as conn:
        dialect = conn.dialect.name
        if dialect == "sqlite":
            await conn.exec_driver_sql("PRAGMA query_only = ON")
        elif dialect == "postgresql":
            await conn.exec_driver_sql("SET TRANSACTION READ ONLY")
        else:
            raise RuntimeError(f"Banco sem modo somente leitura conhecido: {dialect}")
        try:
            yield conn
        finally:
            await conn.rollback()
            if dialect == "sqlite":
                # A conexão pode voltar a um pool compartilhado: não deixa o modo para o próximo uso.
                await conn.exec_driver_sql("PRAGMA query_only = OFF")
                await conn.rollback()


# ---------- dados ----------


@dataclass
class Execution:
    """Uma linha de `usage_records` do universo, com o que a análise precisa da execução do card."""

    id: uuid.UUID
    run_id: uuid.UUID | None
    card_id: uuid.UUID | None
    attempt_index: int
    occurred_at: datetime
    created_at: datetime
    agent_name: str
    stage_key: str | None
    stage_label: str | None
    input_tokens: int
    output_tokens: int
    cache_read_tokens: int
    cache_write_tokens: int
    cost_usd: Decimal | None
    steps_reported: bool
    origin_reported: bool
    provider: str = "nao_classificado"
    extras: dict[str, Any] = field(default_factory=dict)

    @property
    def total_input(self) -> int:
        return self.input_tokens + self.cache_read_tokens + self.cache_write_tokens


def _count(value: Any) -> int:
    return int(value) if value is not None else 0


def _text(value: Any) -> str | None:
    return value if isinstance(value, str) and value.strip() else None


def is_anthropic_model(model: str | None) -> bool:
    """`claude-…`, ou o apelido `opus`, `sonnet`, `haiku` (com sufixo `[...]` opcional); `vendor/modelo` nunca."""
    if not model or "/" in model:
        return False
    name = model.strip().lower()
    return name.startswith("claude-") or name.split("[", 1)[0] in ANTHROPIC_ALIASES


def classify_provider(
    source: str,
    attempt_index: int,
    snapshot: Any,
    recorded_models: Sequence[str],
    profile_providers: dict[str, str],
) -> str:
    """O provedor de uma execução pelo harness e pelo modelo do `agent_snapshot` (a tentativa 2 usa o fallback)."""
    if source == UsageSource.BACKEND.value:
        return "plataforma"
    snap = snapshot if isinstance(snapshot, dict) and snapshot else None
    if snap is None:
        # Sem snapshot (a execução foi apagada): só o modelo registrado diz algo.
        if not recorded_models:
            return "nao_classificado"
        return "claude" if all(is_anthropic_model(model) for model in recorded_models) else "openrouter"
    fallback = attempt_index >= 2
    harness = _text(snap.get("fallback_harness" if fallback else "harness")) or "claude"
    if harness == "agy":
        return "gemini_agy"
    if harness == "litellm":
        return "plataforma"
    profile_id = _text(snap.get("fallback_provider_profile_id" if fallback else "provider_profile_id"))
    profile_provider = profile_providers.get(profile_id) if profile_id else None
    if profile_provider in ("anthropic", "openrouter"):
        return "claude" if profile_provider == "anthropic" else "openrouter"
    model = _text(snap.get("fallback_model" if fallback else "model"))
    if model is None and recorded_models:
        model = recorded_models[0]
    return "claude" if model is None or is_anthropic_model(model) else "openrouter"


def _universe(params: Params) -> list[Any]:
    conditions: list[Any] = [
        UsageRecord.project_id == params.project_id,
        UsageRecord.source == UsageSource.CARD,
        UsageRecord.occurred_at >= params.start,
        UsageRecord.occurred_at < params.end,
    ]
    if params.recorded_before is not None:
        conditions.append(UsageRecord.created_at < params.recorded_before)
    return conditions


async def require_project(conn: AsyncConnection, project_id: uuid.UUID) -> None:
    found = await conn.scalar(select(Project.id).where(Project.id == project_id))
    if found is None:
        raise InvalidInput(f"Projeto não encontrado: {project_id}.")


async def load_executions(conn: AsyncConnection, params: Params) -> list[Execution]:
    """As execuções de card do período, em ordem fixa (`occurred_at`, `created_at`, `attempt_index`, `id`)."""
    profiles = {
        str(row.id): row.provider for row in await conn.execute(select(ProviderProfile.id, ProviderProfile.provider))
    }
    models: dict[uuid.UUID, list[str]] = {}
    model_rows = await conn.execute(
        select(UsageRecordModel.usage_record_id, UsageRecordModel.model)
        .join(UsageRecord, UsageRecord.id == UsageRecordModel.usage_record_id)
        .where(*_universe(params))
        .order_by(UsageRecordModel.usage_record_id, UsageRecordModel.model)
    )
    for row in model_rows:
        models.setdefault(row.usage_record_id, []).append(row.model)
    rows = await conn.execute(
        select(
            UsageRecord.id,
            UsageRecord.agent_run_id,
            UsageRecord.attempt_index,
            UsageRecord.occurred_at,
            UsageRecord.created_at,
            UsageRecord.agent_name,
            UsageRecord.stage_key,
            UsageRecord.stage_label,
            UsageRecord.input_tokens,
            UsageRecord.output_tokens,
            UsageRecord.cache_read_tokens,
            UsageRecord.cache_write_tokens,
            UsageRecord.cost_usd,
            UsageRecord.steps_reported,
            UsageRecord.origin_reported,
            UsageRecord.source,
            AgentRun.card_id,
            AgentRun.agent_snapshot,
        )
        .outerjoin(AgentRun, AgentRun.id == UsageRecord.agent_run_id)
        .where(*_universe(params))
        .order_by(UsageRecord.occurred_at, UsageRecord.created_at, UsageRecord.attempt_index, UsageRecord.id)
    )
    return [_execution(row, models.get(row.id, []), profiles) for row in rows]


def _execution(row: Any, recorded_models: list[str], profiles: dict[str, str]) -> Execution:
    source = row.source.value if isinstance(row.source, UsageSource) else str(row.source)
    return Execution(
        id=row.id,
        run_id=row.agent_run_id,
        card_id=row.card_id,
        attempt_index=_count(row.attempt_index) or 1,
        occurred_at=row.occurred_at,
        created_at=row.created_at,
        agent_name=row.agent_name,
        stage_key=row.stage_key,
        stage_label=row.stage_label,
        input_tokens=_count(row.input_tokens),
        output_tokens=_count(row.output_tokens),
        cache_read_tokens=_count(row.cache_read_tokens),
        cache_write_tokens=_count(row.cache_write_tokens),
        cost_usd=Decimal(row.cost_usd) if row.cost_usd is not None else None,
        steps_reported=bool(row.steps_reported),
        origin_reported=bool(row.origin_reported),
        provider=classify_provider(source, _count(row.attempt_index) or 1, row.agent_snapshot, recorded_models, profiles),
    )


# ---------- formatação ----------

CENTS = Decimal("0.01")


def money(value: Decimal) -> str:
    return str(value.quantize(CENTS, rounding=ROUND_HALF_UP))


def percent(part: float, total: float) -> str:
    """`12.3` (uma casa); `0.0` sem total."""
    return f"{(part / total * 100) if total else 0.0:.1f}"


def percentile(values: Sequence[int], rank: int) -> int:
    """Posto mais próximo (`rank` = 50 ou 90): devolve um valor observado; 0 sem valores."""
    if not values:
        return 0
    ordered = sorted(values)
    index = max(0, -(-rank * len(ordered) // 100) - 1)
    return ordered[index]


# ---------- relatório ----------


def provider_totals(executions: Sequence[Execution]) -> list[dict[str, Any]]:
    rows = []
    for key, name in PROVIDERS.items():
        own = [execution for execution in executions if execution.provider == key]
        if not own and key not in ALWAYS_LISTED:
            continue
        costs = [execution.cost_usd for execution in own if execution.cost_usd is not None]
        rows.append(
            {
                "chave": key,
                "nome": name,
                "execucoes": len(own),
                "custo_usd": money(sum(costs, Decimal(0))),
                "sem_custo": len(own) - len(costs),
                "tokens_entrada": sum(execution.total_input for execution in own),
                "tokens_saida": sum(execution.output_tokens for execution in own),
            }
        )
    return rows


def build_report(params: Params, executions: Sequence[Execution]) -> dict[str, Any]:
    """O relatório inteiro como dados (a fonte única do Markdown e do JSON)."""
    costs = [execution.cost_usd for execution in executions if execution.cost_usd is not None]
    report: dict[str, Any] = {
        "projeto": str(params.project_id),
        "periodo": {
            "de": params.date_from.isoformat(),
            "ate": params.date_to.isoformat(),
            "fuso": params.tz,
            "inicio_utc": params.start.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "fim_utc": params.end.strftime("%Y-%m-%dT%H:%M:%SZ"),
        },
        "corte_registrado_antes_de": (
            params.recorded_before.strftime("%Y-%m-%dT%H:%M:%SZ") if params.recorded_before is not None else None
        ),
        "totais": {
            "execucoes": len(executions),
            "custo_usd": money(sum(costs, Decimal(0))),
            "sem_custo": len(executions) - len(costs),
            "tokens_entrada": sum(execution.total_input for execution in executions),
            "tokens_saida": sum(execution.output_tokens for execution in executions),
        },
        "provedores": provider_totals(executions),
        "cobertura": {
            "execucoes": len(executions),
            "com_passos": sum(1 for execution in executions if execution.steps_reported),
            "com_origem": sum(1 for execution in executions if execution.origin_reported),
        },
    }
    return report


def _table(headers: Sequence[str], rows: Sequence[Sequence[Any]]) -> list[str]:
    lines = ["| " + " | ".join(headers) + " |", "|" + "|".join("---" for _ in headers) + "|"]
    lines += ["| " + " | ".join(str(cell) for cell in row) + " |" for row in rows]
    return lines


def render_markdown(report: dict[str, Any]) -> str:
    period = report["periodo"]
    cutoff = report["corte_registrado_antes_de"]
    totals = report["totais"]
    lines = [
        "# Remedição de consumo",
        "",
        f"- Projeto: `{report['projeto']}`",
        f"- Período: {period['de']} a {period['ate']} ({period['fuso']}); UTC {period['inicio_utc']} a {period['fim_utc']}",
        f"- Corte (`--recorded-before`): {cutoff if cutoff else 'sem corte'}",
        "",
        "## Totais",
        "",
        f"- Execuções: {totals['execucoes']}",
        f"- Custo: US$ {totals['custo_usd']} ({totals['sem_custo']} execuções sem custo)",
        f"- Tokens de entrada (entrada + cache lido + cache escrito): {totals['tokens_entrada']}",
        f"- Tokens de saída: {totals['tokens_saida']}",
        "",
        "## Por provedor",
        "",
        *_table(
            ["Provedor", "Execuções", "Custo (US$)", "Tokens de entrada", "Tokens de saída"],
            [
                [row["nome"], row["execucoes"], row["custo_usd"], row["tokens_entrada"], row["tokens_saida"]]
                for row in report["provedores"]
            ],
        ),
        "",
        "## Cobertura da instrumentação",
        "",
        f"- Execuções do período: {report['cobertura']['execucoes']}",
        f"- Com passos registrados: {report['cobertura']['com_passos']}",
        f"- Com origem do passo (principal × subagente): {report['cobertura']['com_origem']}",
    ]
    return "\n".join(lines) + "\n"


def render_json(report: dict[str, Any]) -> str:
    return json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


# ---------- execução ----------


async def run(engine: AsyncEngine, params: Params) -> dict[str, Any]:
    async with open_readonly(engine) as conn:
        await require_project(conn, params.project_id)
        executions = await load_executions(conn, params)
    return build_report(params, executions)


def main(argv: Sequence[str] | None = None, *, engine: AsyncEngine | None = None) -> int:
    """Roda a análise e imprime o relatório. Entrada inválida: 2; falha do banco ou inesperada: 1; stdout só no sucesso.

    `engine` existe para os testes apontarem para o banco deles; sem ele, usa a URL da instância."""
    try:
        params = parse_params(sys.argv[1:] if argv is None else argv)
    except InvalidInput as error:
        print(f"Erro: {error}", file=sys.stderr)
        return EXIT_INVALID_INPUT

    async def go() -> dict[str, Any]:
        own = engine if engine is not None else create_async_engine(get_settings().database_url)
        try:
            return await run(own, params)
        finally:
            if engine is None:
                await own.dispose()

    try:
        report = asyncio.run(go())
        output = render_json(report) if params.output_format == "json" else render_markdown(report)
    except InvalidInput as error:
        print(f"Erro: {error}", file=sys.stderr)
        return EXIT_INVALID_INPUT
    except Exception as error:  # qualquer falha termina sem relatório parcial e sem traceback com dados
        print(f"Erro: a análise falhou ({type(error).__name__}): {error}", file=sys.stderr)
        return EXIT_FAILURE
    sys.stdout.write(output)
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
