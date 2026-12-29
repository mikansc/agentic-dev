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
from collections import defaultdict
from collections.abc import AsyncIterator, Callable, Iterable, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, NoReturn

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, create_async_engine

from app.core.config import get_settings
from app.models import AgentRun, BoardColumn, CardHandoff, KanbanBoard, Project, ProviderProfile, UsageRecord, UsageRecordModel, UsageRecordPromptParts, UsageRecordStep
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
    """Uma conexão cujo banco recusa escritas, numa transação com um instantâneo só para todas as consultas.

    Postgres: `REPEATABLE READ, READ ONLY` (no `READ COMMITTED` padrão, cada consulta veria um instante diferente).
    SQLite: `PRAGMA query_only` e um `BEGIN` explícito (o driver não abre transação para `SELECT`; dentro dela, o
    banco não aceita outro commit até o fim da leitura). Só Core, sem `AsyncSession`: nada é rastreado nem enviado
    por `flush`. A transação termina em rollback."""
    async with engine.connect() as conn:
        dialect = conn.dialect.name
        if dialect == "sqlite":
            await conn.exec_driver_sql("PRAGMA query_only = ON")
            await conn.exec_driver_sql("BEGIN")
        elif dialect == "postgresql":
            await conn.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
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


@dataclass(frozen=True)
class Step:
    """Um turno do modelo (`usage_record_steps`): contadores, ferramentas (nome, alvo) e origem."""

    position: int
    input_tokens: int
    output_tokens: int
    cache_read_tokens: int
    cache_write_tokens: int
    tools: tuple[tuple[str, str | None], ...]
    origin: str | None

    @property
    def total_input(self) -> int:
        return self.input_tokens + self.cache_read_tokens + self.cache_write_tokens

    @property
    def reported(self) -> bool:
        """Falso para o passo não informado pelo provedor: os quatro contadores em 0 (ADR f8e061c6-D6)."""
        return bool(self.input_tokens or self.output_tokens or self.cache_read_tokens or self.cache_write_tokens)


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
    chained_chars: int | None = None
    handoff_chars: int | None = None
    steps: list[Step] = field(default_factory=list)
    # Passos e tokens por origem, só com `origin_reported` (D4); None quando a origem não foi identificada.
    by_origin: dict[str, dict[str, int]] | None = None
    # Tamanhos das partes do prompt (`scheme`, e os caracteres de cada parte); None sem medição (D8).
    prompt_parts: dict[str, int] | None = None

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


async def load_columns(conn: AsyncConnection, project_id: uuid.UUID) -> dict[str, tuple[int, str]]:
    """Chave da coluna → (posição no quadro, nome atual); a menor posição entre os quadros do projeto."""
    found: dict[str, tuple[int, str]] = {}
    rows = await conn.execute(
        select(BoardColumn.key, BoardColumn.position, BoardColumn.name)
        .join(KanbanBoard, KanbanBoard.id == BoardColumn.board_id)
        .where(KanbanBoard.project_id == project_id)
        .order_by(BoardColumn.position, BoardColumn.key, BoardColumn.name)
    )
    for row in rows:
        found.setdefault(row.key, (_count(row.position), row.name))
    return found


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
            UsageRecord.main_steps,
            UsageRecord.subagent_steps,
            *(getattr(UsageRecord, f"{side}_{name}") for side in ORIGIN_SIDES for name in TOKEN_NAMES),
            UsageRecord.source,
            AgentRun.card_id,
            AgentRun.agent_snapshot,
            AgentRun.consumed_handoff_id,
            func.length(AgentRun.chained_input).label("chained_chars"),
        )
        .outerjoin(AgentRun, AgentRun.id == UsageRecord.agent_run_id)
        .where(*_universe(params))
        .order_by(UsageRecord.occurred_at, UsageRecord.created_at, UsageRecord.attempt_index, UsageRecord.id)
    )
    executions = []
    handoff_ids: dict[uuid.UUID, uuid.UUID] = {}
    for record in rows:
        execution = _execution(record, models.get(record.id, []), profiles)
        executions.append(execution)
        if record.consumed_handoff_id is not None:
            handoff_ids[execution.id] = record.consumed_handoff_id
    await _attach_steps(conn, params, executions)
    await _attach_prompt_parts(conn, params, executions)
    await _attach_handoff_chars(conn, executions, handoff_ids)
    return executions


async def _attach_steps(conn: AsyncConnection, params: Params, executions: Sequence[Execution]) -> None:
    """Os passos das execuções com `steps_reported`, em ordem de posição."""
    by_id = {execution.id: execution for execution in executions}
    rows = await conn.execute(
        select(
            UsageRecordStep.usage_record_id,
            UsageRecordStep.position,
            UsageRecordStep.input_tokens,
            UsageRecordStep.output_tokens,
            UsageRecordStep.cache_read_tokens,
            UsageRecordStep.cache_write_tokens,
            UsageRecordStep.tools,
            UsageRecordStep.origin,
        )
        .join(UsageRecord, UsageRecord.id == UsageRecordStep.usage_record_id)
        .where(*_universe(params), UsageRecord.steps_reported.is_(True))
        .order_by(UsageRecordStep.usage_record_id, UsageRecordStep.position)
    )
    for row in rows:
        # Um registro fora do conjunto lido (gravado depois, sem instantâneo) não tem a quem somar: fica de fora.
        if (execution := by_id.get(row.usage_record_id)) is None:
            continue
        execution.steps.append(
            Step(
                position=_count(row.position),
                input_tokens=_count(row.input_tokens),
                output_tokens=_count(row.output_tokens),
                cache_read_tokens=_count(row.cache_read_tokens),
                cache_write_tokens=_count(row.cache_write_tokens),
                tools=_tools(row.tools),
                origin=row.origin if row.origin in ("main", "subagent") else None,
            )
        )


