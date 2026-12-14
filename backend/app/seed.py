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
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Literal
from urllib.parse import urlsplit

from sqlalchemy import func, inspect, select, text
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.crypto import encrypt
from app.core.database import Base, db
from app.core.security import generate_personal_token, generate_session_token
from app.models import (
    AppSettings,
    AuditEvent,
    AuditEventType,
    GitHubAuthorization,
    ModelCatalogEntry,
    ModelHarness,
    PersonalAccessToken,
    ProviderKind,
    ProviderProfile,
    TokenScope,
    User,
    UserRole,
    UserSession,
    UserStatus,
)
from app.models.mixins import utcnow
from app.services import sessions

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


@dataclass
class _Context:
    """Identificadores criados na fase de identidade, reutilizados pelas demais fases."""

    root: User
    members: dict[str, User]
    claude_model: ModelCatalogEntry
    session_cookie: str
    personal_token: str
    runner_tokens: dict[str, str] = field(default_factory=dict)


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
        claude_model=sonnet,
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
