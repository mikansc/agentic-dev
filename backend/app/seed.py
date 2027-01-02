"""Popula um banco local com dados de exemplo para testes manuais.

Uso, a partir de `backend/` (com as migrações aplicadas e o `.env` preenchido):

    uv run python -m app.seed            # popula; no-op se o seed já foi aplicado; erro se houver dados
    uv run python -m app.seed --reset    # apaga as tabelas da aplicação e popula de novo
    uv run python -m app.seed --force    # permite um banco que não é local (use com cuidado)
    uv run python -m app.seed --print-secrets  # imprime as credenciais mesmo com --force

O seed recusa um banco que não seja `localhost`, `127.0.0.1`, `::1`, um Unix socket ou SQLite,
a menos que `--force` seja passado: o `--reset` apaga todas as 37 tabelas da aplicação. Ao final
ele imprime o cookie de sessão e os tokens do administrador, mas somente quando o banco é local e
`--force` não foi usado, ou quando `--print-secrets` é passado explicitamente (em banco não local,
junto com `--force`). Se o seed já foi aplicado, use `--reset --print-secrets` para recriá-lo e
exibir as credenciais (`--reset` apaga os dados).
"""

from __future__ import annotations

import argparse
import asyncio
import sys
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any, Literal

from sqlalchemy import func, insert, inspect, select, text
from sqlalchemy.engine import Connection, make_url
from sqlalchemy.exc import ArgumentError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.crypto import encrypt
from app.core.database import Base, db
from app.core.security import generate_personal_token, generate_session_token
from app.models import (
    AgentTag,
    agent_tag_links,
    CARD_GENERATION_TARGET,
    DISCOVER_TARGET,
    DEFAULT_FINAL_KEY,
    DEFAULT_INITIAL_KEY,
    TECHNICAL_TARGET,
    Agent,
    AgentRun,
    AgentRunContext,
    AgentRunLog,
    AgentRunStatus,
    AppSettings,
    AuditEvent,
    AuditEventType,
    BoardColumn,
    CardHandoff,
    CardStatus,
    CardType,
    CloneRequest,
    CloneStatus,
    ColumnRole,
    DEFAULT_COLUMNS,
    DecisionReviewState,
    DiscoverAuthor,
    DiscoverIdea,
    DiscoverIdeaFile,
    DiscoverIdeaLink,
    DiscoverMessage,
    DiscoverMessageKind,
    DiscoverMessageState,
    DiscoverRestart,
    DiscoverTurn,
    DiscoverTurnKind,
    DiscoverTurnStatus,
    Epic,
    EpicArchiveAction,
    EpicArchiveEvent,
    EpicDeletion,
    EpicRepository,
    EpicStatus,
    FeaturePrState,
    GitHubAuthorization,
    HandoffOrigin,
    IdeaKind,
    IdeaStatus,
    KanbanBoard,
    LogStream,
    ModelCatalogEntry,
    ModelHarness,
    Note,
    NoteStatus,
    PersonalAccessToken,
    PipelineScope,
    PipelineStep,
    PrepareAction,
    PrepareStatus,
    Project,
    ProjectRepository,
    ProviderKind,
    ProviderProfile,
    RepoTemplate,
    Runner,
    RunnerRepoStat,
    TaskCard,
    TechDecision,
    TechDecisionVersion,
    TechRound,
    TechRoundKind,
    TokenScope,
    UsageRecord,
    UsageRecordModel,
    UsageRecordPromptParts,
    UsageRecordStep,
    UsageSource,
    UsageState,
    UsageTriage,
    UsageTriageDecision,
    User,
    UserGitHubPat,
    UserRole,
    UserSession,
    UserStatus,
)
from app.models.mixins import utcnow
from app.services import sessions
from app.schemas.context_manifest import ContextManifest
from app.services.agent_presets import CARD_GENERATOR, CARD_PLANNER, PR_WRITER, TECHNICAL_ARCHITECT
from app.services.discover_defaults import DEFAULT_DISCOVER_AGENT, tech_start_message
from app.services.repo_templates import BUILTIN_BLANK_DEFINITION, BUILTIN_BLANK_TEMPLATE_NAME

# O seed é reconhecido pela presença da conta de exemplo da Ana (ver `_is_seeded`).
SEED_MARKER_EMAIL = "ana.souza@example.com"

# Hosts que o seed considera "locais"; `--force` libera qualquer outro.
_LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})

# Validade dos PATs criados pelo seed; nenhum deles deve ficar válido para sempre.
_SEED_TOKEN_TTL = timedelta(days=30)

# Contexto de exemplo registrado numa execução do seed (tabela agent_run_contexts).
CONTEXT_EXAMPLE = "Resumo: endpoint e testes do handoff implementados."

# Ordem de exclusão no `--reset`: dependentes antes das tabelas que eles referenciam.
# Coberta por teste contra `Base.metadata.tables` (ver `tests/test_seed.py`).
RESET_ORDER: tuple[str, ...] = (
    "usage_record_prompt_parts",
    "usage_record_steps",
    "usage_record_models",
    "usage_triages",
    "usage_records",
    "card_handoffs",
    "agent_run_logs",
    "agent_run_contexts",
    "agent_runs",
    "task_cards",
    "tech_decision_versions",
    "tech_decisions",
    "tech_rounds",
    "epic_archive_events",
    "epic_repositories",
    "epics",
    "epic_deletions",
    "discover_restarts",
    "discover_messages",
    "discover_turns",
    "discover_idea_files",
    "discover_idea_links",
    "discover_ideas",
    "notes",
    "pipeline_steps",
    "runner_repo_stats",
    "clone_requests",
    "runners",
    "personal_access_tokens",
    "sessions",
    "github_authorizations",
    "user_github_pats",
    "audit_events",
    "board_columns",
    "kanban_boards",
    "agent_tag_links",
    "agent_tags",
    "agents",
    "project_repositories",
    "projects",
    "app_settings",
    "repo_templates",
    "model_catalog",
    "provider_profiles",
    "users",
)

# Colunas de FK cíclicas (use_alter / auto-referência): anuladas antes de apagar as tabelas.
_RESET_NULLS: tuple[str, ...] = (
    "UPDATE discover_ideas SET active_turn_id = NULL, restart_id = NULL",
    "UPDATE discover_messages SET restart_id = NULL",
    "UPDATE discover_turns SET trigger_message_id = NULL",
    "UPDATE users SET invited_by_id = NULL",
)

# Tabelas cujo conteúdo faz o seed recusar rodar sem `--reset`. Usuário raiz (criado pelo backend no
# primeiro start) e o log de auditoria não contam como "dados".
_DATA_TABLES: tuple[str, ...] = (
    "projects",
    "project_repositories",
    "agents",
    "kanban_boards",
    "epics",
    "task_cards",
    "discover_ideas",
    "runners",
    "model_catalog",
    "provider_profiles",
    "usage_records",
)


class SeedError(RuntimeError):
    """Falha esperada do seed, com uma mensagem que o CLI mostra ao usuário."""


class NonLocalDatabaseError(SeedError):
    """O banco não é local e `--force` não foi passado."""


class ExistingDataError(SeedError):
    """Já existem dados de aplicação; use `--reset`."""


class SchemaNotReadyError(SeedError):
    """O schema não foi criado; rode `uv run alembic upgrade head`."""


@dataclass(frozen=True)
class SeedResult:
    """Resultado de uma execução; os segredos só vêm preenchidos quando o seed criou os dados."""

    status: Literal["created", "already_seeded"]
    counts: dict[str, int]
    admin_email: str
    session_cookie: str | None = None
    personal_token: str | None = None
    read_token: str | None = None
    runner_tokens: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class _MemberSpec:
    email: str
    name: str
    github_login: str
    role: UserRole
    status: UserStatus
    github_id: int | None


_MEMBER_SPECS: tuple[_MemberSpec, ...] = (
    _MemberSpec(
        SEED_MARKER_EMAIL,
        "Ana Souza",
        "ana-souza",
        UserRole.ADMIN,
        UserStatus.ACTIVE,
        90_000_001,
    ),
    _MemberSpec(
        "bruno.lima@example.com",
        "Bruno Lima",
        "bruno-lima",
        UserRole.MEMBER,
        UserStatus.ACTIVE,
        90_000_002,
    ),
    _MemberSpec(
        "carla.mendes@example.com",
        "Carla Mendes",
        "",
        UserRole.MEMBER,
        UserStatus.PENDING,
        None,
    ),
)

_ROOT_GITHUB_ID = 90_000_000
_ROOT_GITHUB_LOGIN = "root-local"

# Mesmo mapa global de auto-avanço gravado em `AppSettings`; os quadros novos o copiam.
_AUTO_ADVANCE: dict[str, bool] = {
    "backlog": False,
    "todo": True,
    "doing": True,
    "review": False,
    "staging": True,
}

_IMPLEMENTER_PROMPT = """Você implementa um card do Kanban neste repositório.

## Entrada

- O card: título, descrição e critérios de aceite.
- O handoff do trabalho já feito no card (resumo, decisões, pendências e riscos), quando houver.
- O repositório, na branch do card.

## Saída

- O código, os testes e a documentação do card, em commits pequenos na branch do card.
- Evidência de qualquer critério de aceite que a exija, publicada no corpo ou em comentário do PR.
- Um resumo do que foi feito, das decisões, das pendências e dos riscos, no handoff.

## Como fazer

1. Leia o handoff e os critérios de aceite do card.
2. Implemente a menor mudança completa que atende ao card: código, testes e documentação que ela exigir.
3. Rode os testes e o mypy da área alterada antes de terminar.
4. Se algum critério de aceite exigir evidência (EXPLAIN, benchmark, medições, contagens ou saídas solicitadas),
   gere a saída no ambiente adequado e publique-a no corpo ou em comentário do PR, com o comando e o ambiente
   usados; nunca cite um caminho em `.agentic-tmp/` como local da evidência.
5. Faça commits pequenos no branch do card e deixe o trabalho pronto para revisão.

Não altere arquivos fora do escopo do card nem faça merge na branch do épico."""

_REVIEWER_PROMPT = """Você revisa o pull request de um card do Kanban.

## Entrada

- O card: título, descrição e critérios de aceite.
- O pull request do card (diff e corpo) e o handoff do trabalho já feito nele.
- O repositório, para leitura.

## Saída

- O veredito da revisão: aprovado, ou o problema registrado no PR com o card devolvido.
- Nenhum arquivo alterado e nenhum commit.

## Como fazer

1. Compare o diff com o objetivo e os critérios de aceite do card e com o handoff.
2. Verifique correção, testes, tipagem e aderência aos padrões do repositório.
3. Se algum critério de aceite exigir evidência (EXPLAIN, benchmark, medições, contagens ou saídas solicitadas),
   confira se a saída está publicada no corpo ou em comentário do PR, com o comando e o ambiente usados; se o
   corpo apenas apontar um caminho em `.agentic-tmp/` como evidência, registre o problema e devolva o card.
4. Se houver problema, registre no PR e devolva o card; se estiver correto, aprove a revisão.

Você é somente leitura: nunca altere arquivos nem faça commits."""