def _tools(raw: Any) -> tuple[tuple[str, str | None], ...]:
    if not isinstance(raw, list):
        return ()
    return tuple(
        (str(tool.get("name") or ""), _text(tool.get("target"))) for tool in raw if isinstance(tool, dict)
    )


async def _attach_handoff_chars(
    conn: AsyncConnection, executions: Sequence[Execution], handoff_ids: dict[uuid.UUID, uuid.UUID]
) -> None:
    """O tamanho, em caracteres, do handoff que cada execução consumiu; só o tamanho sai da leitura."""
    sizes: dict[uuid.UUID, int] = {}
    wanted = sorted(set(handoff_ids.values()), key=str)
    for start in range(0, len(wanted), 500):
        rows = await conn.execute(
            select(CardHandoff.id, CardHandoff.content).where(CardHandoff.id.in_(wanted[start : start + 500]))
        )
        sizes.update({row.id: handoff_chars(row.content) for row in rows})
    for execution in executions:
        handoff_id = handoff_ids.get(execution.id)
        execution.handoff_chars = sizes.get(handoff_id) if handoff_id is not None else None


def handoff_chars(content: Any) -> int:
    """Caracteres de `summary`, `decisions`, `pending` e `risks` somados."""
    if not isinstance(content, dict):
        return 0
    total = 0
    for key in ("summary", "decisions", "pending", "risks"):
        value = content.get(key)
        items = [value] if isinstance(value, str) else value if isinstance(value, list) else []
        total += sum(len(item) for item in items if isinstance(item, str))
    return total


ORIGIN_SIDES = ("main", "subagent")
TOKEN_NAMES = ("input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens")
PROMPT_PARTS: dict[str, str] = {
    "agent": "Agente",
    "card": "Card",
    "epic": "Épico",
    "instructions": "Instruções",
    "handoff": "Handoff",
    "chained": "Saída encadeada",
}
PROMPT_PARTS_V2: dict[str, str] = {
    "agent": "Agente",
    "card": "Card",
    "epic": "Épico",
    "instructions": "Instruções",
    "context": "Contexto",
    "platform_notices": "Avisos da plataforma",
}
ALL_PROMPT_PART_COLS: tuple[str, ...] = (
    "agent", "card", "epic", "instructions", "handoff", "chained", "context", "platform_notices"
)


def prompt_parts_for_scheme(scheme: int) -> dict[str, str]:
    """Rótulos e nomes das partes para cada scheme de `usage_record_prompt_parts`."""
    return PROMPT_PARTS_V2 if scheme == 2 else PROMPT_PARTS


async def _attach_prompt_parts(conn: AsyncConnection, params: Params, executions: Sequence[Execution]) -> None:
    by_id = {execution.id: execution for execution in executions}
    rows = await conn.execute(
        select(
            UsageRecordPromptParts.usage_record_id,
            UsageRecordPromptParts.scheme,
            *(getattr(UsageRecordPromptParts, f"{name}_chars") for name in ALL_PROMPT_PART_COLS),
        )
        .join(UsageRecord, UsageRecord.id == UsageRecordPromptParts.usage_record_id)
        .where(*_universe(params))
    )
    for row in rows:
        if (execution := by_id.get(row.usage_record_id)) is None:
            continue
        scheme = _count(row.scheme)
        schema = prompt_parts_for_scheme(scheme)
        execution.prompt_parts = {
            "scheme": scheme,
            **{name: _count(getattr(row, f"{name}_chars")) for name in schema},
        }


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
        chained_chars=_count(row.chained_chars) or None,
        by_origin=(
            {
                side: {"steps": _count(getattr(row, f"{side}_steps"))}
                | {name: _count(getattr(row, f"{side}_{name}")) for name in TOKEN_NAMES}
                for side in ORIGIN_SIDES
            }
            if row.origin_reported
            else None
        ),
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


# ---------- ferramentas e origem da entrada ----------

FILE_READ_TOOLS = frozenset({"Read", "read_file", "view_file"})
TERMINAL_TOOLS = frozenset({"Bash", "run_command"})
READ_PROGRAMS = ("rtk read", "cat", "sed", "head", "tail", "nl")
PREFIX_PROGRAMS = frozenset({"cd", "export", "pushd"})
SEARCH_TOOLS = frozenset({"Grep", "Glob", "grep_search", "find_by_name", "list_dir"})
SEARCH_PROGRAMS = frozenset({"grep", "rg", "find", "ls", "tree", "fd"})
EDIT_TOOLS = frozenset(
    {
        "Edit", "Write", "MultiEdit", "NotebookEdit", "write_to_file", "write_file", "replace_file_content",
        "multi_replace_file_content", "edit_file",
    }
)
SUBAGENT_TOOLS = frozenset({"Task", "Agent"})
_TRUNCATION_MARK = re.compile(r"\s\(\+\d+\)$")

