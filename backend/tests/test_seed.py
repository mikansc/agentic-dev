"""Seed local: guardas, reset e dados de exemplo em todas as tabelas."""

import asyncio
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

import app.seed as seed_module
from app.core.database import Base, db
from app.models import (
    Agent,
    AgentRun,
    AppSettings,
    AuditEvent,
    BoardColumn,
    CardHandoff,
    CloneRequest,
    DiscoverIdea,
    DiscoverIdeaFile,
    DiscoverIdeaLink,
    DiscoverMessage,
    DiscoverRestart,
    DiscoverTurn,
    Epic,
    EpicRepository,
    EpicArchiveEvent,
    EpicDeletion,
    GitHubAuthorization,
    IdeaStatus,
    KanbanBoard,
    ModelCatalogEntry,
    PersonalAccessToken,
    PipelineStep,
    Project,
    ProjectRepository,
    ProviderProfile,
    TaskCard,
    TechDecision,
    TechDecisionVersion,
    TechRound,
    TokenScope,
    UsageRecord,
    User,
    UserSession,
    UserRole,
    UserStatus,
)
from app.seed import (
    RESET_ORDER,
    SEED_MARKER_EMAIL,
    ExistingDataError,
    NonLocalDatabaseError,
    SeedResult,
    _print_result,
    _secrets_allowed,
    is_local_database_url,
    seed_database,
)
from app.services import personal_tokens
from tests.conftest import reset_database


@pytest.fixture
def fresh_database(database_url: str) -> str:
    """Schema vazio, como depois de `alembic upgrade head` num banco novo."""
    reset_database(database_url)
    return database_url


def run_seed(database_url: str, **kwargs: Any) -> SeedResult:
    async def work() -> SeedResult:
        return await seed_database(db.session, database_url=database_url, **kwargs)

    return asyncio.run(work())


def scalar(statement: Any) -> Any:
    async def work() -> Any:
        async with db.session() as session:
            return await session.scalar(statement)

    return asyncio.run(work())


def count(model: type[Base]) -> int:
    return int(scalar(select(func.count()).select_from(model)) or 0)


def emails() -> list[str]:
    async def work() -> list[str]:
        async with db.session() as session:
            return list((await session.scalars(select(User.email))).all())

    return asyncio.run(work())


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("sqlite+aiosqlite:///./seed.db", True),
        ("postgresql+asyncpg://agentic:agentic@localhost:5432/agentic_dev", True),
        ("postgresql+asyncpg://agentic:agentic@LOCALHOST:5432/agentic_dev", True),
        ("postgresql+asyncpg://agentic:agentic@127.0.0.1:5432/agentic_dev", True),
        ("postgresql+asyncpg://agentic:agentic@[::1]:5432/agentic_dev", True),
        ("postgresql+asyncpg:///agentic_dev", True),
        ("postgresql+asyncpg://u:p@/db?host=/var/run/postgresql", True),
        ("postgresql+asyncpg://agentic:agentic@db.example.com:5432/agentic_dev", False),
        ("postgresql+asyncpg://agentic:agentic@10.0.0.5/agentic_dev", False),
        # Sem host no netloc: um `?host=` remoto não pode ser aceito como socket local.
        ("postgresql+asyncpg://u:p@/db?host=db.example.com", False),
        ("postgresql+asyncpg://u:p@/db?host=localhost", False),
        ("postgresql+asyncpg://u:p@/db?hostaddr=10.0.0.5", False),
        ("postgresql+asyncpg://u:p@/db?host=/var/run/postgresql&hostaddr=10.0.0.5", False),
        # Override na query prevalece sobre um host local no netloc (asyncpg).
        ("postgresql+asyncpg://u:p@localhost/db?host=db.example.com", False),
        ("postgresql+asyncpg://u:p@127.0.0.1/db?host=db.example.com", False),
        ("postgresql+asyncpg://u:p@localhost/db?hostaddr=10.0.0.5", False),
        ("postgresql+asyncpg://u:p@localhost/db?host=/var/run/postgresql", True),
        # Lista separada por vírgula: o asyncpg pode cair no host remoto se o socket falhar.
        ("postgresql+asyncpg://u:p@/db?host=/var/run/postgresql,db.example.com&port=5432,5432", False),
        (
            "postgresql+asyncpg://u:p@localhost/db?host=/var/run/postgresql,db.example.com"
            "&port=5432,5432",
            False,
        ),
        ("postgresql+asyncpg://u:p@/db?host=/var/run/postgresql&host=db.example.com", False),
        ("postgresql+asyncpg://u:p@/db?host=/var/run/postgresql,", False),
        # Só sockets Unix em todos os destinos da lista continuam locais.
        (
            "postgresql+asyncpg://u:p@/db?host=/var/run/postgresql,/tmp&port=5432,5432",
            True,
        ),
        # `dsn`/`service`/`servicefile` redirecionam a conexão para outro alvo.
        ("postgresql+asyncpg:///db?dsn=postgresql://u:p@db.example.com/db", False),
        ("postgresql+asyncpg://u:p@localhost/db?dsn=postgresql://u:p@db.example.com/db", False),
        ("postgresql+asyncpg://u:p@localhost/db?dsn=postgresql://u:p@localhost/db", False),
        ("postgresql+asyncpg:///db?service=producao", False),
        ("postgresql+asyncpg:///db?servicefile=/etc/pg_service.conf", False),
        # O parser da conexão trata o trecho após o `@` como host; a senha não pode
        # esconder um host remoto atrás de um `localhost` no usuário.
        ("postgresql://localhost:5432/db@evil.example.com/prod", False),
        # Senha com delimitadores de URL não pode ser confundida com host/porta.
        ("postgresql+asyncpg://alice:123/456@db.example.com/db", False),
        ("postgresql+asyncpg://alice:123#456@db.example.com/db", False),
        ("postgresql+asyncpg://alice:123?456@db.example.com/db", False),
        # URL malformada: tratada como remota, não como local por acidente.
        ("postgresql+asyncpg://agentic:agentic@[::1/agentic_dev", False),
    ],
)
def test_is_local_database_url(url: str, expected: bool) -> None:
    assert is_local_database_url(url) is expected