_PRD_KANBAN = """# Kanban com handoffs

## Problema
Ao mover um card entre colunas, quem trabalha no card não sabe o que já foi feito.

## Objetivos
- Registrar um resumo estruturado por coluna.
- Entregar o resumo mais recente a quem trabalhar no card.

## Usuários
Pessoas que operam o Kanban.

## Escopo
- Handoff com resumo, decisões, pendências e riscos.
- Versões imutáveis por coluna.

## Fora de escopo
- Edição colaborativa em tempo real.

## Requisitos
- RF-01: a coluna produtora grava o handoff ao concluir.
- RF-02: a coluna consumidora recebe o handoff mais recente.
- RF-03: o histórico de versões fica disponível no card.

## Critérios de aceite
- [ ] Um card que percorre duas colunas tem dois handoffs.
- [ ] Uma edição humana cria uma nova versão.

## Decisões tomadas
- Handoffs versionados por coluna.

## Questões em aberto
- Nenhuma."""

_PRD_SEARCH = """# Busca global de cards

## Problema
Encontrar um card exige abrir quadro por quadro.

## Objetivos
- Buscar cards de todos os quadros do projeto por título e descrição.

## Usuários
Pessoas que administram vários quadros.

## Escopo
- Campo de busca no topo do projeto.
- Endpoint de busca por projeto.

## Fora de escopo
- Busca em épicos e comentários.

## Requisitos
- RF-10: a busca considera título e descrição.
- US-02: a busca responde em menos de 500 ms.

## Critérios de aceite
- [ ] Um termo presente em outro quadro retorna o card.
- [ ] Digitar rápido não dispara uma chamada por tecla.

## Decisões tomadas
- Debounce de 300 ms no cliente.

## Questões em aberto
- Índice de texto completo ou `LIKE`."""

_PRD_CHECKOUT = """# Checkout em uma etapa

## Problema
O checkout atual tem três telas e perde compradores no caminho.

## Objetivos
- Fechar a compra numa única tela.

## Usuários
Compradores sem cadastro.

## Escopo
- Formulário único de endereço e pagamento.
- Cartão tokenizado.

## Fora de escopo
- Cadastro de conta durante a compra.

## Requisitos
- RF-20: concluir a compra sem criar conta.
- RNF-02: o cartão nunca é armazenado em claro.

## Critérios de aceite
- [ ] A compra termina na mesma página em que começou.
- [ ] O cartão é tokenizado antes de chegar ao backend.

## Decisões tomadas
- Checkout expresso com um formulário.

## Questões em aberto
- Nenhuma."""

_PRD_REPORT = """# Relatório de uso (arquivado)

## Problema
O consumo dos agentes não era visível para os administradores.

## Objetivos
- Mostrar tokens e custo por projeto e agente.

## Usuários
Administradores da instância.

## Escopo
- Painel de consumo com filtros por período.

## Fora de escopo
- Cobrança por projeto.

## Requisitos
- RF-30: somar tokens e custo por projeto.

## Critérios de aceite
- [ ] O painel mostra o custo total do período.

## Decisões tomadas
- Agregação no backend, a partir de `usage_records`.

## Questões em aberto
- Nenhuma."""


@dataclass
class _Context:
    """Identificadores criados na fase de identidade, reutilizados pelas demais fases."""

    root: User
    members: dict[str, User]
    models: dict[str, ModelCatalogEntry]
    session_cookie: str
    personal_token: str
    read_token: str
    runner_tokens: dict[str, str] = field(default_factory=dict)
    projects: dict[str, Project] = field(default_factory=dict)
    boards: dict[str, KanbanBoard] = field(default_factory=dict)
    agents: dict[str, Agent] = field(default_factory=dict)
    epics: dict[str, Epic] = field(default_factory=dict)
    ideas: dict[str, DiscoverIdea] = field(default_factory=dict)
    turns: dict[str, DiscoverTurn] = field(default_factory=dict)
    cards: dict[str, TaskCard] = field(default_factory=dict)
    runs: dict[str, AgentRun] = field(default_factory=dict)

    def agent(self, key: str) -> Agent:
        return self.agents[key]

    def member(self, email: str) -> User:
        return self.members[email]


def is_local_database_url(url: str) -> bool:
    """True para SQLite e para hosts de loopback; um Unix socket (sem host) também é local.

    Usa o mesmo parser da conexão (`make_url`) para que a classificação não divirja do alvo
    para onde o `db.configure` realmente aponta.
    """
    try:
        parsed = make_url(url)
    except (ArgumentError, ValueError):
        # URL malformada: tratada como remota para que a mensagem de erro seja genérica.
        return False
    if parsed.get_backend_name() == "sqlite":
        return True
    if parsed.host and parsed.host.lower() not in _LOCAL_HOSTS:
        return False
    # A query pode redirecionar a conexão mesmo com host local no netloc: `host`/`hostaddr`
    # sobrescrevem o host e `dsn`/`service`/`servicefile` apontam para outro alvo. O asyncpg
    # aceita listas separadas por vírgula nesses parâmetros e tenta os destinos em sequência;
    # só sockets Unix explícitos são aceitos em cada destino (fail-closed).
    redirects: list[Any] = []
    for key, raw in parsed.query.items():
        name = key.lower()
        if name in {"dsn", "service", "servicefile"}:
            return False
        if name in {"host", "hostaddr"}:
            redirects.extend(raw if isinstance(raw, tuple) else (raw,))
    if not redirects:
        return True
    destinations: list[str] = []
    for value in redirects:
        if not isinstance(value, str):
            return False
        destinations.extend(value.split(","))
    return all(destination.startswith("/") for destination in destinations)


def _local_target_allowed(database_url: str, *, force: bool) -> bool:
    """True quando o alvo é local ou quando `--force` autoriza explicitamente um remoto."""
    return force or is_local_database_url(database_url)


def _describe_database_url(url: str) -> str:
    """Descreve o alvo sem credenciais (scheme, host, porta e banco) para mensagens de erro.

    Usa o mesmo parser da conexão (`make_url`) para não confundir usuário, senha e caminho
    com host ou porta; uma URL inválida vira uma descrição genérica.
    """
    try:
        parsed = make_url(url)
    except (ArgumentError, ValueError):
        return "configurado"
    host = parsed.host
    if not host:
        return "configurado"
    # `@` não escapado na senha faz `make_url` anexar o sufixo da senha ao host
    # (ex.: `alice:123@456@db.example.com` vira host `456@db.example.com`). O host real
    # começa depois do último `@`; o trecho anterior nunca vai para a mensagem.
    if "@" in host:
        host = host.rsplit("@", 1)[-1]
    if (
        not host
        or "@" in host
        or "/" in host
        or "?" in host
        or "#" in host
        or any(c.isspace() for c in host)
    ):
        return "configurado"
    database = parsed.database or ""
    if "@" in database or "?" in database or "#" in database or any(c.isspace() for c in database):
        return "configurado"
    scheme = parsed.drivername.split("+", 1)[0]
    authority = f"[{host}]" if ":" in host else host
    if parsed.port is not None:
        authority = f"{authority}:{parsed.port}"
    target = f"{scheme}://{authority}" if scheme else authority
    return f"{target}/{database}" if database else target


async def reset_application_tables(session: AsyncSession) -> None:
    """Apaga todas as tabelas da aplicação, na ordem inversa das dependências."""
    for statement in _RESET_NULLS:
        await session.execute(text(statement))
    for table_name in RESET_ORDER:
        await session.execute(Base.metadata.tables[table_name].delete())
    await session.commit()


async def seed_database(
    session_factory: Callable[[], AsyncSession],
    *,
    database_url: str,
    reset: bool = False,
    force: bool = False,
    root_admin_email: str | None = None,
) -> SeedResult:
    """Aplica o seed (ou apenas valida o estado) e devolve o resultado.

    `session_factory` cria uma `AsyncSession`; o seed abre uma sessão própria e dá commit ao final.
    Levanta `NonLocalDatabaseError`, `SchemaNotReadyError` ou `ExistingDataError` antes de escrever.
    """
    if not _local_target_allowed(database_url, force=force):
        raise NonLocalDatabaseError(
            f"O banco {_describe_database_url(database_url)} não é local. "
            "Use --force se realmente quiser alterá-lo."
        )
    email = (root_admin_email or get_settings().root_admin_email).strip().lower()
    async with session_factory() as session:
        if not await _schema_ready(session):
            raise SchemaNotReadyError("Schema não encontrado; rode `uv run alembic upgrade head` antes do seed.")
        if reset:
            await reset_application_tables(session)
        elif await _is_seeded(session):
            return SeedResult("already_seeded", await _counts(session), email)
        elif await _has_data(session):
            raise ExistingDataError(
                "O banco já tem dados de aplicação. Use --reset para apagá-los e aplicar o seed."
            )
        context = await _seed_identity(session, email)
        await _seed_workspace(session, context)
        await _seed_activity(session, context)
        await session.commit()
        counts = await _counts(session)
        return SeedResult(
            "created",
            counts,
            context.root.email,
            context.session_cookie,
            context.personal_token,
            context.read_token,
            dict(context.runner_tokens),
        )


async def _schema_ready(session: AsyncSession) -> bool:
    connection = await session.connection()

    def has_users(sync_connection: Connection) -> bool:
        return inspect(sync_connection).has_table("users")

    return await connection.run_sync(has_users)


async def _is_seeded(session: AsyncSession) -> bool:
    return await session.scalar(select(User.id).where(User.email == SEED_MARKER_EMAIL)) is not None


async def _has_data(session: AsyncSession) -> bool:
    for table_name in _DATA_TABLES:
        table = Base.metadata.tables[table_name]
        count = await session.scalar(select(func.count()).select_from(table))
        if count:
            return True
    return False


async def _counts(session: AsyncSession) -> dict[str, int]:
    counts: dict[str, int] = {}
    for table_name in Base.metadata.tables:
        table = Base.metadata.tables[table_name]
        counts[table_name] = int(await session.scalar(select(func.count()).select_from(table)) or 0)
    return counts