FIRST = "prompt_inicial"
SUB_FIRST = "prompt_subagente"
TEXT = "texto_modelo"
ORIGINS: dict[str, str] = {
    FIRST: "Prompt inicial",
    SUB_FIRST: "Prompt de subagente",
    "leitura_arquivo": "Leitura de código (ferramenta de arquivo)",
    "leitura_terminal": "Leitura de código (terminal)",
    "cd": "cd (prefixo de comando)",
    "busca": "Busca",
    "edicao": "Edição",
    "subagente": "Subagente (Task)",
    "mcp": "MCP",
    "terminal": "Terminal (outros)",
    "outras": "Outras ferramentas",
    TEXT: "Texto do modelo",
}
READ_ORIGINS = ("leitura_arquivo", "leitura_terminal")

# Uma origem na composição do contexto: categoria e as marcas de releitura de cada método.
Key = tuple[str, bool, bool]


def terminal_program(target: str | None) -> str:
    """O programa de um alvo de comando (`rtk read` conta como um programa só); vazio sem alvo."""
    if not target:
        return ""
    for program in READ_PROGRAMS:
        if target == program or target.startswith(program + " "):
            return program
    words = target.split(" ", 2)
    if words[0] == "rtk" and len(words) > 1:
        return f"rtk {words[1]}"
    return words[0]


def tool_category(name: str, target: str | None) -> str:
    if name in FILE_READ_TOOLS:
        return "leitura_arquivo"
    if name in TERMINAL_TOOLS:
        program = terminal_program(target)
        if program in READ_PROGRAMS:
            return "leitura_terminal"
        if program in PREFIX_PROGRAMS:
            return "cd"
        if program in SEARCH_PROGRAMS or (program.startswith("rtk ") and program[4:] in SEARCH_PROGRAMS | {"grep"}):
            return "busca"
        return "terminal"
    if name in SEARCH_TOOLS:
        return "busca"
    if name in EDIT_TOOLS:
        return "edicao"
    if name in SUBAGENT_TOOLS:
        return "subagente"
    if name.startswith("mcp__"):
        return "mcp"
    return "outras"


def terminal_read_paths(name: str, target: str | None) -> list[str] | None:
    """Os caminhos que uma leitura por terminal gravou no alvo; `[]` sem caminho (só o programa); None se não é leitura."""
    if name not in TERMINAL_TOOLS:
        return None
    program = terminal_program(target)
    if program not in READ_PROGRAMS or target is None:
        return None
    rest = _TRUNCATION_MARK.sub("", target[len(program) :]).replace("(fora do repo)", " ")
    return rest.split()


def input_weights(provider: str) -> tuple[float, float, float]:
    """Pesos de (entrada, cache lido, cache escrito): os de preço da Anthropic no Claude; tokens nos demais."""
    return (1.0, 0.1, 1.25) if provider == "claude" else (1.0, 1.0, 1.0)


def allocate_input(
    steps: Sequence[Step],
    weights: tuple[float, float, float],
    tool_keys: Callable[[Step], list[Key]],
    *,
    subagent: bool = False,
) -> dict[Key, float]:
    """Distribui o consumo de entrada dos turnos de uma pista pelas origens do contexto (runbook, "Origem da entrada").

    `steps` são só os passos informados da pista, em ordem. O crescimento de um turno para o seguinte é das ferramentas
    do turno anterior; uma queda reduz a composição na mesma proporção, e na pista de subagentes abre um subagente."""
    out: dict[Key, float] = defaultdict(float)
    composition: dict[Key, float] = {}
    previous: Step | None = None
    previous_total = 0
    for step in steps:
        total = step.total_input
        if previous is None or (subagent and total < previous_total):
            composition = {(SUB_FIRST if subagent else FIRST, False, False): float(total)}
        elif total >= previous_total:
            keys = tool_keys(previous) or [(TEXT, False, False)]
            for key in keys:
                composition[key] = composition.get(key, 0.0) + (total - previous_total) / len(keys)
        elif previous_total > 0:
            factor = total / previous_total
            composition = {key: value * factor for key, value in composition.items()}
        if total > 0:
            consumed = (
                step.input_tokens * weights[0] + step.cache_read_tokens * weights[1] + step.cache_write_tokens * weights[2]
            )
            for key, value in composition.items():
                out[key] += consumed * value / total
        previous, previous_total = step, total
    return out


def lanes(steps: Iterable[Step]) -> tuple[list[Step], list[Step]]:
    """Os passos informados divididos em pista do principal (ou sem origem) e pista dos subagentes."""
    main: list[Step] = []
    sub: list[Step] = []
    for step in steps:
        if step.reported:
            (sub if step.origin == "subagent" else main).append(step)
    return main, sub