@pytest.mark.parametrize(
    "url",
    [
        "postgresql+asyncpg://agentic:agentic@db.example.com:5432/agentic_dev",
        # Override remoto na query mesmo com host local no netloc.
        "postgresql+asyncpg://u:p@localhost/db?host=db.example.com",
        "postgresql+asyncpg://u:p@127.0.0.1/db?host=db.example.com",
        # Redirecionamentos da query para outro banco.
        "postgresql+asyncpg://u:p@/db?dsn=postgresql://u:p@db.example.com/db",
        # Lista de hosts: o asyncpg tenta o host remoto se o socket local falhar.
        "postgresql+asyncpg://u:p@/db?host=/var/run/postgresql,db.example.com&port=5432,5432",
    ],
)
def test_remote_database_is_refused_without_force(url: str) -> None:
    def never_called() -> AsyncSession:
        raise AssertionError("nenhuma sessão deveria ser aberta")

    with pytest.raises(NonLocalDatabaseError):
        asyncio.run(seed_database(never_called, database_url=url))


def test_remote_database_error_does_not_expose_credentials() -> None:
    def never_called() -> AsyncSession:
        raise AssertionError("nenhuma sessão deveria ser aberta")

    url = "postgresql+asyncpg://alice:s3cr3t@db.example.com:5432/agentic_dev?sslmode=require"
    with pytest.raises(NonLocalDatabaseError) as error:
        asyncio.run(seed_database(never_called, database_url=url))

    message = str(error.value)
    assert "alice" not in message
    assert "s3cr3t" not in message
    assert "sslmode" not in message
    assert "postgresql://db.example.com:5432/agentic_dev" in message


@pytest.mark.parametrize(
    ("password", "description"),
    [
        ("123/456", "postgresql://db.example.com:5432/agentic_dev"),
        ("123#456", "postgresql://db.example.com:5432/agentic_dev"),
        ("123?456", "postgresql://db.example.com:5432/agentic_dev"),
        # `@` não escapado anexa o sufixo da senha ao host no parser; o host real
        # começa depois do último `@`.
        ("123@456", "postgresql://db.example.com:5432/agentic_dev"),
        ("p@ss", "postgresql://db.example.com:5432/agentic_dev"),
    ],
)
def test_remote_database_error_hides_passwords_with_url_delimiters(
    password: str, description: str
) -> None:
    def never_called() -> AsyncSession:
        raise AssertionError("nenhuma sessão deveria ser aberta")

    url = f"postgresql+asyncpg://alice:{password}@db.example.com:5432/agentic_dev"
    with pytest.raises(NonLocalDatabaseError) as error:
        asyncio.run(seed_database(never_called, database_url=url))

    message = str(error.value)
    fragment = password.rsplit("@", 1)[-1]
    assert "alice" not in message
    assert password not in message
    assert fragment not in message
    assert "@" not in message
    assert message == (
        f"O banco {description} não é local. "
        "Use --force se realmente quiser alterá-lo."
    )


