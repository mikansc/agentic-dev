"""Popula um banco local com dados de exemplo para testes manuais.

Uso, a partir de `backend/` (com as migrações aplicadas e o `.env` preenchido):

    uv run python -m app.seed            # popula; no-op se o seed já foi aplicado; erro se houver dados
    uv run python -m app.seed --reset    # apaga as tabelas da aplicação e popula de novo
    uv run python -m app.seed --force    # permite um banco que não é local (use com cuidado)

O seed recusa um banco que não seja `localhost`, `127.0.0.1`, `::1` ou SQLite, a menos que `--force`
seja passado: o `--reset` apaga todas as 34 tabelas da aplicação. Ao final ele imprime o cookie de
sessão e os tokens do administrador, que servem para exercitar a API e o MCP localmente.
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
from urllib.parse import urlsplit

from sqlalchemy import func, inspect, select, text
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.crypto import encrypt
from app.core.database import Base, db
from app.core.security import generate_personal_token, generate_session_token
from app.models import (
    CARD_GENERATION_TARGET,
    DISCOVER_TARGET,
    FINAL_KEY,
    INITIAL_KEY,
    TECHNICAL_TARGET,
    Agent,
    AppSettings,
    AuditEvent,
    AuditEventType,
    BoardColumn,
    ColumnRole,
    DEFAULT_COLUMNS,
    DecisionReviewState,
    DiscoverAuthor,
    DiscoverIdea,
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
    EpicStatus,
    FeaturePrState,
    GitHubAuthorization,
    IdeaKind,
    IdeaStatus,
    KanbanBoard,
    ModelCatalogEntry,
    ModelHarness,
    PersonalAccessToken,
    PipelineScope,
    PipelineStep,
    Project,
    ProviderKind,
    ProviderProfile,
    TechDecision,
    TechDecisionVersion,
    TechRound,
    TechRoundKind,
    TokenScope,
    User,
    UserRole,
    UserSession,
    UserStatus,
)
from app.models.mixins import utcnow
from app.services import sessions
from app.services.agent_presets import CARD_GENERATOR, TECHNICAL_ARCHITECT
from app.services.discover_defaults import DEFAULT_DISCOVER_AGENT, tech_start_message

# O seed é reconhecido pela presença da conta de exemplo da Ana (ver `_is_seeded`).
SEED_MARKER_EMAIL = "ana.souza@example.com"

# Hosts que o seed considera "locais"; `--force` libera qualquer outro.
_LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1", ""})

# Ordem de exclusão no `--reset`: dependentes antes das tabelas que eles referenciam.
# Coberta por teste contra `Base.metadata.tables` (ver `tests/test_seed.py`).
RESET_ORDER: tuple[str, ...] = (
    "usage_record_steps",
    "usage_record_models",
    "usage_triages",
    "usage_records",
    "card_handoffs",
    "agent_run_logs",
    "agent_runs",
    "task_cards",
    "tech_decision_versions",
    "tech_decisions",
    "tech_rounds",
    "epic_archive_events",
    "epics",
    "epic_deletions",
    "discover_restarts",
    "discover_messages",
    "discover_turns",
    "discover_ideas",
    "pipeline_steps",
    "runner_repo_stats",
    "clone_requests",
    "runners",
    "personal_access_tokens",
    "sessions",
    "github_authorizations",
    "audit_events",
    "board_columns",
    "kanban_boards",
    "agents",
    "projects",
    "app_settings",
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

1. Leia o handoff da coluna anterior e os critérios de aceite do card.
2. Implemente a menor mudança completa que atende ao card: código, testes e documentação que ela exigir.
3. Rode os testes e o mypy da área alterada antes de terminar.
4. Faça commits pequenos no branch do card e deixe o trabalho pronto para revisão.

Não altere arquivos fora do escopo do card nem faça merge na branch do épico."""

_REVIEWER_PROMPT = """Você revisa o pull request de um card do Kanban.

1. Compare o diff com o objetivo e os critérios de aceite do card e com o handoff recebido.
2. Verifique correção, testes, tipagem e aderência aos padrões do repositório.
3. Se houver problema, registre no PR e devolva o card; se estiver correto, aprove a revisão.

Você é somente leitura: nunca altere arquivos nem faça commits."""

