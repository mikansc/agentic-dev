"""Seed local: guardas, reset e dados de identidade/configuração (Fase 1)."""

import asyncio
from typing import Any

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import Base, db
from app.models import (
    AppSettings,
    AuditEvent,
    GitHubAuthorization,
    ModelCatalogEntry,
    PersonalAccessToken,
    Project,
    ProviderProfile,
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
        ("postgresql+asyncpg://agentic:agentic@127.0.0.1:5432/agentic_dev", True),
        ("postgresql+asyncpg://agentic:agentic@[::1]:5432/agentic_dev", True),
        ("postgresql+asyncpg:///agentic_dev", True),
        ("postgresql+asyncpg://agentic:agentic@db.example.com:5432/agentic_dev", False),
        ("postgresql+asyncpg://agentic:agentic@10.0.0.5/agentic_dev", False),
    ],
)
def test_is_local_database_url(url: str, expected: bool) -> None:
    assert is_local_database_url(url) is expected


def test_remote_database_is_refused_without_force() -> None:
    def never_called() -> AsyncSession:
        raise AssertionError("nenhuma sessão deveria ser aberta")

    with pytest.raises(NonLocalDatabaseError):
        asyncio.run(
            seed_database(
                never_called,
                database_url="postgresql+asyncpg://agentic:agentic@db.example.com:5432/agentic_dev",
            )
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
    assert count(PersonalAccessToken) == 2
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


def test_running_twice_is_a_no_op(fresh_database: str) -> None:
    run_seed(fresh_database)
    result = run_seed(fresh_database)

    assert result.status == "already_seeded"
    assert result.session_cookie is None
    assert result.personal_token is None
    assert count(User) == 4
    assert count(PersonalAccessToken) == 2


def test_existing_data_without_the_marker_is_refused(fresh_database: str) -> None:
    async def add_project() -> None:
        async with db.session() as session:
            session.add(Project(name="Outro projeto", repo_url="https://github.com/acme/outro"))
            await session.commit()

    asyncio.run(add_project())
    with pytest.raises(ExistingDataError):
        run_seed(fresh_database)
    assert count(User) == 0


def test_reset_discards_and_reseeds(fresh_database: str) -> None:
    run_seed(fresh_database)

    async def add_project() -> None:
        async with db.session() as session:
            session.add(Project(name="Projeto extra", repo_url="https://github.com/acme/extra"))
            await session.commit()

    asyncio.run(add_project())
    assert count(Project) == 1

    result = run_seed(fresh_database, reset=True)

    assert result.status == "created"
    assert count(Project) == 0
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