async def _seed_identity(session: AsyncSession, email: str) -> _Context:
    """Usuários, sessão, tokens, autorização GitHub, auditoria, perfis, modelos e configurações."""
    now = utcnow()
    root = await _ensure_root(session, email, now)
    members = await _ensure_members(session, root, now)

    cookie = await sessions.create(session, root.id, "seed")
    password_token, password_digest, password_prefix = generate_personal_token()
    session.add(
        PersonalAccessToken(
            owner_id=root.id,
            name="Seed admin (write)",
            scope=TokenScope.WRITE,
            token_hash=password_digest,
            token_prefix=password_prefix,
            created_at=now,
            updated_at=now,
            last_used_at=now,
            expires_at=now + _SEED_TOKEN_TTL,
        )
    )
    read_token, read_digest, read_prefix = generate_personal_token()
    session.add(
        PersonalAccessToken(
            owner_id=members[SEED_MARKER_EMAIL].id,
            name="Seed reader (MCP)",
            scope=TokenScope.READ,
            token_hash=read_digest,
            token_prefix=read_prefix,
            created_at=now,
            updated_at=now,
            last_used_at=now,
            expires_at=now + _SEED_TOKEN_TTL,
        )
    )
    session.add(
        GitHubAuthorization(
            user_id=root.id,
            access_token_enc=encrypt("ghu_seed_access_token"),
            access_expires_at=now + timedelta(days=365),
            refresh_token_enc=encrypt("ghr_seed_refresh_token"),
            refresh_expires_at=now + timedelta(days=365),
            updated_at=now,
        )
    )
    session.add(
        UserGitHubPat(
            user_id=root.id,
            token_enc=encrypt("ghp_seed_personal_token"),
            token_type="classic",
            github_login=_ROOT_GITHUB_LOGIN,
            scopes="repo",
            created_at=now,
            updated_at=now,
        )
    )

    anthropic_profile = ProviderProfile(
        name="Anthropic (seed)",
        provider=ProviderKind.ANTHROPIC.value,
        base_url=None,
        token_encrypted=encrypt("sk-ant-seed-placeholder"),
    )
    deepseek_profile = ProviderProfile(
        name="DeepSeek (seed)",
        provider=ProviderKind.DEEPSEEK.value,
        base_url="https://api.deepseek.com",
        token_encrypted=encrypt("sk-deepseek-seed-placeholder"),
    )
    session.add_all([anthropic_profile, deepseek_profile])
    await session.flush()

    sonnet = ModelCatalogEntry(
        title="Claude Sonnet 5.5 (seed)",
        identifier="claude-sonnet-5-5",
        harness=ModelHarness.CLAUDE.value,
        provider_profile_id=anthropic_profile.id,
        input_price_per_mtok=3,
        output_price_per_mtok=15,
        available_efforts=["low", "medium", "high", "xhigh", "max"],
    )
    haiku = ModelCatalogEntry(
        title="Claude Haiku 5.5 (seed)",
        identifier="claude-haiku-5-5",
        harness=ModelHarness.CLAUDE.value,
        provider_profile_id=anthropic_profile.id,
        input_price_per_mtok=1,
        output_price_per_mtok=5,
        available_efforts=["low", "medium", "high"],
    )
    deepseek = ModelCatalogEntry(
        title="DeepSeek V4 (seed)",
        identifier="deepseek/deepseek-v4",
        harness=ModelHarness.LITELLM.value,
        provider_profile_id=deepseek_profile.id,
        input_price_per_mtok=Decimal("0.28"),
        output_price_per_mtok=Decimal("0.42"),
        available_efforts=[],
    )
    agy = ModelCatalogEntry(
        title="Antigravity padrão (seed)",
        identifier="antigravity-default",
        harness=ModelHarness.AGY.value,
        provider_profile_id=None,
        input_price_per_mtok=None,
        output_price_per_mtok=None,
        available_efforts=["low", "medium", "high", "xhigh", "max"],
    )
    session.add_all([sonnet, haiku, deepseek, agy])
    await session.flush()

    settings_row = await session.get(AppSettings, 1)
    if settings_row is None:
        settings_row = AppSettings(id=1)
        session.add(settings_row)
    settings_row.instance_name = None
    settings_row.new_project_auto_advance = {
        "backlog": False,
        "todo": True,
        "doing": True,
        "review": False,
        "staging": True,
    }
    if (
        await session.scalar(
            select(RepoTemplate.id).where(RepoTemplate.name == BUILTIN_BLANK_TEMPLATE_NAME)
        )
        is None
    ):
        session.add(
            RepoTemplate(
                name=BUILTIN_BLANK_TEMPLATE_NAME,
                description="Template inicial em branco com estrutura base do repositório.",
                is_builtin=True,
                definition=BUILTIN_BLANK_DEFINITION.model_dump(),
            )
        )
    settings_row.structured_output_model_id = sonnet.id

    session.add_all(
        [
            AuditEvent(
                type=AuditEventType.ROOT_CREATED,
                target_id=root.id,
                details={"email": root.email, "seed": True},
                created_at=now,
            ),
            *[
                AuditEvent(
                    type=AuditEventType.USER_CREATED,
                    actor_id=root.id,
                    target_id=member.id,
                    details={"role": member.role.value, "seed": True},
                    created_at=now,
                )
                for member in members.values()
            ],
            AuditEvent(
                type=AuditEventType.LOGIN,
                actor_id=root.id,
                target_id=root.id,
                github_login=root.github_login,
                created_at=now,
            ),
        ]
    )
    await session.flush()
    return _Context(
        root=root,
        members=members,
        models={"sonnet": sonnet, "haiku": haiku, "deepseek": deepseek, "agy": agy},
        session_cookie=cookie,
        personal_token=password_token,
        read_token=read_token,
    )


async def _ensure_root(session: AsyncSession, email: str, now: datetime) -> User:
    root = await session.scalar(select(User).where(User.is_root.is_(True)))
    if root is None:
        root = await session.scalar(select(User).where(User.email == email))
        if root is not None:
            root.role = UserRole.ADMIN
            root.is_root = True
    if root is None:
        root = User(
            email=email,
            role=UserRole.ADMIN,
            status=UserStatus.ACTIVE,
            is_root=True,
            github_id=_ROOT_GITHUB_ID,
            github_login=_ROOT_GITHUB_LOGIN,
            name="Administrador local",
        )
        session.add(root)
    else:
        if root.status != UserStatus.ACTIVE:
            root.status = UserStatus.ACTIVE
        if root.github_id is None:
            root.github_id = _ROOT_GITHUB_ID
        if root.github_login is None:
            root.github_login = _ROOT_GITHUB_LOGIN
        if root.name is None:
            root.name = "Administrador local"
        if root.role != UserRole.ADMIN:
            root.role = UserRole.ADMIN
    root.last_login_at = now
    await session.flush()
    return root


async def _ensure_members(session: AsyncSession, root: User, now: datetime) -> dict[str, User]:
    members: dict[str, User] = {}
    for spec in _MEMBER_SPECS:
        existing = await session.scalar(select(User).where(User.email == spec.email))
        if existing is not None:
            members[spec.email] = existing
            continue
        member = User(
            email=spec.email,
            role=spec.role,
            status=spec.status,
            github_login=spec.github_login or None,
            github_id=spec.github_id,
            name=spec.name,
            invited_by_id=root.id,
            last_login_at=now if spec.status == UserStatus.ACTIVE else None,
        )
        session.add(member)
        members[spec.email] = member
    await session.flush()
    # Não cria contas duplicadas quando o e-mail do root coincide com o de um membro de exemplo.
    if root.email in members:
        members[root.email] = root
    return members