@pytest.mark.parametrize(
    ("url", "force", "print_secrets", "expected"),
    [
        ("sqlite+aiosqlite:///./seed.db", False, False, True),
        ("postgresql+asyncpg://agentic:agentic@localhost:5432/agentic_dev", False, False, True),
        ("postgresql+asyncpg://agentic:agentic@localhost:5432/agentic_dev", True, False, False),
        ("postgresql+asyncpg://agentic:agentic@db.example.com:5432/agentic_dev", False, False, False),
        ("postgresql+asyncpg://agentic:agentic@db.example.com:5432/agentic_dev", True, False, False),
        ("postgresql+asyncpg://agentic:agentic@db.example.com:5432/agentic_dev", False, True, True),
        ("postgresql+asyncpg://agentic:agentic@db.example.com:5432/agentic_dev", True, True, True),
    ],
)
def test_secrets_are_only_shown_for_local_without_force_or_with_flag(
    url: str, force: bool, print_secrets: bool, expected: bool
) -> None:
    assert _secrets_allowed(url, force=force, print_secrets=print_secrets) is expected


def _created_result_with_secrets() -> SeedResult:
    return SeedResult(
        "created",
        {"users": 4},
        "root@example.com",
        "cookie-secret",
        "write-token-secret",
        "read-token-secret",
        {"Seed runner 1": "runner-token-secret"},
    )


def test_print_result_omits_secrets_when_not_allowed(capsys: pytest.CaptureFixture[str]) -> None:
    _print_result(_created_result_with_secrets(), show_secrets=False)

    output = capsys.readouterr().out
    for secret in ("cookie-secret", "write-token-secret", "read-token-secret", "runner-token-secret"):
        assert secret not in output
    assert "Admin: root@example.com" in output
    assert "--print-secrets" in output
    assert "--reset --print-secrets" in output
    assert "apaga os dados" in output


def test_print_result_already_seeded_points_to_reset_print_secrets(
    capsys: pytest.CaptureFixture[str],
) -> None:
    result = SeedResult("already_seeded", {"users": 4}, "root@example.com")
    _print_result(result, show_secrets=True)

    output = capsys.readouterr().out
    assert "--reset --print-secrets" in output
    assert "apaga os dados" in output


def test_print_result_shows_secrets_when_allowed(capsys: pytest.CaptureFixture[str]) -> None:
    _print_result(_created_result_with_secrets(), show_secrets=True)

    output = capsys.readouterr().out
    for secret in ("cookie-secret", "write-token-secret", "read-token-secret", "runner-token-secret"):
        assert secret in output
    assert "Credenciais omitidas" not in output


_LOCAL_SQLITE = "sqlite+aiosqlite:///./seed.db"
_REMOTE_POSTGRES = "postgresql+asyncpg://agentic:agentic@db.example.com:5432/agentic_dev"