_PRD_KANBAN = """# Kanban com handoffs

## Problema
Ao mover um card entre colunas, o agente da próxima coluna não sabe o que a anterior fez.

## Objetivos
- Registrar um resumo estruturado por coluna.
- Entregar o resumo mais recente ao próximo agente.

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
    runner_tokens: dict[str, str] = field(default_factory=dict)
    projects: dict[str, Project] = field(default_factory=dict)
    boards: dict[str, KanbanBoard] = field(default_factory=dict)
    agents: dict[str, Agent] = field(default_factory=dict)
    epics: dict[str, Epic] = field(default_factory=dict)
    ideas: dict[str, DiscoverIdea] = field(default_factory=dict)
    turns: dict[str, DiscoverTurn] = field(default_factory=dict)

    def agent(self, key: str) -> Agent:
        return self.agents[key]

    def member(self, email: str) -> User:
        return self.members[email]


def is_local_database_url(url: str) -> bool:
    """True para SQLite e para hosts de loopback; um Unix socket (sem host) também é local."""
    parts = urlsplit(url)
    scheme = parts.scheme.split("+", 1)[0]
    if scheme == "sqlite":
        return True
    return (parts.hostname or "") in _LOCAL_HOSTS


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
    if not is_local_database_url(database_url) and not force:
        raise NonLocalDatabaseError(
            f"O banco {database_url!r} não é local. Use --force se realmente quiser alterá-lo."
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
        await session.commit()
        counts = await _counts(session)
        return SeedResult(
            "created",
            counts,
            context.root.email,
            context.session_cookie,
            context.personal_token,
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
        repo_url="https://github.com/acme/agentic-dev",
        description="Projeto de exemplo para exercitar o fluxo completo de épicos e cards.",
        default_branch="main",
        worktree_setup_command="uv sync --locked",
        adr_dir="docs/adr",
    )
    project_b = Project(
        name="Loja Virtual Exemplo",
        repo_url="https://github.com/acme/loja-virtual",
        description="Segundo projeto, com outro quadro e um épico já concluído.",
        default_branch="main",
        adr_dir="docs/adr",
    )
    session.add_all([project_a, project_b])
    await session.flush()
    context.projects = {"p1": project_a, "p2": project_b}

    boards = {
        "p1-main": KanbanBoard(
            project_id=project_a.id,
            prefix="ADE",
            name="Kanban - Agentic Dev Exemplo",
            description="Entrega dos épicos do produto.",
            is_default=True,
            next_card_number=6,
            columns=_columns(handoff=True),
        ),
        "p1-bugs": KanbanBoard(
            project_id=project_a.id,
            prefix="ADB",
            name="Kanban - Bugs",
            description="Correções e incidentes do projeto.",
            is_default=False,
            next_card_number=3,
            columns=_columns(handoff=False),
        ),
        "p2-main": KanbanBoard(
            project_id=project_b.id,
            prefix="LVE",
            name="Kanban - Loja Virtual Exemplo",
            description="Fluxo principal da loja.",
            is_default=True,
            next_card_number=3,
            columns=_columns(handoff=True),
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
            feature_pr_url="https://github.com/acme/agentic-dev/pull/42",
            feature_pr_state=FeaturePrState.OPEN,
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
            feature_pr_url="https://github.com/acme/loja-virtual/pull/17",
            feature_pr_state=FeaturePrState.MERGED,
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
            feature_pr_state=FeaturePrState.MERGED,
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
) -> Agent:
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
    )


def _columns(*, handoff: bool) -> list[BoardColumn]:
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
                handoff_produces=handoff and key == "doing",
                handoff_consumes=handoff and key == "review",
            )
        )
    return columns


def _print_result(result: SeedResult) -> None:
    total = sum(result.counts.values())
    print(f"Seed {result.status}: {len(result.counts)} tabelas, {total} registros.")
    if result.status == "already_seeded":
        print("O marcador do seed já existe; nada foi alterado. Use --reset para recriar.")
        return
    print(f"Admin: {result.admin_email}")
    if result.session_cookie is not None:
        print(f"Cookie de sessão: {sessions.SESSION_COOKIE}={result.session_cookie}")
    if result.personal_token is not None:
        print(f"Token pessoal (write): {result.personal_token}")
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
    args = parser.parse_args(argv)
    settings = get_settings()
    db.configure(settings.database_url)
    try:
        result = asyncio.run(_run(args))
    except SeedError as error:
        print(f"seed: {error}", file=sys.stderr)
        return 2
    _print_result(result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
