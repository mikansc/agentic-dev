"""Root administrator bootstrap and required settings (US3, FR-005 to FR-007)."""

from pathlib import Path

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.main import create_app
from app.models import AuditEvent, User
from tests.conftest import make_user, reset_database, run_db
from tests.settings_env import TEST_ENV


@pytest.fixture
def empty_database(database_url: str) -> None:
    """Schema without users: the lifespan of the next app decides who gets created."""
    reset_database(database_url)


def users() -> list[tuple[str, str, str, bool]]:
    async def work(session: AsyncSession) -> list[tuple[str, str, str, bool]]:
        rows = await session.scalars(select(User).order_by(User.created_at))
        return [(u.email, u.role.value, u.status.value, u.is_root) for u in rows]

    return run_db(work)


def audit() -> list[str]:
    async def work(session: AsyncSession) -> list[str]:
        return [e.type.value for e in await session.scalars(select(AuditEvent))]

    return run_db(work)


def start_app() -> None:
    with TestClient(create_app()):
        pass


def test_a_new_instance_creates_the_root_admin(empty_database: None) -> None:
    start_app()
    assert users() == [("root@example.com", "admin", "pending", True)]
    assert audit() == ["root_created"]


def test_restarting_creates_nobody(empty_database: None, monkeypatch: pytest.MonkeyPatch) -> None:
    start_app()
    monkeypatch.setattr(get_settings(), "root_admin_email", "someone-else@example.com")
    start_app()
    assert users() == [("root@example.com", "admin", "pending", True)]


def test_an_existing_admin_means_no_root(empty_database: None) -> None:
    make_user(email="boss@example.com", role="admin")
    start_app()
    assert users() == [("boss@example.com", "admin", "active", False)]


def test_a_member_with_the_root_email_is_left_alone(empty_database: None) -> None:
    make_user(email="root@example.com", role="member")
    start_app()
    assert users() == [("root@example.com", "member", "active", False)]


@pytest.mark.parametrize("missing", ["AGENTIC_ROOT_ADMIN_EMAIL", "AGENTIC_GITHUB_CLIENT_ID", "AGENTIC_PUBLIC_URL"])
def test_required_settings_must_be_present(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, missing: str) -> None:
    monkeypatch.chdir(tmp_path)  # no .env file around
    monkeypatch.delenv(missing)
    with pytest.raises(ValidationError) as error:
        Settings()
    field = missing.removeprefix("AGENTIC_").lower()
    assert field in str(error.value)


def test_encryption_key_must_be_a_fernet_key(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("AGENTIC_TOKEN_ENCRYPTION_KEY", "not-a-key")
    with pytest.raises(ValidationError, match="Fernet"):
        Settings()
    monkeypatch.setenv("AGENTIC_TOKEN_ENCRYPTION_KEY", Fernet.generate_key().decode())
    assert Settings().token_encryption_key


def test_public_url_drives_cookies_and_origins(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("AGENTIC_PUBLIC_URL", "https://x.onrender.com/")
    settings = Settings()
    assert settings.cookie_secure
    assert settings.github_redirect_uri == "https://x.onrender.com/api/v1/auth/github/callback"
    assert "https://x.onrender.com" in settings.allowed_origins
    assert TEST_ENV["AGENTIC_PUBLIC_URL"] == "http://testserver"
