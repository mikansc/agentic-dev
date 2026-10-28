import tests.settings_env  # noqa: F401  (must run before the app is built)
import asyncio
import os
import uuid
from collections.abc import Awaitable, Callable, Iterator
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.pool import NullPool

import app.models  # noqa: F401
from app.core.config import get_settings
from app.core.database import Base, db
from app.core.security import hash_token
from app.main import create_app
from app.models import User, UserRole, UserSession, UserStatus
from app.models.mixins import utcnow
from app.schemas.personal_token import PersonalTokenCreate
from app.services import personal_tokens, repo_access, sessions
from app.services.connection_manager import manager
from app.services.github_client import GitHubRepo
from tests.settings_env import PUBLIC_URL

ADMIN_EMAIL = "admin@example.com"
ADMIN_LOGIN = "admin"
# Every browser request of the app carries its own origin; cookie writes without it are refused (FR-017).
ORIGIN = {"Origin": PUBLIC_URL}


@pytest.fixture
def database_url(tmp_path: Path) -> str:
    # Set AGENTIC_TEST_DATABASE_URL (e.g. postgresql+asyncpg://.../agentic_test) to run against PostgreSQL.
    return os.environ.get("AGENTIC_TEST_DATABASE_URL") or f"sqlite+aiosqlite:///{tmp_path / 'test.db'}"


def reset_database(database_url: str) -> None:
    # NullPool: the schema is created on a different event loop than the one TestClient runs the app on.
    db.configure(database_url, poolclass=NullPool)

    async def create_schema() -> None:
        assert db.engine is not None
        async with db.engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(create_schema())
    manager._runners.clear()
    manager._clients.clear()


@pytest.fixture
def client(database_url: str) -> Iterator[TestClient]:
    """The app signed in as an active admin (cookie session), like the UI after a GitHub login.

    The admin exists before the lifespan runs, so the root bootstrap finds an admin and creates nobody.
    """
    settings = get_settings()
    original = (settings.heartbeat_timeout_seconds, settings.heartbeat_check_interval_seconds)
    settings.heartbeat_timeout_seconds = 30.0
    settings.heartbeat_check_interval_seconds = 0.2
    reset_database(database_url)
    admin = make_user(email=ADMIN_EMAIL, github_login=ADMIN_LOGIN, role="admin")
    cookie = make_session(admin.id)
    with TestClient(create_app()) as test_client:
        sign_in(test_client, cookie)
        yield test_client
    settings.heartbeat_timeout_seconds, settings.heartbeat_check_interval_seconds = original