async def _seed_workspace(session: AsyncSession, context: _Context) -> None:
    """Projetos, quadros, agentes, pipelines, épicos, decisões técnicas e conversas de Discover."""
    now = utcnow()
    project_a = Project(
        name="Agentic Dev Exemplo",
        description="Projeto de exemplo para exercitar o fluxo completo de épicos e cards.",
    )
    project_b = Project(
        name="Loja Virtual Exemplo",
        description="Segundo projeto, com outro quadro e um épico já concluído.",
    )
    session.add_all([project_a, project_b])
    await session.flush()
    session.add_all(
        [
            ProjectRepository(
                project_id=project_a.id,
                repo_url="https://github.com/acme/agentic-dev",
                repo_slug="acme/agentic-dev",
                default_branch="main",
                worktree_setup_command="uv sync --locked",
                adr_dir="docs/adr",
                position=0,
            ),
            ProjectRepository(
                project_id=project_b.id,
                repo_url="https://github.com/acme/loja-virtual",
                repo_slug="acme/loja-virtual",
                default_branch="main",
                adr_dir="docs/adr",
                position=0,
            ),
        ]
    )
    context.projects = {"p1": project_a, "p2": project_b}

    boards = {
        "p1-main": KanbanBoard(
            project_id=project_a.id,
            prefix="ADE",
            name="Kanban - Agentic Dev Exemplo",
            description="Entrega dos épicos do produto.",
            is_default=True,
            next_card_number=9,
            columns=_columns(),
        ),
        "p1-bugs": KanbanBoard(
            project_id=project_a.id,
            prefix="ADB",
            name="Kanban - Bugs",
            description="Correções e incidentes do projeto.",
            is_default=False,
            next_card_number=3,
            columns=_columns(),
        ),
        "p2-main": KanbanBoard(
            project_id=project_b.id,
            prefix="LVE",
            name="Kanban - Loja Virtual Exemplo",
            description="Fluxo principal da loja.",
            is_default=True,
            next_card_number=4,
            columns=_columns(),
        ),
    }
    session.add_all(boards.values())
    await session.flush()
    context.boards = boards

    agents = {
        "p1:discover": _agent(
            project_a,
            "Discover",
            DEFAULT_DISCOVER_AGENT.description,
            DEFAULT_DISCOVER_AGENT.prompt,
            can_write=False,
            model_id=context.models["sonnet"].id,
        ),
        "p1:technical": _agent(
            project_a,
            TECHNICAL_ARCHITECT.name,
            TECHNICAL_ARCHITECT.description,
            TECHNICAL_ARCHITECT.prompt,
            can_write=False,
            model_id=context.models["sonnet"].id,
        ),
        "p1:generator": _agent(
            project_a,
            CARD_GENERATOR.name,
            CARD_GENERATOR.description,
            CARD_GENERATOR.prompt,
            can_write=False,
            model_id=context.models["sonnet"].id,
        ),
        "p1:planner": _agent(
            project_a,
            CARD_PLANNER.name,
            CARD_PLANNER.description,
            CARD_PLANNER.prompt,
            can_write=False,
            model_id=context.models["sonnet"].id,
            context_manifest=CARD_PLANNER.context_manifest,
        ),
        "p1:pr-writer": _agent(
            project_a,
            PR_WRITER.name,
            PR_WRITER.description,
            PR_WRITER.prompt,
            can_write=True,
            model_id=context.models["haiku"].id,
            context_manifest=PR_WRITER.context_manifest,
        ),
        "p1:implementer": _agent(
            project_a,
            "Implementador",
            "Implementa o card no branch do épico, com código e testes.",
            _IMPLEMENTER_PROMPT,
            can_write=True,
            model_id=context.models["sonnet"].id,
            effort="high",
        ),
        "p1:reviewer": _agent(
            project_a,
            "Revisor",
            "Revisa o PR do card contra o handoff e os critérios de aceite.",
            _REVIEWER_PROMPT,
            can_write=False,
            model_id=context.models["haiku"].id,
            effort="medium",
        ),
        "p2:discover": _agent(
            project_b,
            "Discover",
            DEFAULT_DISCOVER_AGENT.description,
            DEFAULT_DISCOVER_AGENT.prompt,
            can_write=False,
            model_id=context.models["sonnet"].id,
        ),
        "p2:technical": _agent(
            project_b,
            TECHNICAL_ARCHITECT.name,
            TECHNICAL_ARCHITECT.description,
            TECHNICAL_ARCHITECT.prompt,
            can_write=False,
            model_id=context.models["sonnet"].id,
        ),
        "p2:generator": _agent(
            project_b,
            CARD_GENERATOR.name,
            CARD_GENERATOR.description,
            CARD_GENERATOR.prompt,
            can_write=False,
            model_id=context.models["sonnet"].id,
        ),
        "p2:planner": _agent(
            project_b,
            CARD_PLANNER.name,
            CARD_PLANNER.description,
            CARD_PLANNER.prompt,
            can_write=False,
            model_id=context.models["sonnet"].id,
            context_manifest=CARD_PLANNER.context_manifest,
        ),
        "p2:pr-writer": _agent(
            project_b,
            PR_WRITER.name,
            PR_WRITER.description,
            PR_WRITER.prompt,
            can_write=True,
            model_id=context.models["haiku"].id,
            context_manifest=PR_WRITER.context_manifest,
        ),
        "p2:implementer": _agent(
            project_b,
            "Implementador",
            "Implementa o card no branch do épico, com código e testes.",
            _IMPLEMENTER_PROMPT,
            can_write=True,
            model_id=context.models["sonnet"].id,
            effort="high",
        ),
        "p2:reviewer": _agent(
            project_b,
            "Revisor",
            "Revisa o PR do card contra o handoff e os critérios de aceite.",
            _REVIEWER_PROMPT,
            can_write=False,
            model_id=context.models["haiku"].id,
            effort="medium",
        ),
    }
    session.add_all(agents.values())
    await session.flush()
    context.agents = agents

    # Catálogo global de tags de exemplo (épico b88e5fc2): uma em uso e outra livre.
    tag_review = AgentTag(name="Revisão", name_key="revisao", color="violet")
    tag_unused = AgentTag(name="Experimental", name_key="experimental", color="coral")
    session.add_all([tag_review, tag_unused])
    await session.flush()
    await session.execute(
        insert(agent_tag_links).values(agent_id=agents["p1:reviewer"].id, tag_id=tag_review.id)
    )

    session.add_all(
        [
            # Pipelines de projeto: um agente em cada etapa de nível de projeto.
            PipelineStep(
                project_id=project_a.id,
                scope=PipelineScope.DISCOVER,
                target=DISCOVER_TARGET,
                position=0,
                agent_id=agents["p1:discover"].id,
            ),
            PipelineStep(
                project_id=project_a.id,
                scope=PipelineScope.TECHNICAL,
                target=TECHNICAL_TARGET,
                position=0,
                agent_id=agents["p1:technical"].id,
            ),
            PipelineStep(
                project_id=project_a.id,
                scope=PipelineScope.CARD_GENERATION,
                target=CARD_GENERATION_TARGET,
                position=0,
                agent_id=agents["p1:generator"].id,
            ),
            PipelineStep(
                project_id=project_b.id,
                scope=PipelineScope.DISCOVER,
                target=DISCOVER_TARGET,
                position=0,
                agent_id=agents["p2:discover"].id,
            ),
            PipelineStep(
                project_id=project_b.id,
                scope=PipelineScope.TECHNICAL,
                target=TECHNICAL_TARGET,
                position=0,
                agent_id=agents["p2:technical"].id,
            ),
            PipelineStep(
                project_id=project_b.id,
                scope=PipelineScope.CARD_GENERATION,
                target=CARD_GENERATION_TARGET,
                position=0,
                agent_id=agents["p2:generator"].id,
            ),
            # Pipelines de coluna: quem roda ao entrar em cada coluna.
            PipelineStep(
                project_id=project_a.id,
                board_id=boards["p1-main"].id,
                scope=PipelineScope.COLUMN,
                target="todo",
                position=0,
                agent_id=agents["p1:implementer"].id,
            ),
            PipelineStep(
                project_id=project_a.id,
                board_id=boards["p1-main"].id,
                scope=PipelineScope.COLUMN,
                target="review",
                position=0,
                agent_id=agents["p1:reviewer"].id,
            ),
            PipelineStep(
                project_id=project_a.id,
                board_id=boards["p1-bugs"].id,
                scope=PipelineScope.COLUMN,
                target="doing",
                position=0,
                agent_id=agents["p1:implementer"].id,
            ),
            PipelineStep(
                project_id=project_b.id,
                board_id=boards["p2-main"].id,
                scope=PipelineScope.COLUMN,
                target="todo",
                position=0,
                agent_id=agents["p2:implementer"].id,
            ),
            PipelineStep(
                project_id=project_b.id,
                board_id=boards["p2-main"].id,
                scope=PipelineScope.COLUMN,
                target="review",
                position=0,
                agent_id=agents["p2:reviewer"].id,
            ),
        ]
    )

    ana = context.member(SEED_MARKER_EMAIL)
    epics = {
        "e1": Epic(
            project_id=project_a.id,
            title="Kanban com handoffs",
            objective="Permitir que uma coluna deixe um resumo estruturado para a próxima.",
            status=EpicStatus.EXECUTING,
            requested_by_id=ana.id,
            prd=_PRD_KANBAN,
            prd_approved_at=now - timedelta(days=20),
            prd_approved_by_id=ana.id,
            technical_summary="Handoffs versionados por coluna, validados no backend.",
            technical_revision=2,
            approved_at=now - timedelta(days=18),
            approved_by_id=ana.id,
            approved_revision=2,
            target_board_id=boards["p1-main"].id,
            feature_branch="epic/kanban-handoffs",
            cards_generated_revision=2,
        ),
        "e2": Epic(
            project_id=project_a.id,
            title="Busca global de cards",
            objective="Encontrar cards de qualquer quadro por título e descrição.",
            status=EpicStatus.PREPARING,
            requested_by_id=context.member("bruno.lima@example.com").id,
            prd=_PRD_SEARCH,
            prd_approved_at=now - timedelta(days=6),
            prd_approved_by_id=ana.id,
            technical_summary="Índice único por projeto, com debounce no cliente.",
            technical_revision=1,
            approved_at=now - timedelta(days=4),
            approved_by_id=ana.id,
            approved_revision=1,
            target_board_id=boards["p1-main"].id,
            feature_branch="epic/busca-global",
        ),
        "e3": Epic(
            project_id=project_b.id,
            title="Checkout em uma etapa",
            objective="Fechar a compra sem cadastro, com pagamento e endereço na mesma tela.",
            status=EpicStatus.COMPLETED,
            requested_by_id=context.member("bruno.lima@example.com").id,
            prd=_PRD_CHECKOUT,
            prd_approved_at=now - timedelta(days=60),
            prd_approved_by_id=ana.id,
            technical_summary="Checkout expresso com um único formulário e cartão tokenizado.",
            technical_revision=1,
            approved_at=now - timedelta(days=55),
            approved_by_id=ana.id,
            approved_revision=1,
            target_board_id=boards["p2-main"].id,
            feature_branch="epic/checkout-expresso",
            completed_at=now - timedelta(days=30),
        ),
        "e4": Epic(
            project_id=project_a.id,
            title="Relatório de uso (arquivado)",
            objective="Exemplo de épico concluído e arquivado, com o relatório congelado.",
            status=EpicStatus.COMPLETED,
            requested_by_id=ana.id,
            prd=_PRD_REPORT,
            prd_approved_at=now - timedelta(days=90),
            prd_approved_by_id=ana.id,
            technical_summary="Relatório gerado a partir dos registros de consumo.",
            technical_revision=1,
            approved_at=now - timedelta(days=88),
            approved_by_id=ana.id,
            approved_revision=1,
            target_board_id=boards["p1-main"].id,
            feature_branch="epic/relatorio-uso",
            completed_at=now - timedelta(days=40),
            archived_at=now - timedelta(days=35),
            archived_by=context.root.github_login,
            archived_by_id=context.root.id,
            archive_reason="Exemplo de arquivamento para a tela de épicos arquivados.",
            report_snapshot={"summary": "Relatório de uso entregue.", "cards": 2},
        ),
    }
    session.add_all(epics.values())
    await session.flush()
    context.epics = epics
    # Each prepared epic has its branch and feature PR in the project's repository (epic 1e9a218d, D11).
    links = {link.project_id: link for link in (await session.scalars(select(ProjectRepository))).all()}
    feature_prs: dict[str, tuple[PrepareStatus, PrepareAction, str | None, FeaturePrState | None]] = {
        "e1": (PrepareStatus.DONE, PrepareAction.PREPARE, "https://github.com/acme/agentic-dev/pull/42", FeaturePrState.OPEN),
        "e2": (PrepareStatus.PENDING, PrepareAction.UPDATE_ADRS, None, None),
        "e3": (PrepareStatus.DONE, PrepareAction.PREPARE, "https://github.com/acme/loja-virtual/pull/17", FeaturePrState.MERGED),
        "e4": (PrepareStatus.DONE, PrepareAction.PREPARE, None, FeaturePrState.MERGED),
    }
    for key, (status, action, pr_url, pr_state) in feature_prs.items():
        epic = epics[key]
        session.add(
            EpicRepository(
                epic_id=epic.id,
                repository_id=links[epic.project_id].id,
                position=links[epic.project_id].position,
                prepare_status=status,
                prepare_action=action,
                prepared_revision=epic.approved_revision,
                feature_pr_url=pr_url,
                feature_pr_state=pr_state,
                attempts=1 if status == PrepareStatus.DONE else 0,
            )
        )

    rounds = {
        "r1": TechRound(
            epic_id=epics["e1"].id,
            kind=TechRoundKind.INITIAL,
            seq=1,
            scope=[],
            changed_outside_scope=[],
            started_at=now - timedelta(days=19),
            started_by_id=ana.id,
            closed_at=now - timedelta(days=18),
            summary_snapshot="Primeira versão do refinamento técnico.",
        ),
        "r2": TechRound(
            epic_id=epics["e1"].id,
            kind=TechRoundKind.REVIEW,
            seq=2,
            scope=[{"key": "D1", "comment": "Preferir WebSocket em vez de polling."}],
            changed_outside_scope=[],
            started_at=now - timedelta(days=17),
            started_by_id=ana.id,
            closed_at=now - timedelta(days=16),
            summary_snapshot="Rodada de revisão da decisão de transporte.",
        ),
        "r3": TechRound(
            epic_id=epics["e2"].id,
            kind=TechRoundKind.INITIAL,
            seq=1,
            scope=[],
            changed_outside_scope=[],
            started_at=now - timedelta(days=5),
            started_by_id=ana.id,
            closed_at=now - timedelta(days=4),
            summary_snapshot="Busca com índice no projeto e debounce no cliente.",
        ),
    }
    session.add_all(rounds.values())
    await session.flush()

    decisions = {
        "e1-d1": TechDecision(
            epic_id=epics["e1"].id,
            key="D1",
            position=0,
            current_version=2,
            review_state=DecisionReviewState.APPROVED,
            changed_in_round_seq=2,
        ),
        "e1-d2": TechDecision(
            epic_id=epics["e1"].id,
            key="D2",
            position=1,
            current_version=1,
            review_state=DecisionReviewState.APPROVED,
        ),
        "e1-d3": TechDecision(
            epic_id=epics["e1"].id,
            key="D3",
            position=2,
            current_version=1,
            review_state=DecisionReviewState.REVIEW,
            review_comment="A paginação pode ficar para um card separado.",
        ),
        "e2-d1": TechDecision(
            epic_id=epics["e2"].id,
            key="D1",
            position=0,
            current_version=1,
            review_state=DecisionReviewState.APPROVED,
        ),
    }
    session.add_all(decisions.values())
    await session.flush()

    versions = [
        TechDecisionVersion(
            decision_id=decisions["e1-d1"].id,
            version=1,
            round_id=rounds["r1"].id,
            title="Atualizações por polling",
            description="O cliente consultava o servidor a cada 10 segundos.",
            requirement_refs=["RF-01"],
            cross_cutting=False,
            tradeoffs="Simples, mas com latência e carga desnecessária.",
            impacts="frontend/src/api e o endpoint de listagem de cards.",
            created_at=now - timedelta(days=19),
        ),
        TechDecisionVersion(
            decision_id=decisions["e1-d1"].id,
            version=2,
            round_id=rounds["r2"].id,
            title="Atualizações por WebSocket",
            description="O servidor empurra as mudanças de cards pelo canal já aberto.",
            requirement_refs=["RF-01", "RNF-01"],
            tradeoffs="Mais complexo que polling; elimina a espera entre colunas.",
            impacts="app/services/connection_manager.py e o hook de WebSocket no frontend.",
            adr="# ADR-0001: WebSocket para o Kanban\n\n## Contexto\nPolling gerava atraso.\n",
            created_at=now - timedelta(days=17),
        ),
        TechDecisionVersion(
            decision_id=decisions["e1-d2"].id,
            version=1,
            round_id=rounds["r1"].id,
            title="Filtro no cliente",
            description="Os cards já vêm no payload do quadro e são filtrados na interface.",
            requirement_refs=["RF-02"],
            cross_cutting=False,
            tradeoffs="Menos chamadas, mas o payload cresce com o quadro.",
            impacts="frontend/src/components/Board.",
            created_at=now - timedelta(days=19),
        ),
        TechDecisionVersion(
            decision_id=decisions["e1-d3"].id,
            version=1,
            round_id=rounds["r1"].id,
            title="Paginação de cards arquivados",
            description="Os cards arquivados são paginados no backend.",
            requirement_refs=["RF-03"],
            cross_cutting=False,
            tradeoffs="Mais um endpoint; evita carregar o histórico inteiro.",
            impacts="app/api/cards.py e o painel de arquivados.",
            created_at=now - timedelta(days=19),
        ),
        TechDecisionVersion(
            decision_id=decisions["e2-d1"].id,
            version=1,
            round_id=rounds["r3"].id,
            title="Debounce no cliente",
            description="A busca espera 300 ms após a última tecla antes de chamar a API.",
            requirement_refs=["RF-10", "US-02"],
            cross_cutting=False,
            tradeoffs="Uma chamada por pausa em vez de uma por tecla.",
            impacts="frontend/src/components/SearchField.",
            created_at=now - timedelta(days=5),
        ),
    ]
    session.add_all(versions)

    session.add_all(
        [
            EpicArchiveEvent(
                epic_id=epics["e4"].id,
                action=EpicArchiveAction.ARCHIVE,
                reason=epics["e4"].archive_reason,
                actor=context.root.github_login or context.root.email,
                actor_id=context.root.id,
                status=EpicStatus.COMPLETED.value,
                created_at=now - timedelta(days=35),
            ),
            EpicDeletion(
                epic_id=uuid.uuid4(),
                project_id=project_b.id,
                title="Relatório antigo (exemplo)",
                deleted_by=ana.name or ana.email,
                deleted_by_id=ana.id,
                deleted_at=now - timedelta(days=50),
            ),
        ]
    )

    await _seed_discover(session, context, now)