OUTSIDE_REPO = "(fora do repo)"
# Taxas de releitura do estudo da #501 (linha de base): por coluna, e o total (1.916 de 6.492 arquivos).
STUDY_BASELINE = {"todo": "0.1", "doing": "53.1", "review": "56.8", "staging": "49.0"}
STUDY_BASELINE_TOTAL = {"lidos": 6492, "relidos": 1916, "taxa": "29.5"}
NO_COLUMN = "(sem coluna)"


@dataclass
class ReadCounts:
    """Pares (execução, arquivo distinto) lidos e relidos, nos dois métodos."""

    read_files: int = 0
    reread_files: int = 0
    read_all: int = 0
    reread_all: int = 0


@dataclass
class ReadAnalysis:
    """O que uma passada sobre as execuções, em ordem, apura: origem da entrada e releitura."""

    origin: dict[str, dict[Key, float]] = field(default_factory=dict)
    columns: dict[str, ReadCounts] = field(default_factory=dict)
    terminal_reads: int = 0
    terminal_reads_with_path: int = 0
    without_card: int = 0


def file_tool_path(name: str, target: str | None) -> str | None:
    """O arquivo lido por uma ferramenta de arquivo; None sem alvo ou fora do repositório (identidade desconhecida)."""
    if name not in FILE_READ_TOOLS or not target or target == OUTSIDE_REPO:
        return None
    return target.removeprefix("./")


def execution_reads(execution: Execution) -> tuple[set[str], set[str], int, int]:
    """Arquivos distintos lidos por ferramentas de arquivo e por terminal, e as leituras por terminal (total, com caminho).

    Conta as ferramentas de todos os passos: o alvo é informado mesmo quando os tokens do passo não são."""
    by_tool: set[str] = set()
    by_terminal: set[str] = set()
    terminal = with_path = 0
    for step in execution.steps:
        for name, target in step.tools:
            if (path := file_tool_path(name, target)) is not None:
                by_tool.add(path)
            elif (paths := terminal_read_paths(name, target)) is not None:
                terminal += 1
                if paths:
                    with_path += 1
                    by_terminal.update(path.removeprefix("./") for path in paths)
    return by_tool, by_terminal, terminal, with_path


def analyze(executions: Sequence[Execution]) -> ReadAnalysis:
    """Uma passada, na ordem das execuções (por card, a ordem do histórico), para a origem da entrada e a releitura.

    Para cada card, o histórico do período são os arquivos lidos pelas execuções anteriores dele: nos dois métodos
    (só ferramentas de arquivo, e ampliado com a leitura por terminal)."""
    result = ReadAnalysis()
    seen_files: dict[uuid.UUID, set[str]] = {}
    seen_all: dict[uuid.UUID, set[str]] = {}
    for execution in executions:
        before_files = seen_files.get(execution.card_id, set()) if execution.card_id is not None else set()
        before_all = seen_all.get(execution.card_id, set()) if execution.card_id is not None else set()
        by_tool, by_terminal, terminal, with_path = execution_reads(execution)
        all_files = by_tool | by_terminal
        result.terminal_reads += terminal
        result.terminal_reads_with_path += with_path
        if execution.card_id is None:
            result.without_card += 1
        elif by_tool or by_terminal:
            counts = result.columns.setdefault(execution.stage_key or NO_COLUMN, ReadCounts())
            counts.read_files += len(by_tool)
            counts.reread_files += len(by_tool & before_files)
            counts.read_all += len(all_files)
            counts.reread_all += len(all_files & before_all)

        def keys(step: Step, before_files: set[str] = before_files, before_all: set[str] = before_all) -> list[Key]:
            found: list[Key] = []
            for name, target in step.tools:
                category = tool_category(name, target)
                in_files = in_all = False
                if category == "leitura_arquivo" and (path := file_tool_path(name, target)) is not None:
                    in_files, in_all = path in before_files, path in before_all
                elif category == "leitura_terminal" and (paths := terminal_read_paths(name, target)):
                    in_all = all(path.removeprefix("./") in before_all for path in paths)
                found.append((category, in_files, in_all))
            return found

        main, sub = lanes(execution.steps)
        if main or sub:
            acc = result.origin.setdefault(execution.provider, defaultdict(float))
            weights = input_weights(execution.provider)
            for lane, is_sub in ((main, False), (sub, True)):
                for key, value in allocate_input(lane, weights, keys, subagent=is_sub).items():
                    acc[key] += value
        if execution.card_id is not None:
            seen_files.setdefault(execution.card_id, set()).update(by_tool)
            seen_all.setdefault(execution.card_id, set()).update(all_files)
    return result


def origin_rows(by_key: dict[Key, float]) -> list[dict[str, Any]]:
    """As origens de um provedor, em ordem fixa, com valor (arredondado) e percentual do total."""
    by_category: dict[str, float] = defaultdict(float)
    for (category, _, _), value in by_key.items():
        by_category[category] += value
    total = sum(by_category.values())
    return [
        {"origem": key, "nome": name, "valor": round(by_category[key]), "percentual": percent(by_category[key], total)}
        for key, name in ORIGINS.items()
        if by_category.get(key)
    ]