@pytest.mark.parametrize(
    ("database_url", "argv", "expected_code", "show_secrets"),
    [
        # Banco local sem --force: imprime automaticamente.
        (_LOCAL_SQLITE, [], 0, True),
        # Banco local com --force: suprime, exigindo --print-secrets.
        (_LOCAL_SQLITE, ["--force"], 0, False),
        # Banco local com --reset: repassa reset e imprime automaticamente.
        (_LOCAL_SQLITE, ["--reset"], 0, True),
        # Banco remoto sem --force: recusa antes de qualquer impressão.
        (_REMOTE_POSTGRES, [], 2, False),
        # --print-secrets sozinho não contorna o guard de banco não local.
        (_REMOTE_POSTGRES, ["--print-secrets"], 2, False),
        # Banco remoto com --force: suprime por padrão.
        (_REMOTE_POSTGRES, ["--force"], 0, False),
        # Banco remoto com --force e --print-secrets: imprime sob pedido explícito.
        (_REMOTE_POSTGRES, ["--force", "--print-secrets"], 0, True),
        # Banco remoto com --reset também exige --force.
        (_REMOTE_POSTGRES, ["--reset"], 2, False),
    ],
)
def test_main_applies_secret_rules_on_the_real_cli_path(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    database_url: str,
    argv: list[str],
    expected_code: int,
    show_secrets: bool,
) -> None:
    settings = SimpleNamespace(database_url=database_url)
    monkeypatch.setattr(seed_module, "get_settings", lambda: settings)
    configured: list[str] = []
    monkeypatch.setattr(seed_module.db, "configure", configured.append)

    async def dispose() -> None:
        return None

    monkeypatch.setattr(seed_module.db, "dispose", dispose)
    seed_calls: list[dict[str, Any]] = []
    if expected_code == 0:

        async def fake_seed(_session: Any, **kwargs: Any) -> SeedResult:
            seed_calls.append(kwargs)
            return _created_result_with_secrets()

        monkeypatch.setattr(seed_module, "seed_database", fake_seed)

    code = seed_module.main(argv)
    output = capsys.readouterr()

    assert code == expected_code
    assert configured == [database_url]
    if expected_code == 2:
        assert seed_calls == []
        assert "não é local" in output.err
        assert output.out == ""
        return
    assert seed_calls == [
        {
            "database_url": database_url,
            "reset": "--reset" in argv,
            "force": "--force" in argv,
        }
    ]
    if show_secrets:
        assert "cookie-secret" in output.out
        assert "Credenciais omitidas" not in output.out
    else:
        assert "cookie-secret" not in output.out
        assert "Credenciais omitidas" in output.out
    assert output.err == ""


def test_malformed_database_url_gets_a_generic_message() -> None:
    def never_called() -> AsyncSession:
        raise AssertionError("nenhuma sessão deveria ser aberta")

    with pytest.raises(NonLocalDatabaseError) as error:
        asyncio.run(
            seed_database(
                never_called,
                database_url="postgresql+asyncpg://alice:s3cr3t@[::1/agentic_dev",
            )
        )

    message = str(error.value)
    assert "alice" not in message
    assert "s3cr3t" not in message
    assert message == (
        "O banco configurado não é local. Use --force se realmente quiser alterá-lo."
    )


def test_reset_order_covers_every_table() -> None:
    assert set(RESET_ORDER) == set(Base.metadata.tables)
    assert len(RESET_ORDER) == len(set(RESET_ORDER))


def test_seed_creates_identity_and_configuration(fresh_database: str) -> None:
    result = run_seed(fresh_database)

    assert result.status == "created"
    assert result.admin_email == "root@example.com"
    assert result.session_cookie is not None
    assert result.personal_token is not None

    assert count(User) == 4
    assert sorted(emails()) == [
        "ana.souza@example.com",
        "bruno.lima@example.com",
        "carla.mendes@example.com",
        "root@example.com",
    ]
    assert count(UserSession) == 1
    assert count(GitHubAuthorization) == 1
    assert count(PersonalAccessToken) == 4
    assert count(ProviderProfile) == 2
    assert count(ModelCatalogEntry) == 4
    assert count(AppSettings) == 1
    assert count(AuditEvent) == 5

    row = scalar(select(AppSettings))
    assert row is not None
    assert row.structured_output_model_id is not None
    model = scalar(select(ModelCatalogEntry).where(ModelCatalogEntry.id == row.structured_output_model_id))
    assert model.harness == "claude"
    assert model.provider_profile_id is not None

    pending = scalar(select(User).where(User.email == "carla.mendes@example.com"))
    assert pending.status == UserStatus.PENDING
    ana = scalar(select(User).where(User.email == SEED_MARKER_EMAIL))
    assert ana.role == UserRole.ADMIN


def test_printed_token_authenticates_the_root_admin(fresh_database: str) -> None:
    result = run_seed(fresh_database)
    assert result.personal_token is not None

    async def authenticate() -> tuple[Any, User] | None:
        async with db.session() as session:
            return await personal_tokens.authenticate(session, result.personal_token)

    authenticated = asyncio.run(authenticate())
    assert authenticated is not None
    _token, user = authenticated
    assert user.email == result.admin_email
    assert user.is_root is True

    assert result.read_token is not None

    async def authenticate_read() -> tuple[Any, User] | None:
        async with db.session() as session:
            return await personal_tokens.authenticate(session, result.read_token or "")

    read = asyncio.run(authenticate_read())
    assert read is not None
    token, reader = read
    assert token.scope == TokenScope.READ
    assert reader.email == "ana.souza@example.com"