async def _seed_discover(session: AsyncSession, context: _Context, now: datetime) -> None:
    """Conversas de Discover: refinamento em andamento, PRD fechado, técnico e recomeço."""
    ana = context.member(SEED_MARKER_EMAIL)
    bruno = context.member("bruno.lima@example.com")

    refining = DiscoverIdea(
        project_id=context.projects["p1"].id,
        kind=IdeaKind.PRODUCT,
        title="Melhorar o onboarding",
        initial_text="Quero que quem chega pela primeira vez entenda o fluxo sem ler a documentação.",
        status=IdeaStatus.REFINING,
        created_by_id=ana.id,
        agent_session_id="sess-seed-onboarding",
    )
    session.add(refining)
    await session.flush()
    refining_messages = [
        DiscoverMessage(
            idea_id=refining.id,
            seq=1,
            author=DiscoverAuthor.USER,
            kind=DiscoverMessageKind.TEXT,
            body="Quero que quem chega pela primeira vez entenda o fluxo sem ler a documentação.",
            created_at=now - timedelta(days=2),
        ),
        DiscoverMessage(
            idea_id=refining.id,
            seq=2,
            author=DiscoverAuthor.AGENT,
            kind=DiscoverMessageKind.QUESTIONS,
            body="Antes de propor o fluxo, preciso de duas decisões.",
            payload={
                "questions": [
                    {
                        "question": "O onboarding deve ser um tour guiado ou uma tela de exemplo?",
                        "header": "Formato",
                        "multiSelect": False,
                        "options": [
                            {"label": "Tour guiado", "description": "Passo a passo sobre a interface.", "recommended": True},
                            {"label": "Projeto de exemplo", "description": "Dados prontos para explorar."},
                        ],
                    }
                ],
                "answered": False,
            },
            state=DiscoverMessageState.NORMAL,
            created_at=now - timedelta(days=2),
        ),
    ]
    session.add_all(refining_messages)
    await session.flush()
    refining_turn = await _turn(
        session,
        context,
        refining,
        "p1:discover",
        kind=DiscoverTurnKind.CHAT,
        trigger=refining_messages[0],
        requested_by=ana,
        output='{"type":"questions","text":"Antes de propor o fluxo, preciso de duas decisões."}',
        started_at=now - timedelta(days=2),
    )
    refining_messages[0].turn_id = refining_turn.id
    refining_messages[1].turn_id = refining_turn.id

    closed = DiscoverIdea(
        project_id=context.projects["p1"].id,
        kind=IdeaKind.PRODUCT,
        title="Kanban com handoffs",
        initial_text="As colunas deveriam trocar um resumo do que foi feito.",
        status=IdeaStatus.CLOSED,
        created_by_id=ana.id,
        agent_session_id="sess-seed-handoffs",
        epic_id=context.epics["e1"].id,
        draft_title=context.epics["e1"].title,
        draft_objective=context.epics["e1"].objective,
        draft_prd=_PRD_KANBAN,
        drafted_at=now - timedelta(days=21),
        closed_at=now - timedelta(days=20),
    )
    session.add(closed)
    await session.flush()
    closed_messages = [
        DiscoverMessage(
            idea_id=closed.id,
            seq=1,
            author=DiscoverAuthor.USER,
            kind=DiscoverMessageKind.TEXT,
            body="As colunas deveriam trocar um resumo do que foi feito.",
            created_at=now - timedelta(days=22),
        ),
        DiscoverMessage(
            idea_id=closed.id,
            seq=2,
            author=DiscoverAuthor.AGENT,
            kind=DiscoverMessageKind.TEXT,
            body="Consolidei a conversa no PRD do épico.",
            created_at=now - timedelta(days=21),
        ),
        DiscoverMessage(
            idea_id=closed.id,
            seq=3,
            author=DiscoverAuthor.SYSTEM,
            kind=DiscoverMessageKind.PRD_STATUS,
            body="PRD aprovado.",
            payload={"status": "closed"},
            created_at=now - timedelta(days=20),
        ),
    ]
    session.add_all(closed_messages)
    await session.flush()
    closed_turn = await _turn(
        session,
        context,
        closed,
        "p1:discover",
        kind=DiscoverTurnKind.CLOSE,
        trigger=closed_messages[0],
        requested_by=ana,
        output='{"type":"prd","title":"Kanban com handoffs","objective":"Resumo entre colunas."}',
        started_at=now - timedelta(days=21),
    )
    for message in closed_messages:
        message.turn_id = closed_turn.id

    technical = DiscoverIdea(
        project_id=context.projects["p1"].id,
        kind=IdeaKind.TECHNICAL,
        title="Refinamento técnico — Kanban com handoffs",
        initial_text=tech_start_message(context.epics["e1"].title, context.epics["e1"].objective),
        status=IdeaStatus.CLOSED,
        created_by_id=ana.id,
        agent_session_id="sess-seed-tech-handoffs",
        epic_id=context.epics["e1"].id,
        closed_at=now - timedelta(days=16),
    )
    session.add(technical)
    await session.flush()
    technical_messages = [
        DiscoverMessage(
            idea_id=technical.id,
            seq=1,
            author=DiscoverAuthor.SYSTEM,
            kind=DiscoverMessageKind.TEXT,
            body=tech_start_message(context.epics["e1"].title, context.epics["e1"].objective),
            created_at=now - timedelta(days=19),
        ),
        DiscoverMessage(
            idea_id=technical.id,
            seq=2,
            author=DiscoverAuthor.AGENT,
            kind=DiscoverMessageKind.TEXT,
            body="O código muda em connection_manager, nos serviços de cards e no frontend.",
            created_at=now - timedelta(days=19),
        ),
        DiscoverMessage(
            idea_id=technical.id,
            seq=3,
            author=DiscoverAuthor.USER,
            kind=DiscoverMessageKind.TEXT,
            body="Prefiro WebSocket a polling.",
            created_at=now - timedelta(days=17),
        ),
    ]
    session.add_all(technical_messages)
    await session.flush()
    technical_turn = await _turn(
        session,
        context,
        technical,
        "p1:technical",
        kind=DiscoverTurnKind.TECH_CLOSE,
        trigger=technical_messages[0],
        requested_by=ana,
        output='{"type":"decisions","summary":"Handoffs por WebSocket.","decisions":[]}',
        started_at=now - timedelta(days=17),
    )
    for message in technical_messages:
        message.turn_id = technical_turn.id

    discarded = DiscoverIdea(
        project_id=context.projects["p2"].id,
        kind=IdeaKind.PRODUCT,
        title="Programa de fidelidade",
        initial_text="Pontos por compra e troca por desconto.",
        status=IdeaStatus.DISCARDED,
        created_by_id=bruno.id,
        discarded_at=now - timedelta(days=12),
    )
    session.add(discarded)

    awaiting = DiscoverIdea(
        project_id=context.projects["p1"].id,
        kind=IdeaKind.PRODUCT,
        title="Atalhos de teclado no quadro",
        initial_text="Quero mover cards entre colunas e abrir o detalhe sem tirar a mão do teclado.",
        status=IdeaStatus.AWAITING,
        created_by_id=bruno.id,
        context_revision=4,
    )
    session.add(awaiting)
    await session.flush()
    for name, content, author in (
        ("atalhos-atuais.md", "# Atalhos atuais\n\n- `?` abre a ajuda\n- `/` foca a busca\n", bruno),
        ("Referencias.markdown", "# Referências\n\nTeclas de outros quadros Kanban para comparar.\n", ana),
    ):
        session.add(
            DiscoverIdeaFile(
                idea_id=awaiting.id,
                name=name,
                name_key=name.casefold(),
                content=content,
                char_count=len(content),
                byte_size=len(content.encode("utf-8")),
                created_by_id=author.id,
                created_at=now - timedelta(hours=3),
            )
        )
    for url, title, description, author in (
        ("https://github.com/mikansc/agentic-dev/issues/12", "Pedido original dos atalhos", None, ana),
        ("http://wiki.interno/produto/atalhos", None, "Página do wiki da equipe sobre teclado.", bruno),
    ):
        session.add(
            DiscoverIdeaLink(
                idea_id=awaiting.id,
                url=url,
                url_key=url,
                title=title,
                description=description,
                created_by_id=author.id,
                created_at=now - timedelta(hours=2),
            )
        )

    restarted = DiscoverIdea(
        project_id=context.projects["p1"].id,
        kind=IdeaKind.TECHNICAL,
        title="Refinamento técnico — Busca global de cards",
        initial_text=tech_start_message(context.epics["e2"].title, context.epics["e2"].objective),
        status=IdeaStatus.REFINING,
        created_by_id=ana.id,
        epic_id=context.epics["e2"].id,
        agent_session_id="sess-seed-tech-search",
    )
    session.add(restarted)
    await session.flush()
    restart_messages = [
        DiscoverMessage(
            idea_id=restarted.id,
            seq=1,
            author=DiscoverAuthor.SYSTEM,
            kind=DiscoverMessageKind.TEXT,
            body=tech_start_message(context.epics["e2"].title, context.epics["e2"].objective),
            created_at=now - timedelta(days=5),
        ),
        DiscoverMessage(
            idea_id=restarted.id,
            seq=2,
            author=DiscoverAuthor.AGENT,
            kind=DiscoverMessageKind.TEXT,
            body="Proposta inicial descartada por um recomeço.",
            created_at=now - timedelta(days=5),
        ),
    ]
    session.add_all(restart_messages)
    await session.flush()
    await _turn(
        session,
        context,
        restarted,
        "p1:technical",
        kind=DiscoverTurnKind.CHAT,
        trigger=restart_messages[0],
        requested_by=ana,
        output='{"type":"text","text":"Proposta inicial."}',
        started_at=now - timedelta(days=5),
    )
    restart = DiscoverRestart(
        idea_id=restarted.id,
        message_id=restart_messages[1].id,
        actor_id=ana.id,
        impact={"messages_count": 1, "draft_discarded": False},
        created_at=now - timedelta(days=5),
    )
    session.add(restart)
    await session.flush()
    restart_messages[1].archived_at = now - timedelta(days=5)
    restart_messages[1].restart_id = restart.id
    restarted.restart_id = restart.id
    restart_messages.append(
        DiscoverMessage(
            idea_id=restarted.id,
            seq=3,
            author=DiscoverAuthor.AGENT,
            kind=DiscoverMessageKind.TEXT,
            body="Recomeçando: a busca fica num endpoint único por projeto.",
            created_at=now - timedelta(days=4),
        )
    )
    session.add(restart_messages[-1])

    context.ideas = {
        "refining": refining,
        "closed": closed,
        "technical": technical,
        "discarded": discarded,
        "restarted": restarted,
    }
    context.turns = {
        "refining": refining_turn,
        "closed": closed_turn,
        "technical": technical_turn,
    }