def origin_report(executions: Sequence[Execution], totals: dict[str, dict[Key, float]]) -> dict[str, Any]:
    measured = [execution for execution in executions if any(step.reported for step in execution.steps)]
    providers = []
    for key in PROVIDERS:
        by_key = totals.get(key)
        if not by_key:
            continue
        rows = origin_rows(by_key)
        reading = sum(float(row["percentual"]) for row in rows if row["origem"] in READ_ORIGINS)
        providers.append(
            {
                "chave": key,
                "nome": PROVIDERS[key],
                "unidade": "custo de entrada (unidades de token)" if key == "claude" else "tokens de entrada",
                "total": round(sum(by_key.values())),
                "leitura_de_codigo_percentual": f"{reading:.1f}",
                "origens": rows,
            }
        )
    return {
        "execucoes_medidas": len(measured),
        "execucoes_sem_passos_informados": len(executions) - len(measured),
        "provedores": providers,
    }


# ---------- releitura por card ----------


def rate(reread: int, read: int) -> str:
    return percent(reread, read)


def reread_report(analysis: ReadAnalysis, columns: dict[str, tuple[int, str]]) -> dict[str, Any]:
    """A releitura por coluna nos dois métodos, ao lado da linha de base do estudo, e a parcela da entrada relida."""
    ordered = sorted(analysis.columns, key=lambda key: (columns.get(key, (10**9, ""))[0], key))
    rows = []
    for key in ordered:
        counts = analysis.columns[key]
        rows.append(
            {
                "coluna": key,
                "nome": columns[key][1] if key in columns else key,
                "metodo_arquivos": {
                    "lidos": counts.read_files, "relidos": counts.reread_files,
                    "taxa": rate(counts.reread_files, counts.read_files),
                },
                "metodo_ampliado": {
                    "lidos": counts.read_all, "relidos": counts.reread_all,
                    "taxa": rate(counts.reread_all, counts.read_all),
                },
                "linha_de_base_do_estudo": STUDY_BASELINE.get(key),
            }
        )
    total = ReadCounts(
        sum(c.read_files for c in analysis.columns.values()),
        sum(c.reread_files for c in analysis.columns.values()),
        sum(c.read_all for c in analysis.columns.values()),
        sum(c.reread_all for c in analysis.columns.values()),
    )
    tokens = []
    for key in PROVIDERS:
        by_key = analysis.origin.get(key)
        if not by_key:
            continue
        everything = sum(by_key.values())
        tokens.append(
            {
                "chave": key,
                "nome": PROVIDERS[key],
                "metodo_arquivos_percentual": percent(sum(v for (_, in_files, _), v in by_key.items() if in_files), everything),
                "metodo_ampliado_percentual": percent(sum(v for (_, _, in_all), v in by_key.items() if in_all), everything),
            }
        )
    return {
        "execucoes_sem_card": analysis.without_card,
        "colunas": rows,
        "total": {
            "metodo_arquivos": {
                "lidos": total.read_files, "relidos": total.reread_files, "taxa": rate(total.reread_files, total.read_files),
            },
            "metodo_ampliado": {
                "lidos": total.read_all, "relidos": total.reread_all, "taxa": rate(total.reread_all, total.read_all),
            },
        },
        "linha_de_base_do_estudo": {**STUDY_BASELINE, "total": STUDY_BASELINE_TOTAL},
        "leituras_por_terminal": {
            "total": analysis.terminal_reads,
            "com_caminho": analysis.terminal_reads_with_path,
            "cobertura_percentual": percent(analysis.terminal_reads_with_path, analysis.terminal_reads),
        },
        "entrada_relida": tokens,
    }


# ---------- primeiro turno, saída encadeada e handoff ----------


def first_turn_report(executions: Sequence[Execution]) -> list[dict[str, Any]]:
    rows = []
    for key in PROVIDERS:
        firsts = []
        for execution in executions:
            if execution.provider != key:
                continue
            main, _ = lanes(execution.steps)
            if main:
                firsts.append(main[0])
        if not firsts:
            continue
        sizes = [step.total_input for step in firsts]
        rows.append(
            {
                "chave": key,
                "nome": PROVIDERS[key],
                "execucoes": len(firsts),
                "mediana_tokens": percentile(sizes, 50),
                "p90_tokens": percentile(sizes, 90),
                "mediana_cache_escrito": percentile([step.cache_write_tokens for step in firsts], 50),
            }
        )
    return rows


def size_stats(values: Sequence[int]) -> dict[str, int]:
    return {"mediana": percentile(values, 50), "p90": percentile(values, 90), "maximo": max(values, default=0)}


def chained_report(executions: Sequence[Execution]) -> dict[str, Any]:
    chained = [execution for execution in executions if execution.chained_chars]
    measured = [execution for execution in executions if any(step.reported for step in execution.steps)]
    estimated = sum(
        (execution.chained_chars or 0) / 4 * sum(1 for step in execution.steps if step.reported)
        for execution in measured
    )
    input_total = sum(step.total_input for execution in measured for step in execution.steps if step.reported)
    return {
        "execucoes": len(chained),
        "percentual_das_execucoes": percent(len(chained), len(executions)),
        "caracteres": size_stats([execution.chained_chars or 0 for execution in chained]),
        "percentual_da_entrada_estimado": f"{(estimated / input_total * 100) if input_total else 0.0:.2f}",
    }