def test_seed_tokens_expire_in_thirty_days(fresh_database: str) -> None:
    run_seed(fresh_database)

    async def load_tokens() -> list[PersonalAccessToken]:
        async with db.session() as session:
            return list((await session.scalars(select(PersonalAccessToken))).all())

    tokens = asyncio.run(load_tokens())
    assert {(token.name, token.scope) for token in tokens} == {
        ("Seed admin (write)", TokenScope.WRITE),
        ("Seed reader (MCP)", TokenScope.READ),
        ("Seed runner 1", TokenScope.RUNNER),
        ("Seed runner 2", TokenScope.RUNNER),
    }
    now = datetime.now(UTC)
    for token in tokens:
        assert token.expires_at is not None, token.name
        expires_at = token.expires_at
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=UTC)
        assert timedelta(days=29) < expires_at - now <= timedelta(days=30), token.name


def test_running_twice_is_a_no_op(fresh_database: str) -> None:
    run_seed(fresh_database)
    result = run_seed(fresh_database)

    assert result.status == "already_seeded"
    assert result.session_cookie is None
    assert result.personal_token is None
    assert result.read_token is None
    assert result.runner_tokens == {}
    assert count(User) == 4
    assert count(PersonalAccessToken) == 4


def test_existing_data_without_the_marker_is_refused(fresh_database: str) -> None:
    async def add_project() -> None:
        async with db.session() as session:
            project = Project(name="Outro projeto")
            session.add(project)
            await session.flush()
            session.add(
                ProjectRepository(
                    project_id=project.id,
                    repo_url="https://github.com/acme/outro",
                    repo_slug="acme/outro",
                    default_branch="main",
                    position=0,
                )
            )
            await session.commit()

    asyncio.run(add_project())
    with pytest.raises(ExistingDataError):
        run_seed(fresh_database)
    assert count(User) == 0


def test_reset_discards_and_reseeds(fresh_database: str) -> None:
    run_seed(fresh_database)

    async def add_project() -> None:
        async with db.session() as session:
            project = Project(name="Projeto extra")
            session.add(project)
            await session.flush()
            session.add(
                ProjectRepository(
                    project_id=project.id,
                    repo_url="https://github.com/acme/extra",
                    repo_slug="acme/extra",
                    default_branch="main",
                    position=0,
                )
            )
            await session.commit()

    asyncio.run(add_project())
    assert count(Project) == 3

    result = run_seed(fresh_database, reset=True)

    assert result.status == "created"
    assert count(Project) == 2
    assert count(User) == 4
    assert count(UserSession) == 1


def test_reuses_the_root_admin_created_by_the_backend(fresh_database: str) -> None:
    async def add_root() -> None:
        async with db.session() as session:
            session.add(
                User(
                    email="root@example.com",
                    role=UserRole.ADMIN,
                    status=UserStatus.PENDING,
                    is_root=True,
                )
            )
            await session.commit()

    asyncio.run(add_root())
    result = run_seed(fresh_database)

    assert result.status == "created"
    assert result.admin_email == "root@example.com"
    assert count(User) == 4
    root = scalar(select(User).where(User.email == "root@example.com"))
    assert root.status == UserStatus.ACTIVE
    assert root.github_id is not None