@pytest.fixture(autouse=True)
def github_repo_access(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    """Grants every user access to every repository, so tests that are not about GitHub can create
    projects offline. Tests marked `real_github` go through the real check with GitHub mocked (respx)."""
    repo_access.clear_cache()
    if request.node.get_closest_marker("real_github"):
        return

    async def granted(session: AsyncSession, user: Any, repo_url: str) -> GitHubRepo:
        owner, repo = repo_access.parse_repo_url(repo_url)
        return GitHubRepo(
            full_name=f"{owner}/{repo}",
            html_url=f"https://github.com/{owner}/{repo}",
            default_branch="main",
            private=False,
            owner=owner,
        )

    monkeypatch.setattr(repo_access, "require_access", granted)


@pytest.fixture
def anonymous_client(client: TestClient) -> TestClient:
    """Same app and database as `client`, without any credential."""
    return TestClient(client.app)


@pytest.fixture
def login_as(client: TestClient) -> Callable[..., tuple[TestClient, User]]:
    """Factory of clients signed in as a new user: `login_as(role="member")` → (client, user)."""

    def factory(role: str = "member", **fields: Any) -> tuple[TestClient, User]:
        user = make_user(role=role, **fields)
        other = TestClient(client.app)
        sign_in(other, make_session(user.id))
        return other, user

    return factory


def sign_in(test_client: TestClient, cookie: str) -> None:
    test_client.cookies.set(sessions.SESSION_COOKIE, cookie)
    test_client.headers.update(ORIGIN)


def run_db[T](work: Callable[[AsyncSession], Awaitable[T]]) -> T:
    """Runs `work` in its own session and event loop, to set up or inspect state the API cannot reach."""

    async def run() -> T:
        async with db.session() as session:
            result = await work(session)
            await session.commit()
            return result

    return asyncio.run(run())


def make_user(
    *,
    email: str | None = None,
    role: str = "member",
    status: str = "active",
    github_login: str | None = None,
    github_id: int | None | str = "auto",
    is_root: bool = False,
    invited_by_id: uuid.UUID | None = None,
) -> User:
    """A user as left by a GitHub login (active, linked) unless `status="pending"` is asked for.

    `github_id="auto"` links any non-pending user to a random GitHub account; pass None to leave it unlinked.
    """
    suffix = uuid.uuid4().hex[:8]
    linked = status != "pending"

    async def work(session: AsyncSession) -> User:
        user = User(
            email=email or f"user-{suffix}@example.com",
            role=UserRole(role),
            status=UserStatus(status),
            github_login=github_login or (f"user-{suffix}" if linked else None),
            github_id=(int(uuid.uuid4().int % 10**9) if linked else None) if github_id == "auto" else github_id,  # type: ignore[arg-type]
            is_root=is_root,
            invited_by_id=invited_by_id,
        )
        session.add(user)
        await session.flush()
        return user

    return run_db(work)


def make_session(user_id: uuid.UUID) -> str:
    """Cookie value of a new session of `user_id`."""

    async def work(session: AsyncSession) -> str:
        return await sessions.create(session, user_id, "pytest")

    return run_db(work)


def get_user(email: str = ADMIN_EMAIL) -> User:
    async def work(session: AsyncSession) -> User:
        user = await session.scalar(select(User).where(User.email == email))
        assert user is not None
        return user

    return run_db(work)


def user_with_login(github_login: str, role: str = "member") -> User:
    """The user with this GitHub login, created (active, with `role`) when missing."""

    async def find(session: AsyncSession) -> User | None:
        found: User | None = await session.scalar(select(User).where(User.github_login == github_login))
        return found

    return run_db(find) or make_user(github_login=github_login, role=role)


def issue(owner: uuid.UUID | str | None = None, scope: str = "write", name: str | None = None) -> tuple[str, str]:
    """(id, plaintext) of a new personal access token of `owner`: a user id, a GitHub login (that user,
    created as a member when missing) or, by default, the fixture's admin."""
    if owner is None:
        owner_id = get_user().id
    elif isinstance(owner, str):
        owner_id = user_with_login(owner).id
    else:
        owner_id = owner

    async def work(session: AsyncSession) -> tuple[str, str]:
        data = PersonalTokenCreate(name=name or f"t-{uuid.uuid4().hex[:8]}", scope=scope)
        issued = await personal_tokens.issue(session, owner_id, data)
        return str(issued.id), issued.token

    return run_db(work)


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def expire_session(cookie: str, ago: timedelta = timedelta(seconds=1)) -> None:
    async def work(session: AsyncSession) -> None:
        row = await session.scalar(select(UserSession).where(UserSession.token_hash == hash_token(cookie)))
        assert row is not None
        row.expires_at = utcnow() - ago

    run_db(work)


def make_project(client: TestClient, **overrides: Any) -> dict[str, Any]:
    payload = {"name": "Demo", "repo_url": "https://github.com/acme/demo", **overrides}
    response = client.post("/api/v1/projects", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


AGENT = {"name": "Backend Senior Developer", "model": "claude-sonnet", "prompt": "Implement it", "skills": ["git"]}


def make_agent(client: TestClient, project_id: str, **overrides: Any) -> dict[str, Any]:
    payload = {**AGENT, **overrides}
    payload.setdefault("prompt", f"You are {payload['name']}.")
    response = client.post(f"/api/v1/projects/{project_id}/agents", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def put_inline_pipeline(
    client: TestClient,
    project_id: str,
    *,
    phases: dict[str, list[dict[str, Any]]] | None = None,
    columns: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Sets pipelines written in the old inline style (`{"agents": [{name, ...}]}`) by creating
    catalog agents on the fly (reused by name) and referencing them as steps."""
    ids: dict[str, str] = {a["name"]: a["id"] for a in client.get(f"/api/v1/projects/{project_id}/agents").json()}

    def steps(specs: list[dict[str, Any]]) -> list[dict[str, Any]]:
        out = []
        for spec in specs:
            if spec["name"] not in ids:
                fields = {k: spec[k] for k in ("model", "prompt", "skills", "command", "can_write") if k in spec}
                agent = make_agent(client, project_id, **{"model": None, "skills": [], **fields, "name": spec["name"]})
                ids[spec["name"]] = agent["id"]
            out.append({"agent_id": ids[spec["name"]], "chain_previous": spec.get("chain_previous", False)})
        return out

    body: dict[str, Any] = {
        "phases": {phase: steps(specs) for phase, specs in (phases or {}).items()},
        "columns": {
            col: {"steps": steps(cfg.get("agents", [])), "auto_advance": cfg.get("auto_advance", False)}
            for col, cfg in (columns or {}).items()
        },
    }
    response = client.put(f"/api/v1/projects/{project_id}/pipeline", json=body)
    assert response.status_code == 200, response.text
    return response.json()


# ---------- card chains (feature 016) ----------


def make_chain(
    client: TestClient,
    project_id: str,
    names: tuple[str, ...] = ("Planner", "Coder", "Reviewer"),
    *,
    column: str = "doing",
    chain_previous: bool = True,
    auto_advance: bool = False,
) -> list[dict[str, Any]]:
    """Catalog agents set as the column's chain, in order; every step after the first chains the
    previous output unless `chain_previous=False`. Replaces the project's other pipelines."""
    agents = [make_agent(client, project_id, name=name, model=None, skills=[]) for name in names]
    steps = [{"agent_id": a["id"], "chain_previous": chain_previous and i > 0} for i, a in enumerate(agents)]
    body = {"phases": {}, "columns": {column: {"steps": steps, "auto_advance": auto_advance}}}
    response = client.put(f"/api/v1/projects/{project_id}/pipeline", json=body)
    assert response.status_code == 200, response.text
    return agents


def set_card(card_id: str, **values: Any) -> None:
    """Writes card fields straight in the database (state the API only reaches through a runner)."""
    from app.models import CardStatus, KanbanColumn, TaskCard

    async def work(session: AsyncSession) -> None:
        card = await session.get(TaskCard, uuid.UUID(card_id))
        assert card is not None
        for key, value in values.items():
            if key == "status":
                value = CardStatus(value)
            elif key == "column":
                value = KanbanColumn(value)
            setattr(card, key, value)

    run_db(work)


def add_card_run(
    card: dict[str, Any],
    step_index: int,
    agent_id: str,
    status: str,
    *,
    output: str = "",
    job_id: uuid.UUID | None = None,
    column: str = "doing",
) -> uuid.UUID:
    """An AgentRun of the card's column chain, as a dispatched job leaves it; returns its job id."""
    from app.models import AgentRun, AgentRunStatus, PipelineScope

    job = job_id or uuid.uuid4()

    async def work(session: AsyncSession) -> None:
        session.add(
            AgentRun(
                project_id=uuid.UUID(card["project_id"]),
                job_id=job,
                card_id=uuid.UUID(card["id"]),
                scope=PipelineScope.COLUMN,
                target=column,
                step_index=step_index,
                agent_id=uuid.UUID(agent_id),
                agent_snapshot={"name": "agent", "version": 1},
                output=output,
                status=AgentRunStatus(status),
            )
        )

    run_db(work)
    return job


def chain_card(client: TestClient, project_id: str, status: str = "failed", **values: Any) -> dict[str, Any]:
    """A standalone card placed in Doing with `status`, without dispatching anything."""
    response = client.post(f"/api/v1/projects/{project_id}/cards", json={"title": "Fix login"})
    assert response.status_code == 201, response.text
    card: dict[str, Any] = response.json()
    set_card(card["id"], column="doing", status=status, branch_name="feature/fix-login", **values)
    return card