def handoff_report(executions: Sequence[Execution]) -> dict[str, Any]:
    consumed = [execution for execution in executions if execution.handoff_chars is not None]
    return {
        "execucoes": len(consumed),
        "percentual_das_execucoes": percent(len(consumed), len(executions)),
        "caracteres": size_stats([execution.handoff_chars or 0 for execution in consumed]),
    }


# ---------- medidas novas: só execuções instrumentadas ----------


def coverage(measured: int, total: int) -> dict[str, Any]:
    """Quantas execuções a medida cobre; sem nenhuma, a medida não existe (“sem chamadas medidas”)."""
    return {"medidas": measured, "execucoes": total, "percentual": percent(measured, total), "medida": measured > 0}


def cost_units(provider: str, tokens: dict[str, int]) -> int:
    """Unidades de preço, exatas (em 1/20 de token de entrada): `input + 0,1 cache lido + 1,25 cache escrito + 5 saída`
    no Claude; soma de tokens nos demais."""
    if provider == "claude":
        return (
            tokens["input_tokens"] * 20 + tokens["cache_read_tokens"] * 2 + tokens["cache_write_tokens"] * 25
            + tokens["output_tokens"] * 100
        )
    return sum(tokens[name] for name in TOKEN_NAMES)


def _origin_row(executions: Sequence[Execution]) -> dict[str, Any]:
    totals = {side: {"steps": 0, **{name: 0 for name in TOKEN_NAMES}} for side in ORIGIN_SIDES}
    cost = {side: Decimal(0) for side in ORIGIN_SIDES}
    for execution in executions:
        assert execution.by_origin is not None
        for side in ORIGIN_SIDES:
            for name, value in execution.by_origin[side].items():
                totals[side][name] += value
        units = {side: cost_units(execution.provider, execution.by_origin[side]) for side in ORIGIN_SIDES}
        if execution.cost_usd is not None and sum(units.values()) > 0:
            for side in ORIGIN_SIDES:
                cost[side] += execution.cost_usd * Decimal(units[side]) / Decimal(sum(units.values()))

    def entry(side: str) -> int:
        return totals[side]["input_tokens"] + totals[side]["cache_read_tokens"] + totals[side]["cache_write_tokens"]

    return {
        "execucoes": len(executions),
        "passos_principal": totals["main"]["steps"],
        "passos_subagentes": totals["subagent"]["steps"],
        "entrada_principal": entry("main"),
        "entrada_subagentes": entry("subagent"),
        "saida_principal": totals["main"]["output_tokens"],
        "saida_subagentes": totals["subagent"]["output_tokens"],
        "percentual_entrada_subagentes": percent(entry("subagent"), entry("main") + entry("subagent")),
        "custo_estimado_principal_usd": money(cost["main"]),
        "custo_estimado_subagentes_usd": money(cost["subagent"]),
    }


def main_vs_subagents_report(executions: Sequence[Execution]) -> dict[str, Any]:
    measured = [execution for execution in executions if execution.by_origin is not None]
    providers = [
        {"chave": key, "nome": PROVIDERS[key], **_origin_row(own)}
        for key in PROVIDERS
        if (own := [execution for execution in measured if execution.provider == key])
    ]
    agents: dict[str, list[Execution]] = defaultdict(list)
    for execution in measured:
        agents[execution.agent_name].append(execution)
    rows = [{"agente": name, **_origin_row(own)} for name, own in agents.items()]
    rows.sort(key=lambda row: (-(row["entrada_principal"] + row["entrada_subagentes"]), row["agente"]))
    return {"cobertura": coverage(len(measured), len(executions)), "provedores": providers, "agentes": rows}


def unreported_steps_report(executions: Sequence[Execution]) -> dict[str, Any]:
    with_steps = [execution for execution in executions if execution.steps]
    providers = []
    for key in PROVIDERS:
        own = [execution for execution in with_steps if execution.provider == key]
        if not own:
            continue
        steps = sum(len(execution.steps) for execution in own)
        unreported = sum(1 for execution in own for step in execution.steps if not step.reported)
        providers.append(
            {
                "chave": key,
                "nome": PROVIDERS[key],
                "execucoes": len(own),
                "passos": steps,
                "passos_nao_informados": unreported,
                "percentual": percent(unreported, steps),
                "execucoes_com_algum": sum(1 for e in own if any(not step.reported for step in e.steps)),
                "execucoes_com_todos": sum(1 for e in own if all(not step.reported for step in e.steps)),
            }
        )
    return {"cobertura": coverage(len(with_steps), len(executions)), "provedores": providers}