async def _turn(
    session: AsyncSession,
    context: _Context,
    idea: DiscoverIdea,
    agent_key: str,
    *,
    kind: DiscoverTurnKind,
    trigger: DiscoverMessage,
    requested_by: User,
    output: str,
    started_at: datetime,
) -> DiscoverTurn:
    agent = context.agent(agent_key)
    turn = DiscoverTurn(
        idea_id=idea.id,
        job_id=uuid.uuid4(),
        kind=kind,
        trigger_message_id=trigger.id,
        requested_by_id=requested_by.id,
        status=DiscoverTurnStatus.SUCCEEDED,
        agent_id=agent.id,
        agent_snapshot=await _snapshot(session, agent.id),
        output=output,
        started_at=started_at,
        finished_at=started_at + timedelta(minutes=2),
    )
    session.add(turn)
    await session.flush()
    return turn


async def _snapshot(session: AsyncSession, agent_id: uuid.UUID) -> dict[str, Any]:
    agent = await session.scalar(select(Agent).where(Agent.id == agent_id))
    assert agent is not None
    return agent.snapshot()


def _agent(
    project: Project,
    name: str,
    description: str,
    prompt: str,
    *,
    can_write: bool,
    model_id: uuid.UUID,
    effort: str | None = None,
    context_manifest: ContextManifest | None = None,
) -> Agent:
    # Omitted keeps the model default (RF-02); a preset's manifest is stored as the agent form would save it.
    manifest = {"context_manifest": context_manifest.model_dump(mode="json")} if context_manifest is not None else {}
    return Agent(
        project_id=project.id,
        name=name,
        description=description,
        prompt=prompt,
        model_id=model_id,
        skills=[],
        command=None,
        can_write=can_write,
        effort=effort,
        **manifest,
    )


def _columns() -> list[BoardColumn]:
    last = len(DEFAULT_COLUMNS) - 1
    columns: list[BoardColumn] = []
    for position, (key, name) in enumerate(DEFAULT_COLUMNS):
        role = ColumnRole.INITIAL if position == 0 else ColumnRole.FINAL if position == last else ColumnRole.FREE
        columns.append(
            BoardColumn(
                key=key,
                name=name,
                position=position,
                role=role,
                auto_advance=role != ColumnRole.FINAL and _AUTO_ADVANCE.get(key, False),
                auto_merge=role == ColumnRole.FINAL,
                auto_archive=role == ColumnRole.FINAL,
            )
        )
    return columns