def test_seed_creates_projects_boards_and_agents(fresh_database: str) -> None:
    result = run_seed(fresh_database)

    assert result.counts["projects"] == 2
    assert result.counts["kanban_boards"] == 3
    assert result.counts["board_columns"] == 18
    assert result.counts["agents"] == 10
    assert result.counts["pipeline_steps"] == 11
    assert result.counts["tech_rounds"] == 3
    assert result.counts["tech_decisions"] == 4
    assert result.counts["tech_decision_versions"] == 5
    assert result.counts["discover_ideas"] == 6
    assert result.counts["discover_turns"] == 4
    assert result.counts["discover_messages"] == 11
    assert result.counts["discover_restarts"] == 1
    assert result.counts["epic_archive_events"] == 1
    assert result.counts["epic_deletions"] == 1

    async def board_shape() -> tuple[list[int], list[int]]:
        async with db.session() as session:
            columns = (
                await session.execute(select(BoardColumn.board_id, func.count()).group_by(BoardColumn.board_id))
            ).all()
            defaults = (
                await session.execute(
                    select(KanbanBoard.project_id, func.count())
                    .where(KanbanBoard.is_default.is_(True))
                    .group_by(KanbanBoard.project_id)
                )
            ).all()
            return [row[1] for row in columns], [row[1] for row in defaults]

    column_counts, default_counts = asyncio.run(board_shape())
    assert column_counts == [6, 6, 6]
    assert sorted(default_counts) == [1, 1]


def test_seed_creates_epics_with_decisions_and_discover(fresh_database: str) -> None:
    run_seed(fresh_database)
    assert count(Epic) == 4
    epic = scalar(select(Epic).where(Epic.title == "Kanban com handoffs"))
    assert epic.status.value == "executing"
    assert epic.target_board_id is not None
    prs = scalar(select(EpicRepository.feature_pr_state).where(EpicRepository.epic_id == epic.id))
    assert prs is not None and prs.value == "open"
    assert count(TechDecision) == 4
    assert count(TechDecisionVersion) == 5

    async def decisions_of_epic() -> list[str]:
        async with db.session() as session:
            rows = await session.scalars(
                select(TechDecision).where(TechDecision.epic_id == epic.id).order_by(TechDecision.position)
            )
            return [row.key for row in rows]

    assert asyncio.run(decisions_of_epic()) == ["D1", "D2", "D3"]

    technical = scalar(
        select(DiscoverIdea).where(DiscoverIdea.title == "Refinamento técnico — Kanban com handoffs")
    )
    assert technical.epic_id == epic.id
    assert technical.kind.value == "technical"


def test_seed_registers_one_idea_awaiting_its_refinement(fresh_database: str) -> None:
    run_seed(fresh_database)
    awaiting = scalar(select(DiscoverIdea).where(DiscoverIdea.status == IdeaStatus.AWAITING))
    assert awaiting.title == "Atalhos de teclado no quadro"
    # Two files and two links attached to its context, each one a revision of the idea (epic a3d8de89, D2).
    assert (awaiting.started_at, awaiting.active_turn_id, awaiting.context_revision) == (None, None, 4)
    messages = scalar(select(func.count()).select_from(DiscoverMessage).where(DiscoverMessage.idea_id == awaiting.id))
    assert messages == 0
    files = scalar(select(func.count()).select_from(DiscoverIdeaFile).where(DiscoverIdeaFile.idea_id == awaiting.id))
    assert files == 2
    links = scalar(select(func.count()).select_from(DiscoverIdeaLink).where(DiscoverIdeaLink.idea_id == awaiting.id))
    assert links == 2


def test_seed_records_a_discover_restart(fresh_database: str) -> None:
    run_seed(fresh_database)
    restart = scalar(select(DiscoverRestart))
    assert restart is not None
    message = scalar(select(DiscoverMessage).where(DiscoverMessage.id == restart.message_id))
    assert message.archived_at is not None
    assert message.restart_id == restart.id
    idea = scalar(select(DiscoverIdea).where(DiscoverIdea.id == restart.idea_id))
    assert idea.restart_id == restart.id
    assert count(DiscoverTurn) == 4


def test_every_table_gets_example_data(fresh_database: str) -> None:
    result = run_seed(fresh_database)

    assert set(result.counts) == set(Base.metadata.tables)
    empty = sorted(name for name, value in result.counts.items() if value == 0)
    assert empty == []