def prompt_parts_report(executions: Sequence[Execution]) -> dict[str, Any]:
    measured = [execution for execution in executions if execution.prompt_parts is not None]
    schemes: dict[int, list[dict[str, int]]] = defaultdict(list)
    for execution in measured:
        assert execution.prompt_parts is not None
        schemes[execution.prompt_parts["scheme"]].append(execution.prompt_parts)
    out = []
    for scheme in sorted(schemes):  # cada delimitação é um grupo à parte: nunca misturadas
        own = schemes[scheme]
        schema = prompt_parts_for_scheme(scheme)
        totals = [sum(item.get(name, 0) for name in schema) for item in own]
        grand = sum(totals)
        out.append(
            {
                "scheme": scheme,
                "execucoes": len(own),
                "partes": [
                    {
                        "parte": name,
                        "nome": label,
                        "mediana": percentile([item.get(name, 0) for item in own], 50),
                        "p90": percentile([item.get(name, 0) for item in own], 90),
                        "percentual_do_total": percent(sum(item.get(name, 0) for item in own), grand),
                    }
                    for name, label in schema.items()
                ],
                "total": {"mediana": percentile(totals, 50), "p90": percentile(totals, 90)},
            }
        )
    return {"cobertura": coverage(len(measured), len(executions)), "esquemas": out}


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


def build_report(
    params: Params, executions: Sequence[Execution], columns: dict[str, tuple[int, str]] | None = None
) -> dict[str, Any]:
    """O relatório inteiro como dados (a fonte única do Markdown e do JSON)."""
    costs = [execution.cost_usd for execution in executions if execution.cost_usd is not None]
    analysis = analyze(executions)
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
            "com_partes_do_prompt": sum(1 for execution in executions if execution.prompt_parts is not None),
        },
        "origem_da_entrada": origin_report(executions, analysis.origin),
        "releitura": reread_report(analysis, columns or {}),
        "primeiro_turno": first_turn_report(executions),
        "saida_encadeada": chained_report(executions),
        "handoff_consumido": handoff_report(executions),
        "principal_x_subagentes": main_vs_subagents_report(executions),
        "passos_nao_informados": unreported_steps_report(executions),
        "partes_do_prompt": prompt_parts_report(executions),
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
        f"- Com tamanho das partes do prompt: {report['cobertura']['com_partes_do_prompt']}",
        *_study_markdown(report),
        *_new_markdown(report),
    ]
    return "\n".join(lines) + "\n"


def _reread_markdown(reread: dict[str, Any]) -> list[str]:
    lines = ["", "## Releitura por card", ""]
    rows = []
    for row in reread["colunas"]:
        baseline = row["linha_de_base_do_estudo"]
        rows.append(
            [
                row["nome"],
                row["metodo_arquivos"]["lidos"], row["metodo_arquivos"]["relidos"], row["metodo_arquivos"]["taxa"],
                row["metodo_ampliado"]["lidos"], row["metodo_ampliado"]["relidos"], row["metodo_ampliado"]["taxa"],
                baseline if baseline is not None else "-",
            ]
        )
    total = reread["total"]
    base = reread["linha_de_base_do_estudo"]["total"]
    rows.append(
        [
            "**Total**",
            total["metodo_arquivos"]["lidos"], total["metodo_arquivos"]["relidos"], total["metodo_arquivos"]["taxa"],
            total["metodo_ampliado"]["lidos"], total["metodo_ampliado"]["relidos"], total["metodo_ampliado"]["taxa"],
            f"{base['taxa']} ({base['relidos']} de {base['lidos']})",
        ]
    )
    lines += _table(
        ["Coluna", "Lidos (arquivos)", "Relidos (arquivos)", "% (arquivos)", "Lidos (ampliado)", "Relidos (ampliado)",
         "% (ampliado)", "Linha de base do estudo (%)"],
        rows,
    )
    terminal = reread["leituras_por_terminal"]
    lines += [
        "",
        "Método “arquivos”: só `Read`, `read_file` e `view_file`. Método “ampliado”: também `cat`, `sed`, `head`, "
        "`tail`, `nl` e `rtk read` pelo terminal.",
        f"Leituras por terminal: {terminal['total']}; com caminho registrado: {terminal['com_caminho']} "
        f"({terminal['cobertura_percentual']}%). Sem caminho, a leitura não entra no método ampliado.",
        f"Execuções sem card (execução apagada), fora desta medida: {reread['execucoes_sem_card']}.",
    ]
    if reread["entrada_relida"]:
        lines += [
            "",
            *_table(
                ["Provedor", "Entrada em arquivos relidos, método arquivos (%)", "Método ampliado (%)"],
                [
                    [row["nome"], row["metodo_arquivos_percentual"], row["metodo_ampliado_percentual"]]
                    for row in reread["entrada_relida"]
                ],
            ),
        ]
    return lines


def _coverage_line(cover: dict[str, Any]) -> str:
    if not cover["medida"]:
        return f"Cobertura 0 de {cover['execucoes']} execuções: sem chamadas medidas (medida não disponível)."
    return f"Cobertura: {cover['medidas']} de {cover['execucoes']} execuções ({cover['percentual']}%)."