async def _seed_activity(session: AsyncSession, context: _Context) -> None:
    """Cards, handoffs, execuções, consumo, runners e clones."""
    now = utcnow()
    bruno = context.member("bruno.lima@example.com")
    ana = context.member(SEED_MARKER_EMAIL)
    carla = context.member("carla.mendes@example.com")

    main = context.boards["p1-main"]
    bugs = context.boards["p1-bugs"]
    store = context.boards["p2-main"]
    epic_handoff = context.epics["e1"]
    epic_search = context.epics["e2"]
    epic_checkout = context.epics["e3"]
    epic_report = context.epics["e4"]
    implementing_job = uuid.uuid4()

    cards = {
        "ade-1": TaskCard(
            project_id=context.projects["p1"].id,
            epic_id=epic_handoff.id,
            board_id=main.id,
            number=1,
            type=CardType.TASK,
            title="Criar endpoint de handoff",
            description="## Objetivo\nPermitir que a coluna produtora grave o handoff (RF-01).",
            column=DEFAULT_FINAL_KEY,
            position=0,
            status=CardStatus.SUCCESS,
            requested_by_id=bruno.id,
            requirement_refs=["RF-01", "US-01"],
            decision_keys=["D1"],
            branch_name="card/ade-1-handoff-endpoint",
            commit_hash="a1b2c3d4",
            pr_url="https://github.com/acme/agentic-dev/pull/51",
            pr_merged_at=now - timedelta(days=3),
            last_summary="Endpoint e validação do conteúdo entregues.",
            is_archived=True,
            archived_at=now - timedelta(days=3),
        ),
        "ade-2": TaskCard(
            project_id=context.projects["p1"].id,
            epic_id=epic_handoff.id,
            board_id=main.id,
            number=2,
            type=CardType.TASK,
            title="Editar handoff pela interface",
            description="## Objetivo\nCriar uma nova versão humana do handoff (RF-02).",
            column="review",
            position=0,
            status=CardStatus.READY_FOR_REVIEW,
            requested_by_id=ana.id,
            requirement_refs=["RF-02"],
            decision_keys=["D2"],
            branch_name="card/ade-2-editar-handoff",
            commit_hash="b2c3d4e5",
            pr_url="https://github.com/acme/agentic-dev/pull/52",
            last_summary="Formulário de edição pronto para revisão.",
        ),
        "ade-3": TaskCard(
            project_id=context.projects["p1"].id,
            epic_id=epic_handoff.id,
            board_id=main.id,
            number=3,
            type=CardType.TASK,
            title="Exibir handoffs no card",
            description="## Objetivo\nMostrar o histórico de handoffs no painel do card (RF-03).",
            column="doing",
            position=0,
            status=CardStatus.RUNNING,
            requested_by_id=bruno.id,
            requirement_refs=["RF-03"],
            decision_keys=["D1"],
            branch_name="card/ade-3-exibir-handoffs",
            current_job_id=implementing_job,
            queued_at=now - timedelta(minutes=12),
        ),
        "ade-4": TaskCard(
            project_id=context.projects["p1"].id,
            epic_id=epic_search.id,
            board_id=main.id,
            number=4,
            type=CardType.TASK,
            title="Índice de busca no backend",
            description="## Objetivo\nBuscar cards por título e descrição em todos os quadros (RF-10).",
            column="todo",
            position=0,
            status=CardStatus.QUEUED,
            requested_by_id=ana.id,
            requirement_refs=["RF-10"],
            decision_keys=["D1"],
            branch_name="card/ade-4-busca",
            queued_at=now - timedelta(minutes=5),
        ),
        "ade-5": TaskCard(
            project_id=context.projects["p1"].id,
            epic_id=None,
            board_id=main.id,
            number=5,
            type=CardType.BUG,
            title="Corrigir card preso em Executando",
            description="Um card permanece em Executando quando o runner cai no meio do job.",
            column=DEFAULT_INITIAL_KEY,
            position=0,
            status=CardStatus.IDLE,
            requested_by_id=context.root.id,
            agentic_execution=False,
        ),
        "adb-1": TaskCard(
            project_id=context.projects["p1"].id,
            epic_id=epic_handoff.id,
            board_id=bugs.id,
            number=1,
            type=CardType.BUG,
            title="Contador de versão duplicado",
            description="Duas edições seguidas geram a mesma versão do handoff.",
            column="doing",
            position=0,
            status=CardStatus.FAILED,
            requested_by_id=bruno.id,
            requirement_refs=["RF-02"],
            decision_keys=["D2"],
            branch_name="card/adb-1-versao",
            last_error="Os testes falharam: timeout ao subir o banco de teste.",
        ),
        "adb-2": TaskCard(
            project_id=context.projects["p1"].id,
            epic_id=None,
            board_id=bugs.id,
            number=2,
            type=CardType.STUDY,
            title="Avaliar cache de consultas",
            description="Estudo de um cache para as consultas do quadro.",
            column=DEFAULT_INITIAL_KEY,
            position=0,
            status=CardStatus.IDLE,
            requested_by_id=context.root.id,
        ),
        "lve-1": TaskCard(
            project_id=context.projects["p2"].id,
            epic_id=epic_checkout.id,
            board_id=store.id,
            number=1,
            type=CardType.TASK,
            title="Checkout expresso",
            description="## Objetivo\nFechar a compra numa única tela (RF-20, RNF-02).",
            column=DEFAULT_FINAL_KEY,
            position=0,
            status=CardStatus.SUCCESS,
            requested_by_id=bruno.id,
            requirement_refs=["RF-20", "RNF-02"],
            branch_name="card/lve-1-checkout",
            commit_hash="c3d4e5f6",
            pr_url="https://github.com/acme/loja-virtual/pull/21",
            pr_merged_at=now - timedelta(days=31),
            last_summary="Checkout em uma etapa entregue.",
            is_archived=True,
            archived_at=now - timedelta(days=31),
        ),
        "lve-2": TaskCard(
            project_id=context.projects["p2"].id,
            epic_id=epic_checkout.id,
            board_id=store.id,
            number=2,
            type=CardType.BUG,
            title="Cupom não aplicado no checkout",
            description="O desconto some ao voltar para a tela de pagamento.",
            column="todo",
            position=0,
            status=CardStatus.IDLE,
            requested_by_id=carla.id,
            agentic_execution=True,
        ),
        "ade-6": TaskCard(
            project_id=context.projects["p1"].id,
            epic_id=epic_handoff.id,
            board_id=main.id,
            number=6,
            type=CardType.EPIC,
            title=epic_handoff.title,
            description=epic_handoff.objective,
            column="doing",
            position=1,
            status=CardStatus.IDLE,
            requested_by_id=epic_handoff.requested_by_id,
            agentic_execution=False,
        ),
        "ade-7": TaskCard(
            project_id=context.projects["p1"].id,
            epic_id=epic_search.id,
            board_id=main.id,
            number=7,
            type=CardType.EPIC,
            title=epic_search.title,
            description=epic_search.objective,
            column=DEFAULT_INITIAL_KEY,
            position=1,
            status=CardStatus.IDLE,
            requested_by_id=epic_search.requested_by_id,
            agentic_execution=False,
        ),
        "ade-8": TaskCard(
            project_id=context.projects["p1"].id,
            epic_id=epic_report.id,
            board_id=main.id,
            number=8,
            type=CardType.EPIC,
            title=epic_report.title,
            description=epic_report.objective,
            column=DEFAULT_FINAL_KEY,
            position=1,
            status=CardStatus.SUCCESS,
            requested_by_id=epic_report.requested_by_id,
            agentic_execution=False,
            is_archived=True,
            archived_at=epic_report.completed_at,
        ),
        "lve-3": TaskCard(
            project_id=context.projects["p2"].id,
            epic_id=epic_checkout.id,
            board_id=store.id,
            number=3,
            type=CardType.EPIC,
            title=epic_checkout.title,
            description=epic_checkout.objective,
            column=DEFAULT_FINAL_KEY,
            position=1,
            status=CardStatus.SUCCESS,
            requested_by_id=epic_checkout.requested_by_id,
            agentic_execution=False,
            is_archived=True,
            archived_at=epic_checkout.completed_at,
        ),
    }
    # Every card but an epic's controller targets its project's repository (D7, D8).
    repositories = {repo.project_id: repo.id for repo in (await session.scalars(select(ProjectRepository))).all()}
    for card in cards.values():
        if card.type != CardType.EPIC:
            card.repository_id = repositories[card.project_id]
    session.add_all(cards.values())
    await session.flush()
    context.cards = cards

    implementer = context.agent("p1:implementer")
    reviewer = context.agent("p1:reviewer")
    generator = context.agent("p1:generator")
    handoff_content = {
        "summary": "Endpoint de handoff criado com validação do conteúdo.",
        "decisions": ["Handoff versionado por coluna.", "Conteúdo validado no backend."],
        "pending": ["Cobrir o caso de edição concorrente."],
        "risks": ["Índice único (card, coluna, versão) pode gerar conflito em edições simultâneas."],
    }
    review_content = {
        "summary": "Interface de edição revisada contra o handoff da coluna anterior.",
        "decisions": ["Edição humana cria uma nova versão."],
        "pending": [],
        "risks": [],
    }
    runs = {
        "ade-1": AgentRun(
            project_id=context.projects["p1"].id,
            job_id=uuid.uuid4(),
            card_id=cards["ade-1"].id,
            board_id=main.id,
            scope=PipelineScope.COLUMN,
            target="production",
            step_index=0,
            agent_id=implementer.id,
            agent_snapshot=await _snapshot(session, implementer.id),
            output="Endpoint e testes do handoff implementados.",
            skills_called=[],
            status=AgentRunStatus.SUCCESS,
            produced_handoff=handoff_content,
            started_at=now - timedelta(days=4),
            finished_at=now - timedelta(days=4) + timedelta(minutes=9),
        ),
        "ade-2": AgentRun(
            project_id=context.projects["p1"].id,
            job_id=uuid.uuid4(),
            card_id=cards["ade-2"].id,
            board_id=main.id,
            scope=PipelineScope.COLUMN,
            target="review",
            step_index=0,
            agent_id=reviewer.id,
            agent_snapshot=await _snapshot(session, reviewer.id),
            output="Revisão concluída sem bloqueios; PR liberado para merge.",
            skills_called=[],
            status=AgentRunStatus.SUCCESS,
            started_at=now - timedelta(hours=6),
            finished_at=now - timedelta(hours=6) + timedelta(minutes=4),
        ),
        "ade-3": AgentRun(
            project_id=context.projects["p1"].id,
            job_id=implementing_job,
            card_id=cards["ade-3"].id,
            board_id=main.id,
            scope=PipelineScope.COLUMN,
            target="doing",
            step_index=0,
            agent_id=implementer.id,
            agent_snapshot=await _snapshot(session, implementer.id),
            output="",
            skills_called=[],
            status=AgentRunStatus.RUNNING,
            started_at=now - timedelta(minutes=10),
        ),
        "ade-4": AgentRun(
            project_id=context.projects["p1"].id,
            job_id=uuid.uuid4(),
            card_id=cards["ade-4"].id,
            board_id=main.id,
            scope=PipelineScope.COLUMN,
            target="todo",
            step_index=0,
            agent_id=implementer.id,
            agent_snapshot=await _snapshot(session, implementer.id),
            output="",
            skills_called=[],
            status=AgentRunStatus.FAILED,
            error="O runner perdeu a conexão durante a execução.",
            started_at=now - timedelta(hours=2),
            finished_at=now - timedelta(hours=2) + timedelta(minutes=1),
        ),
        "e1-cards": AgentRun(
            project_id=context.projects["p1"].id,
            job_id=uuid.uuid4(),
            epic_id=epic_handoff.id,
            scope=PipelineScope.CARD_GENERATION,
            target=CARD_GENERATION_TARGET,
            step_index=0,
            agent_id=generator.id,
            agent_snapshot=await _snapshot(session, generator.id),
            output="Três cards gerados a partir das decisões aprovadas.",
            skills_called=[],
            status=AgentRunStatus.SUCCESS,
            started_at=now - timedelta(days=15),
            finished_at=now - timedelta(days=15) + timedelta(minutes=3),
        ),
    }
    session.add_all(runs.values())
    await session.flush()
    context.runs = runs

    session.add_all(
        [
            CardHandoff(
                project_id=context.projects["p1"].id,
                card_id=cards["ade-3"].id,
                board_id=main.id,
                column_key="doing",
                version=1,
                seq=1,
                content=handoff_content,
                origin=HandoffOrigin.AGENT,
                agent_run_id=runs["ade-3"].id,
                created_at=now - timedelta(minutes=8),
            ),
            CardHandoff(
                project_id=context.projects["p1"].id,
                card_id=cards["ade-2"].id,
                board_id=main.id,
                column_key="review",
                version=1,
                seq=1,
                content=review_content,
                origin=HandoffOrigin.HUMAN,
                edited_by=ana.id,
                created_at=now - timedelta(hours=5),
            ),
            CardHandoff(
                project_id=context.projects["p2"].id,
                card_id=cards["lve-1"].id,
                board_id=store.id,
                column_key="production",
                version=1,
                seq=1,
                content={
                    "summary": "Checkout expresso entregue e mergeado.",
                    "decisions": ["Cartão tokenizado antes de chegar ao backend."],
                    "pending": [],
                    "risks": [],
                },
                origin=HandoffOrigin.AGENT,
                created_at=now - timedelta(days=31),
            ),
        ]
    )
    await session.flush()
    runs["ade-2"].consumed_handoff_id = await session.scalar(
        select(CardHandoff.id).where(
            CardHandoff.card_id == cards["ade-3"].id, CardHandoff.column_key == "doing"
        )
    )
    session.add(
        AgentRunContext(
            agent_run_id=runs["ade-2"].id,
            sources=[{"handoff_id": str(runs["ade-2"].consumed_handoff_id), "agent_name": implementer.name}],
            fields={"received": ["summary", "decisions", "pending", "risks"], "missing": ["refs"], "truncated": []},
            chars=len(CONTEXT_EXAMPLE),
            text=CONTEXT_EXAMPLE,
            warnings=[],
        )
    )

    session.add_all(
        [
            AgentRunLog(
                card_id=cards["ade-3"].id,
                job_id=implementing_job,
                board_id=main.id,
                column="doing",
                seq=0,
                stream=LogStream.SYSTEM,
                chunk="Worktree preparada; agente iniciado.",
                created_at=now - timedelta(minutes=10),
            ),
            AgentRunLog(
                card_id=cards["ade-3"].id,
                job_id=implementing_job,
                board_id=main.id,
                column="doing",
                seq=1,
                stream=LogStream.STDOUT,
                chunk="Lendo o handoff e os critérios de aceite…",
                created_at=now - timedelta(minutes=9),
            ),
            AgentRunLog(
                card_id=cards["ade-3"].id,
                job_id=implementing_job,
                board_id=main.id,
                column="doing",
                seq=2,
                stream=LogStream.STDOUT,
                chunk="Escrevendo o componente de histórico de handoffs.",
                created_at=now - timedelta(minutes=7),
            ),
            AgentRunLog(
                card_id=cards["ade-4"].id,
                job_id=runs["ade-4"].job_id,
                board_id=main.id,
                column="todo",
                seq=0,
                stream=LogStream.STDOUT,
                chunk="Rodando os testes do backend…",
                created_at=now - timedelta(hours=2),
            ),
            AgentRunLog(
                card_id=cards["ade-4"].id,
                job_id=runs["ade-4"].job_id,
                board_id=main.id,
                column="todo",
                seq=1,
                stream=LogStream.STDERR,
                chunk="Conexão com o runner encerrada.",
                created_at=now - timedelta(hours=2) + timedelta(minutes=1),
            ),
        ]
    )

    usage_run = UsageRecord(
        agent_run_id=runs["ade-1"].id,
        project_id=context.projects["p1"].id,
        epic_id=epic_handoff.id,
        source=UsageSource.CARD,
        agent_id=implementer.id,
        agent_name=implementer.name,
        agent_version=implementer.version,
        run_status=AgentRunStatus.SUCCESS.value,
        occurred_at=now - timedelta(days=4),
        state=UsageState.COMPLETE,
        input_tokens=12_400,
        output_tokens=3_800,
        cache_read_tokens=2_000,
        cache_write_tokens=600,
        cost_usd=Decimal("0.045"),
        cost_source="cli",
        duration_ms=540_000,
        num_turns=9,
        stage_kind="column",
        stage_key="production",
        stage_label="Production",
        output_chars=4_200,
        output_kind="markdown",
        tool_signature="claude-sonnet-5-5",
        steps_reported=True,
        steps_count=2,
        mechanical_steps=1,
        tool_call_count=5,
    )
    epic_usage = UsageRecord(
        agent_run_id=runs["e1-cards"].id,
        project_id=context.projects["p1"].id,
        epic_id=epic_handoff.id,
        source=UsageSource.EPIC,
        agent_id=generator.id,
        agent_name=generator.name,
        agent_version=generator.version,
        run_status=AgentRunStatus.SUCCESS.value,
        occurred_at=now - timedelta(days=15),
        state=UsageState.COMPLETE,
        input_tokens=8_100,
        output_tokens=2_650,
        cost_usd=Decimal("0.031"),
        duration_ms=180_000,
        num_turns=4,
        stage_kind="card_generation",
        stage_key=CARD_GENERATION_TARGET,
        stage_label="Geração de cards",
        output_kind="json",
    )
    partial_usage = UsageRecord(
        discover_turn_id=context.turns["refining"].id,
        project_id=context.projects["p1"].id,
        source=UsageSource.DISCOVER,
        agent_id=context.agent("p1:discover").id,
        agent_name=context.agent("p1:discover").name,
        agent_version=context.agent("p1:discover").version,
        run_status="succeeded",
        occurred_at=now - timedelta(days=2),
        state=UsageState.PARTIAL,
        input_tokens=4_500,
        output_tokens=900,
        cost_usd=None,
        duration_ms=95_000,
        stage_kind="discover",
        stage_key=DISCOVER_TARGET,
        stage_label="Discover",
    )
    backend_usage = UsageRecord(
        project_id=context.projects["p1"].id,
        source=UsageSource.BACKEND,
        agent_name="Normalização (plataforma)",
        run_status="success",
        occurred_at=now - timedelta(days=1),
        state=UsageState.NONE,
        input_tokens=0,
        output_tokens=0,
        cost_usd=None,
        stage_kind="backend",
        stage_key="structured_output",
        stage_label="Structured output",
        output_kind="json",
    )
    session.add_all([usage_run, epic_usage, partial_usage, backend_usage])
    await session.flush()

    session.add_all(
        [
            UsageRecordModel(
                usage_record_id=usage_run.id,
                model=context.models["sonnet"].identifier,
                input_tokens=12_400,
                output_tokens=3_800,
                cache_read_tokens=2_000,
                cache_write_tokens=600,
                cost_usd=Decimal("0.045"),
            ),
            UsageRecordModel(
                usage_record_id=epic_usage.id,
                model=context.models["sonnet"].identifier,
                input_tokens=8_100,
                output_tokens=2_650,
                cost_usd=Decimal("0.031"),
            ),
            UsageRecordStep(
                usage_record_id=usage_run.id,
                position=0,
                model=context.models["sonnet"].identifier,
                input_tokens=7_000,
                output_tokens=2_000,
                cache_read_tokens=1_500,
                text_chars=2_400,
                tools=[{"name": "Read", "count": 3}],
            ),
            UsageRecordStep(
                usage_record_id=usage_run.id,
                position=1,
                model=context.models["sonnet"].identifier,
                input_tokens=5_400,
                output_tokens=1_800,
                cache_read_tokens=500,
                text_chars=1_800,
                tools=[{"name": "Bash", "count": 2}],
            ),
            UsageRecordPromptParts(
                usage_record_id=usage_run.id,
                scheme=1,
                agent_chars=420,
                card_chars=1_300,
                epic_chars=360,
                instructions_chars=2_100,
                handoff_chars=900,
                chained_chars=0,
            ),
            UsageTriage(
                project_id=context.projects["p1"].id,
                stage_kind="column",
                stage_key="production",
                agent_id=implementer.id,
                agent_name=implementer.name,
                agent_version=implementer.version,
                decision=UsageTriageDecision.KEEP,
                note="Execução dentro do esperado para um card médio.",
                decided_by_id=ana.id,
                decided_at=now - timedelta(days=3),
            ),
            UsageTriage(
                project_id=context.projects["p1"].id,
                stage_kind="discover",
                stage_key=DISCOVER_TARGET,
                agent_id=context.agent("p1:discover").id,
                agent_name=context.agent("p1:discover").name,
                agent_version=context.agent("p1:discover").version,
                decision=UsageTriageDecision.SMALLER_MODEL,
                note="As perguntas de refinamento podem usar um modelo menor.",
                decided_by_id=context.root.id,
                decided_at=now - timedelta(days=1),
            ),
        ]
    )

    runner_one_token, runner_one_digest, runner_one_prefix = generate_personal_token()
    runner_two_token, runner_two_digest, runner_two_prefix = generate_personal_token()
    session.add_all(
        [
            PersonalAccessToken(
                owner_id=context.root.id,
                name="Seed runner 1",
                scope=TokenScope.RUNNER,
                token_hash=runner_one_digest,
                token_prefix=runner_one_prefix,
                created_at=now,
                updated_at=now,
                expires_at=now + _SEED_TOKEN_TTL,
            ),
            PersonalAccessToken(
                owner_id=ana.id,
                name="Seed runner 2",
                scope=TokenScope.RUNNER,
                token_hash=runner_two_digest,
                token_prefix=runner_two_prefix,
                created_at=now,
                updated_at=now,
                expires_at=now + _SEED_TOKEN_TTL,
            ),
        ]
    )
    await session.flush()
    runner_tokens = {
        "Seed runner 1": runner_one_token,
        "Seed runner 2": runner_two_token,
    }
    runner_one = Runner(
        owner_id=context.root.id,
        token_id=(
            await session.scalar(
                select(PersonalAccessToken.id).where(PersonalAccessToken.token_hash == runner_one_digest)
            )
        ),
        name="Runner local 1",
        max_parallel=4,
        version="0.9.0",
        system_info={"os": "macOS", "arch": "arm64", "python": "3.12"},
        online=True,
        last_seen_at=now,
    )
    runner_two = Runner(
        owner_id=ana.id,
        token_id=(
            await session.scalar(
                select(PersonalAccessToken.id).where(PersonalAccessToken.token_hash == runner_two_digest)
            )
        ),
        name="Runner local 2",
        max_parallel=2,
        version="0.9.0",
        system_info={"os": "Linux", "arch": "x86_64", "python": "3.12"},
        online=False,
        last_seen_at=now - timedelta(hours=2),
    )
    session.add_all([runner_one, runner_two])
    await session.flush()

    p1_repo_id = await session.scalar(
        select(ProjectRepository.id).where(ProjectRepository.project_id == context.projects["p1"].id).limit(1)
    )
    p2_repo_id = await session.scalar(
        select(ProjectRepository.id).where(ProjectRepository.project_id == context.projects["p2"].id).limit(1)
    )
    assert p1_repo_id is not None and p2_repo_id is not None

    session.add_all(
        [
            RunnerRepoStat(
                runner_id=runner_one.id,
                repository_id=p1_repo_id,
                size_bytes=125_000_000,
                worktrees_size_bytes=35_000_000,
                measured_at=now,
                dirty=False,
                branch="main",
                last_used_at=now - timedelta(minutes=10),
            ),
            RunnerRepoStat(
                runner_id=runner_one.id,
                repository_id=p2_repo_id,
                size_bytes=80_000_000,
                worktrees_size_bytes=12_000_000,
                measured_at=now - timedelta(hours=1),
                dirty=True,
                branch="feature/checkout",
                last_used_at=now - timedelta(days=2),
            ),
            RunnerRepoStat(
                runner_id=runner_two.id,
                repository_id=p1_repo_id,
                size_bytes=121_500_000,
                worktrees_size_bytes=0,
                measured_at=now - timedelta(hours=2),
                dirty=False,
                branch="main",
                last_used_at=now - timedelta(hours=3),
            ),
            CloneRequest(
                project_id=context.projects["p1"].id,
                repository_id=p1_repo_id,
                runner_id=runner_one.id,
                requested_by_id=context.root.id,
                status=CloneStatus.SUCCEEDED,
                phase="Concluído",
                percent=100,
                attempt=1,
                progress_at=now - timedelta(days=2),
                finished_at=now - timedelta(days=2),
            ),
            CloneRequest(
                project_id=context.projects["p2"].id,
                repository_id=p2_repo_id,
                runner_id=runner_one.id,
                requested_by_id=context.root.id,
                status=CloneStatus.CLONING,
                phase="Receiving objects",
                percent=42,
                attempt=1,
                progress_at=now - timedelta(minutes=3),
            ),
            CloneRequest(
                project_id=context.projects["p1"].id,
                repository_id=p1_repo_id,
                runner_id=runner_two.id,
                requested_by_id=ana.id,
                status=CloneStatus.FAILED,
                phase="Clonando",
                percent=0,
                category="destination_conflict",
                message="A pasta de destino já existe e não é um clone deste repositório.",
                attempt=2,
                progress_at=now - timedelta(hours=4),
                finished_at=now - timedelta(hours=4),
            ),
            Note(
                user_id=context.root.id,
                project_id=context.projects["p1"].id,
                text="Revisar índices de consultas de notas antes do próximo release.",
                status=NoteStatus.ACTIVE,
            ),
            Note(
                user_id=ana.id,
                project_id=None,
                text="Anotação pessoal global já arquivada.",
                status=NoteStatus.ARCHIVED,
                archived_at=now - timedelta(days=1),
            ),
        ]
    )
    context.runner_tokens = runner_tokens