def test_seed_creates_cards_handoffs_and_runs(fresh_database: str) -> None:
    result = run_seed(fresh_database)

    assert result.counts["task_cards"] == 13
    assert result.counts["agent_runs"] == 5
    assert result.counts["agent_run_logs"] == 5
    assert result.counts["card_handoffs"] == 3

    async def cards_per_board() -> dict[str, int]:
        async with db.session() as session:
            rows = await session.execute(
                select(KanbanBoard.prefix, func.count())
                .join(TaskCard, TaskCard.board_id == KanbanBoard.id)
                .group_by(KanbanBoard.prefix)
            )
            return {prefix: value for prefix, value in rows.all()}

    assert asyncio.run(cards_per_board()) == {"ADE": 8, "ADB": 2, "LVE": 3}

    async def epic_controllers() -> list[tuple[str, int, str | None]]:
        from app.models import CardType, Epic

        async with db.session() as session:
            epics = list((await session.scalars(select(Epic).order_by(Epic.title))).all())
            out: list[tuple[str, int, str | None]] = []
            for epic in epics:
                controllers = list(
                    (
                        await session.scalars(
                            select(TaskCard).where(TaskCard.epic_id == epic.id, TaskCard.type == CardType.EPIC)
                        )
                    ).all()
                )
                assert len(controllers) == 1
                assert controllers[0].board_id == epic.target_board_id
                assert controllers[0].agentic_execution is False
                out.append((epic.title, len(controllers), str(controllers[0].board_id)))
            return out

    assert len(asyncio.run(epic_controllers())) == 4

    async def review_card() -> tuple[str, str]:
        async with db.session() as session:
            card = await session.scalar(
                select(TaskCard).where(TaskCard.title == "Editar handoff pela interface")
            )
            assert card is not None
            handoff = await session.scalar(select(CardHandoff).where(CardHandoff.card_id == card.id))
            assert handoff is not None
            run = await session.scalar(select(AgentRun).where(AgentRun.card_id == card.id))
            assert run is not None
            assert run.consumed_handoff_id is not None
            consumed = await session.scalar(
                select(CardHandoff).where(CardHandoff.id == run.consumed_handoff_id)
            )
            assert consumed is not None
            return card.status.value + "|" + card.column, handoff.origin.value + "|" + consumed.column_key

    assert asyncio.run(review_card()) == ("ready_for_review|review", "human|doing")

    async def doing_handoff() -> tuple[str, list[str]]:
        async with db.session() as session:
            handoff = await session.scalar(select(CardHandoff).where(CardHandoff.column_key == "doing"))
            assert handoff is not None
            return handoff.origin.value, sorted(handoff.content)

    assert asyncio.run(doing_handoff()) == ("agent", ["decisions", "pending", "risks", "summary"])

    async def epic_run() -> Any:
        async with db.session() as session:
            return await session.scalar(select(AgentRun).where(AgentRun.epic_id.is_not(None)))

    run = asyncio.run(epic_run())
    assert run is not None
    assert run.card_id is None
    assert run.scope.value == "card_generation"


def test_seed_creates_usage_runners_and_clones(fresh_database: str) -> None:
    result = run_seed(fresh_database)

    assert result.counts["usage_records"] == 4
    assert result.counts["usage_record_models"] == 2
    assert result.counts["usage_record_steps"] == 2
    assert result.counts["usage_triages"] == 2
    assert result.counts["runners"] == 2
    assert result.counts["runner_repo_stats"] == 3
    assert result.counts["clone_requests"] == 3
    assert len(result.runner_tokens) == 2

    async def usage() -> dict[str, tuple[str, Any]]:
        async with db.session() as session:
            rows = await session.scalars(select(UsageRecord))
            return {row.source.value: (row.state.value, row.cost_usd) for row in rows}

    usage_rows = asyncio.run(usage())
    assert usage_rows["card"][0] == "complete"
    assert usage_rows["card"][1] is not None
    assert usage_rows["discover"] == ("partial", None)
    assert usage_rows["backend"] == ("none", None)

    async def runner_scopes() -> list[str]:
        async with db.session() as session:
            rows = await session.scalars(
                select(PersonalAccessToken.scope).where(PersonalAccessToken.scope == TokenScope.RUNNER)
            )
            return [scope.value for scope in rows]

    assert asyncio.run(runner_scopes()) == ["runner", "runner"]

    async def authenticate_runner(raw: str) -> str:
        async with db.session() as session:
            token, owner = await personal_tokens.runner_identity(session, raw)
            return f"{token.scope.value}:{owner.email}"

    assert asyncio.run(authenticate_runner(result.runner_tokens["Seed runner 1"])) == "runner:root@example.com"

    async def clone_statuses() -> list[str]:
        async with db.session() as session:
            return sorted(row.value for row in await session.scalars(select(CloneRequest.status)))

    assert asyncio.run(clone_statuses()) == ["cloning", "failed", "succeeded"]