def _new_markdown(report: dict[str, Any]) -> list[str]:
    split, unreported, parts = report["principal_x_subagentes"], report["passos_nao_informados"], report["partes_do_prompt"]
    lines = ["", "## Principal × subagentes", "", _coverage_line(split["cobertura"])]
    headers = ["Passos (principal)", "Passos (subagentes)", "Entrada (principal)", "Entrada (subagentes)",
               "% entrada subagentes", "Custo estimado principal (US$)", "Custo estimado subagentes (US$)"]

    def cells(row: dict[str, Any]) -> list[Any]:
        return [row["execucoes"], row["passos_principal"], row["passos_subagentes"], row["entrada_principal"],
                row["entrada_subagentes"], row["percentual_entrada_subagentes"], row["custo_estimado_principal_usd"],
                row["custo_estimado_subagentes_usd"]]

    if split["provedores"]:
        lines += ["", *_table(["Provedor", "Execuções", *headers], [[r["nome"], *cells(r)] for r in split["provedores"]])]
        lines += ["", *_table(["Agente", "Execuções", *headers], [[r["agente"], *cells(r)] for r in split["agentes"]])]
    lines += ["", "## Passos não informados pelo provedor", "", _coverage_line(unreported["cobertura"])]
    if unreported["provedores"]:
        lines += [
            "",
            *_table(
                ["Provedor", "Execuções", "Passos", "Não informados", "%", "Execuções com algum", "Execuções com todos"],
                [[r["nome"], r["execucoes"], r["passos"], r["passos_nao_informados"], r["percentual"],
                  r["execucoes_com_algum"], r["execucoes_com_todos"]] for r in unreported["provedores"]],
            ),
        ]
    lines += ["", "## Tamanho das partes do prompt (caracteres)", "", _coverage_line(parts["cobertura"])]
    for scheme in parts["esquemas"]:
        lines += [
            "",
            f"### scheme {scheme['scheme']} ({scheme['execucoes']} execuções; total: mediana {scheme['total']['mediana']}, "
            f"p90 {scheme['total']['p90']})",
            "",
            *_table(
                ["Parte", "Mediana", "p90", "% do total"],
                [[p["nome"], p["mediana"], p["p90"], p["percentual_do_total"]] for p in scheme["partes"]],
            ),
        ]
    return lines


def _study_markdown(report: dict[str, Any]) -> list[str]:
    origin = report["origem_da_entrada"]
    lines = [
        "",
        "## Origem da entrada",
        "",
        f"Execuções com passos informados: {origin['execucoes_medidas']} "
        f"(sem passos informados, ignoradas aqui: {origin['execucoes_sem_passos_informados']}).",
    ]
    if not origin["provedores"]:
        lines += ["", "Sem passos informados no período."]
    for provider in origin["provedores"]:
        lines += [
            "",
            f"### {provider['nome']} ({provider['unidade']}: {provider['total']})",
            "",
            *_table(
                ["Origem", "Valor", "%"],
                [[row["nome"], row["valor"], row["percentual"]] for row in provider["origens"]],
            ),
            "",
            f"Leitura de código (total): {provider['leitura_de_codigo_percentual']}%",
        ]
    lines += _reread_markdown(report["releitura"])
    lines += ["", "## Primeiro turno", ""]
    if report["primeiro_turno"]:
        lines += _table(
            ["Provedor", "Execuções", "Mediana (tokens)", "p90 (tokens)", "Mediana do cache escrito"],
            [
                [row["nome"], row["execucoes"], row["mediana_tokens"], row["p90_tokens"], row["mediana_cache_escrito"]]
                for row in report["primeiro_turno"]
            ],
        )
    else:
        lines.append("Sem passos informados no período.")
    chained, handoff = report["saida_encadeada"], report["handoff_consumido"]
    lines += [
        "",
        "## Saída encadeada",
        "",
        f"- Execuções com saída encadeada: {chained['execucoes']} ({chained['percentual_das_execucoes']}%)",
        f"- Caracteres: mediana {chained['caracteres']['mediana']}, p90 {chained['caracteres']['p90']}, "
        f"máximo {chained['caracteres']['maximo']}",
        f"- Parcela estimada da entrada: {chained['percentual_da_entrada_estimado']}% (4 caracteres por token)",
        "",
        "## Handoff consumido",
        "",
        f"- Execuções que consumiram handoff: {handoff['execucoes']} ({handoff['percentual_das_execucoes']}%)",
        f"- Caracteres: mediana {handoff['caracteres']['mediana']}, p90 {handoff['caracteres']['p90']}, "
        f"máximo {handoff['caracteres']['maximo']}",
    ]
    return lines


def render_json(report: dict[str, Any]) -> str:
    return json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


# ---------- execução ----------


async def run(engine: AsyncEngine, params: Params) -> dict[str, Any]:
    async with open_readonly(engine) as conn:
        await require_project(conn, params.project_id)
        executions = await load_executions(conn, params)
        columns = await load_columns(conn, params.project_id)
    return build_report(params, executions, columns)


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
        # Só a primeira linha: o detalhe de erros de configuração e de banco pode trazer a URL de conexão.
        detail = (str(error).splitlines() or [""])[0][:200]
        print(f"Erro: a análise falhou ({type(error).__name__}): {detail}", file=sys.stderr)
        return EXIT_FAILURE
    sys.stdout.write(output)
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