def _secrets_allowed(database_url: str, *, force: bool, print_secrets: bool) -> bool:
    """True para um banco local sem `--force`, ou quando `--print-secrets` foi passado."""
    return print_secrets or (not force and _local_target_allowed(database_url, force=force))


def _print_result(result: SeedResult, *, show_secrets: bool) -> None:
    total = sum(result.counts.values())
    print(f"Seed {result.status}: {len(result.counts)} tabelas, {total} registros.")
    if result.status == "already_seeded":
        print(
            "O marcador do seed já existe; nada foi alterado. Para recriar e exibir as "
            "credenciais, use --reset --print-secrets (--reset apaga os dados)."
        )
        return
    print(f"Admin: {result.admin_email}")
    if not show_secrets:
        print(
            "Credenciais omitidas: o cookie de sessão e os tokens só são impressos "
            "automaticamente para um banco local sem --force. Use --print-secrets para "
            "exibi-los (em banco não local, junto com --force); se o seed já foi aplicado, "
            "use --reset --print-secrets para recriá-lo e exibi-las (--reset apaga os dados)."
        )
        return
    if result.session_cookie is not None:
        print(f"Cookie de sessão: {sessions.SESSION_COOKIE}={result.session_cookie}")
    if result.personal_token is not None:
        print(f"Token pessoal (write): {result.personal_token}")
    if result.read_token is not None:
        print(f"Token pessoal de leitura (Ana): {result.read_token}")
    for name, token in result.runner_tokens.items():
        print(f"Token do runner {name!r}: {token}")


async def _run(args: argparse.Namespace) -> SeedResult:
    settings = get_settings()
    result = await seed_database(
        db.session,
        database_url=settings.database_url,
        reset=args.reset,
        force=args.force,
    )
    await db.dispose()
    return result


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Popula um banco local com dados de exemplo.")
    parser.add_argument("--reset", action="store_true", help="apaga as tabelas da aplicação antes de popular")
    parser.add_argument("--force", action="store_true", help="permite um banco que não é local")
    parser.add_argument(
        "--print-secrets",
        action="store_true",
        help=(
            "imprime cookie e tokens mesmo com --force; em banco não local, use "
            "--force --print-secrets; se o seed já foi aplicado, use --reset "
            "--print-secrets (--reset apaga os dados); evite em CI"
        ),
    )
    args = parser.parse_args(argv)
    settings = get_settings()
    db.configure(settings.database_url)
    try:
        result = asyncio.run(_run(args))
    except SeedError as error:
        print(f"seed: {error}", file=sys.stderr)
        return 2
    show_secrets = _secrets_allowed(
        settings.database_url, force=args.force, print_secrets=args.print_secrets
    )
    _print_result(result, show_secrets=show_secrets)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
