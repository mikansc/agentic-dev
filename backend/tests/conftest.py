import tests.settings_env  # noqa: F401  (must run before the app is built)
import asyncio
import contextlib
import json
import os
import tempfile
import uuid
from collections.abc import Awaitable, Callable, Iterator
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.dialects.sqlite.aiosqlite import AsyncAdapt_aiosqlite_connection
from sqlalchemy.engine import Engine
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool

import app.models  # noqa: F401
from app.core.config import get_settings
from app.core.database import Base, db
from app.core.security import generate_session_token, hash_token
from app.models import User, UserRole, UserSession, UserStatus
from app.models.mixins import utcnow
from app.schemas.personal_token import PersonalTokenCreate
from app.services import personal_tokens, repo_access, sessions
from app.services import runners as runner_service
from app.services.connection_manager import manager
from app.services.github_client import GitHubRepo
from tests.settings_env import PUBLIC_URL

ADMIN_EMAIL = "admin@example.com"
ADMIN_LOGIN = "admin"
# Every browser request of the app carries its own origin; cookie writes without it are refused (FR-017).
ORIGIN = {"Origin": PUBLIC_URL}

# Workers of `-n auto` (pyproject.toml). Each one is a whole app process (~450 MB with LiteLLM and the MCP SDK): one
# per core left a machine swapping with a few runs at once, and past 4 the suite got no faster, only costlier.
MAX_AUTO_WORKERS = 4


@pytest.hookimpl(optionalhook=True)
def pytest_xdist_auto_num_workers(config: pytest.Config) -> int | None:
    """xdist's count of cores for `-n auto`, up to MAX_AUTO_WORKERS; PYTEST_XDIST_AUTO_NUM_WORKERS or `-n N` still
    set any number."""
    if os.environ.get("PYTEST_XDIST_AUTO_NUM_WORKERS"):
        return None  # xdist's own hook reads it
    from xdist.plugin import pytest_xdist_auto_num_workers as xdist_auto_num_workers

    return min(MAX_AUTO_WORKERS, xdist_auto_num_workers(config))


_SCHEMA_TEMPLATE_BYTES: bytes | None = None

_SQLITE_TEST_PRAGMAS = """
PRAGMA synchronous = OFF;
PRAGMA temp_store = MEMORY;
PRAGMA cache_size = -64000;
PRAGMA busy_timeout = 5000;
PRAGMA journal_mode = MEMORY;
"""


@event.listens_for(Engine, "connect")
def _configure_sqlite_for_tests(dbapi_connection: Any, _connection_record: Any) -> None:
    """Trade durability for speed in ephemeral per-test SQLite databases.

    As one script: on aiosqlite each statement is a round trip to the connection's thread, and with NullPool
    every session opens a new connection.
    """
    module = type(dbapi_connection).__module__
    if module.startswith("sqlalchemy.dialects.sqlite"):  # aiosqlite, adapted by SQLAlchemy
        dbapi_connection.run_async(lambda connection: connection.executescript(_SQLITE_TEST_PRAGMAS))
    elif module.startswith("sqlite3"):
        dbapi_connection.executescript(_SQLITE_TEST_PRAGMAS)


def _get_schema_template_bytes() -> bytes:
    """Builds the empty SQLite schema once per worker process and caches its raw bytes."""
    global _SCHEMA_TEMPLATE_BYTES
    if _SCHEMA_TEMPLATE_BYTES is None:
        with tempfile.TemporaryDirectory() as tmpdir:
            template_path = Path(tmpdir) / "template.db"
            engine = create_engine(f"sqlite:///{template_path}")
            Base.metadata.create_all(engine)
            engine.dispose()
            _SCHEMA_TEMPLATE_BYTES = template_path.read_bytes()
    return _SCHEMA_TEMPLATE_BYTES


def _sqlite_file_path(url: str | None) -> Path | None:
    if not url:
        return None
    for prefix in ("sqlite+aiosqlite:///", "sqlite:///"):
        if url.startswith(prefix):
            raw = url.removeprefix(prefix)
            if raw and raw != ":memory:" and not raw.startswith("file:"):
                return Path(raw)
    return None


@pytest.fixture(scope="session")
def sqlite_database_path(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The SQLite file of every test of the worker: `reset_database` puts a new file at this path for each test,
    so one engine, with the SQL it already compiled, serves all of them."""
    return tmp_path_factory.mktemp("database") / "test.db"


@pytest.fixture
def database_url(sqlite_database_path: Path) -> str:
    # Set AGENTIC_TEST_DATABASE_URL (e.g. postgresql+asyncpg://.../agentic_test) to run against PostgreSQL.
    return os.environ.get("AGENTIC_TEST_DATABASE_URL") or f"sqlite+aiosqlite:///{sqlite_database_path}"


async def _stop_without_waiting(self: AsyncAdapt_aiosqlite_connection) -> None:
    """Closes a terminated connection without awaiting its worker thread.

    Each test runs on its own event loop. One that ends with a query in flight leaves a worker thread dead
    ("Event loop is closed" when it delivers the result), and the graceful close SQLAlchemy later schedules
    for that connection awaits the thread forever, hanging a following test's teardown on the same worker.
    """
    self._terminate_force_close()


AsyncAdapt_aiosqlite_connection._terminate_graceful_close = _stop_without_waiting  # type: ignore[method-assign]


def _use_engine(database_url: str) -> None:
    """Points the app at `database_url`, keeping the engine while the URL stays the same.

    SQLAlchemy caches compiled SQL per engine; an engine per test compiled every statement of every test again,
    about half the cost of a typical test. The worker's tests share the engine, so a test that attaches listeners
    to it removes them before it ends.
    """
    if db.engine is None or db.engine.url.render_as_string(hide_password=False) != database_url:
        # NullPool: the schema is created on a different event loop than the one TestClient runs the app on,
        # and a pooled connection would outlive the file it was opened on.
        db.configure(database_url, poolclass=NullPool)


def reset_database(database_url: str) -> None:
    db_path = _sqlite_file_path(database_url)
    if db_path is not None and database_url.startswith("sqlite+aiosqlite:///"):
        # A new file at the path rather than new contents in the old one: a connection a previous test left open
        # keeps the file it was opened on, as when each test had a path of its own.
        fresh = db_path.with_name(f"{db_path.name}.fresh")
        fresh.write_bytes(_get_schema_template_bytes())
        os.replace(fresh, db_path)
        _use_engine(database_url)
    else:
        _use_engine(database_url)

        async def create_schema() -> None:
            assert db.engine is not None
            async with db.engine.begin() as conn:
                await conn.run_sync(Base.metadata.drop_all)
                await conn.run_sync(Base.metadata.create_all)

        asyncio.run(create_schema())
    manager.clear()
    # Slot locks are bound to the event loop that first waits on them; each test has its own loop.
    from app.services.orchestrator import orchestrator

    orchestrator._slot_locks.clear()
    # The reconnect grace registry is memory state, like the sessions it mirrors.
    orchestrator.clear_lost_jobs()


async def _app_tasks() -> set[asyncio.Task[Any]]:
    """The tasks running on the app's event loop, but the caller's."""
    return asyncio.all_tasks() - {asyncio.current_task()}


async def _finish_background_work(running: set[asyncio.Task[Any]]) -> None:
    """Waits for the tasks the app started besides `running`: the work it shields from a cancelled handler (a
    runner's disconnect, a finished job).

    Closing a test socket cancels its handler, and that work goes on in the background; still running when the
    test's event loop closes, it is cancelled with a query in flight, and the driver's thread fails to hand back
    the result ("Event loop is closed").
    """
    pending = await _app_tasks() - running
    if pending:
        await asyncio.wait(pending, timeout=5)


@pytest.fixture
def client(database_url: str) -> Iterator[TestClient]:
    """The app signed in as an active admin (cookie session), like the UI after a GitHub login.

    The admin exists before the lifespan runs, so the root bootstrap finds an admin and creates nobody.
    """
    settings = get_settings()
    original = (
        settings.heartbeat_timeout_seconds,
        settings.heartbeat_check_interval_seconds,
        settings.runner_reconnect_grace_seconds,
    )
    settings.heartbeat_timeout_seconds = 30.0
    settings.heartbeat_check_interval_seconds = 0.2
    # Every test starts with the default grace; a test that needs the pre-v15 behavior sets it to 0 itself.
    settings.runner_reconnect_grace_seconds = 180.0
    reset_database(database_url)

    db_path = _sqlite_file_path(database_url)
    if db_path is not None and database_url.startswith("sqlite+aiosqlite:///"):
        sync_engine = create_engine(f"sqlite:///{db_path}")
        try:
            with Session(sync_engine) as sync_session:
                admin = User(
                    email=ADMIN_EMAIL,
                    role=UserRole.ADMIN,
                    status=UserStatus.ACTIVE,
                    github_login=ADMIN_LOGIN,
                    github_id=int(uuid.uuid4().int % 10**9),
                )
                sync_session.add(admin)
                sync_session.flush()
                cookie, digest = generate_session_token()
                now = utcnow()
                sync_session.add(
                    UserSession(
                        user_id=admin.id,
                        token_hash=digest,
                        created_at=now,
                        last_seen_at=now,
                        expires_at=now + sessions.SESSION_TTL,
                        user_agent="pytest",
                    )
                )
                sync_session.commit()
        finally:
            sync_engine.dispose()
    else:

        async def seed_admin_session(session: AsyncSession) -> str:
            admin = User(
                email=ADMIN_EMAIL,
                role=UserRole.ADMIN,
                status=UserStatus.ACTIVE,
                github_login=ADMIN_LOGIN,
                github_id=int(uuid.uuid4().int % 10**9),
            )
            session.add(admin)
            await session.flush()
            return await sessions.create(session, admin.id, "pytest")

        cookie = run_db(seed_admin_session)
    # Imported here, not with the module: xdist's controller loads this conftest but runs no test, and the app
    # (LiteLLM, the MCP SDK) is about 300 MB of memory per process.
    from app.main import create_app

    with TestClient(create_app()) as test_client:
        sign_in(test_client, cookie)
        assert test_client.portal is not None
        lifespan_tasks = test_client.portal.call(_app_tasks)
        yield test_client
        test_client.portal.call(_finish_background_work, lifespan_tasks)
    settings.heartbeat_timeout_seconds, settings.heartbeat_check_interval_seconds = original[:2]
    settings.runner_reconnect_grace_seconds = original[2]


@pytest.fixture
def foreign_keys(client: TestClient) -> Iterator[None]:
    """Foreign keys enforced for the test: PostgreSQL always does; SQLite only on request.

    For flushes that insert rows of models no writing relationship links: the unit of work does not order them, and
    without this SQLite accepts a child row inserted before its parent that PostgreSQL refuses.
    The engine also serves the worker's next tests, so the listener goes away with this one."""
    assert db.engine is not None
    if db.engine.dialect.name != "sqlite":
        yield
        return
    engine = db.engine.sync_engine

    def enforce_foreign_keys(connection: Any, _record: Any) -> None:
        connection.cursor().execute("PRAGMA foreign_keys=ON")

    event.listen(engine, "connect", enforce_foreign_keys)
    try:
        yield
    finally:
        event.remove(engine, "connect", enforce_foreign_keys)


@pytest.fixture(autouse=True)
def github_repo_access(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    """Grants every user access to every repository, so tests that are not about GitHub can create
    projects and dispatch offline. Tests marked `real_github` go through the real check with GitHub mocked
    (respx)."""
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

    async def dispatch_granted(session: AsyncSession, user: Any, repo_url: str) -> str:
        return "granted"

    monkeypatch.setattr(repo_access, "require_access", granted)
    monkeypatch.setattr(repo_access, "_dispatch_access", dispatch_granted)


# `max_parallel` of the test machines (D6); None keeps the `runners` default.
_machine_limit: list[int | None] = [None]


@pytest.fixture(autouse=True)
def machine_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    """Applies `set_machine_limit` to the machines that register after it was called."""
    _machine_limit[0] = None
    register = runner_service.register

    async def limited(session: AsyncSession, *args: Any) -> Any:
        runner = await register(session, *args)
        if _machine_limit[0] is not None:
            runner.max_parallel = _machine_limit[0]
            await session.commit()
        return runner

    monkeypatch.setattr(runner_service, "register", limited)


def set_machine_limit(max_parallel: int) -> None:
    """The `max_parallel` of every test machine: the sessions online now and those that register later."""
    _machine_limit[0] = max_parallel
    for conn in manager._runners.values():
        conn.max_parallel = max_parallel


def other_client(client: TestClient, **options: Any) -> TestClient:
    """Another browser of `client`'s app (no cookies of its own; `options` as for TestClient), served on the app's
    event loop, as one server serves every browser.

    On its own, a client not entered with `with` runs each request and socket on an event loop of its own that
    closes as the call returns, cutting short the work the app shields from a cancelled handler (a runner's
    disconnect); on the app's loop that work ends before the test does (`_finish_background_work`).
    """
    other = TestClient(client.app, **options)
    other.portal = client.portal
    return other


@pytest.fixture
def anonymous_client(client: TestClient) -> TestClient:
    """Same app and database as `client`, without any credential."""
    return other_client(client)


@pytest.fixture
def login_as(client: TestClient) -> Callable[..., tuple[TestClient, User]]:
    """Factory of clients signed in as a new user: `login_as(role="member")` → (client, user)."""

    def factory(role: str = "member", **fields: Any) -> tuple[TestClient, User]:
        user = make_user(role=role, **fields)
        other = other_client(client)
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


def fail_project_creation(monkeypatch: pytest.MonkeyPatch) -> None:
    """Makes the real `create_project` fail after it wrote the project, board and default agents.

    The provisioning compensation tests (#338) inject the failure at the end of the real creation path, so
    the rollback has rows to undo: project, board, project agents and pipeline steps.
    """
    from app.services import projects
    from app.services.default_agents import ensure_default_agents as seed_default_agents

    async def failing_agents(session: AsyncSession, project: Any) -> None:
        await seed_default_agents(session, project)
        raise RuntimeError("simulated persistence failure after the default agents")

    monkeypatch.setattr(projects, "ensure_default_agents", failing_agents)


def provisioning_leftovers() -> tuple[int, int, int, int]:
    """Project, board, project-agent and project-step rows still stored after a failed provisioning (#338).

    Counts only project-scoped rows: the migrations seed global agents and steps, which must not be counted.
    """
    from app.models import Agent, KanbanBoard, PipelineStep, Project

    async def work(session: AsyncSession) -> tuple[int, int, int, int]:
        return (
            len((await session.scalars(select(Project.id))).all()),
            len((await session.scalars(select(KanbanBoard.id))).all()),
            len((await session.scalars(select(Agent.id).where(Agent.project_id.is_not(None)))).all()),
            len(
                (
                    await session.scalars(
                        select(PipelineStep.id).where(PipelineStep.project_id.is_not(None))
                    )
                ).all()
            ),
        )

    return run_db(work)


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
    # Tests written for the single-repository contract still pass repo_url/default_branch/etc.; they become
    # the first link. The helper also mirrors the first link's fields at the top level for those tests.
    repositories = overrides.pop("repositories", None)
    repo_url = overrides.pop("repo_url", "https://github.com/acme/demo")
    if repositories is None:
        repository: dict[str, Any] = {"repo_url": repo_url}
        for key in ("default_branch", "worktree_setup_command", "adr_dir", "alias"):
            if key in overrides:
                repository[key] = overrides.pop(key)
        repositories = [repository]
    payload = {"name": "Demo", "repositories": repositories, **overrides}
    response = client.post("/api/v1/projects", json=payload)
    assert response.status_code == 201, response.text
    body: dict[str, Any] = response.json()
    first = body["repositories"][0]
    for key in ("repo_url", "default_branch", "worktree_setup_command", "adr_dir"):
        body[key] = first[key]
    # The machine that serves this project in most tests: a runner token of the signed-in user whose
    # `register_runner` reports the project's repository (D3, D17).
    body["runner_token"] = machine_token(client, body, "dev-laptop")
    return body


# Repositories each test runner token reports in RUNNER_REGISTER (`repos`, D17).
RUNNER_REPOS: dict[str, list[str]] = {}


def issue_token(client: TestClient, scope: str = "runner", name: str | None = None, **extra: Any) -> dict[str, Any]:
    """A personal access token of the signed-in user, as POST /tokens returns it (with its value)."""
    payload = {"name": name or f"{scope}-{uuid.uuid4().hex[:8]}", "scope": scope, **extra}
    response = client.post("/api/v1/tokens", json=payload)
    assert response.status_code == 201, response.text
    issued: dict[str, Any] = response.json()
    return issued


def machine_token(client: TestClient, project: dict[str, Any], machine: str) -> str:
    """A runner token of a machine of the signed-in user that serves `project` (one token per machine, D4)."""
    token: str = issue_token(client, name=f"{machine}-{uuid.uuid4().hex[:8]}")["token"]
    repositories = project.get("repositories") or [{"repo_url": project["repo_url"]}]
    RUNNER_REPOS[token] = [repo_slug(repository["repo_url"]) for repository in repositories]
    return token


def repo_slug(url: str) -> str:
    from app.services.runners import repo_slug as slug

    value = slug(url)
    assert value is not None, url
    return value


AGENT = {"name": "Backend Senior Developer", "prompt": "Implement it", "skills": ["git"]}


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
    columns: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Sets pipelines written in the old inline style (`{"agents": [{name, ...}]}`) by creating
    catalog agents on the fly (reused by name) and referencing them as steps."""
    ids: dict[str, str] = {a["name"]: a["id"] for a in client.get(f"/api/v1/projects/{project_id}/agents").json()}

    def steps(specs: list[dict[str, Any]]) -> list[dict[str, Any]]:
        out = []
        for spec in specs:
            if spec["name"] not in ids:
                fields = {k: spec[k] for k in ("prompt", "skills", "command", "can_write") if k in spec}
                agent = make_agent(client, project_id, **{"skills": [], **fields, "name": spec["name"]})
                ids[spec["name"]] = agent["id"]
            out.append({"agent_id": ids[spec["name"]]})
        return out

    result: dict[str, Any] = {}
    if columns:
        result["columns"] = set_column_pipelines(
            client,
            project_id,
            {col: (steps(cfg.get("agents", [])), cfg.get("auto_advance", False)) for col, cfg in columns.items()},
        )
    return result


def make_epic(client: TestClient, project_id: str, **overrides: Any) -> dict[str, Any]:
    payload = {"title": "Auth", "objective": "Login with GitHub", "prd": "# Auth\n## Requisitos\n- RF-01 Login", **overrides}
    response = client.post(f"/api/v1/projects/{project_id}/epics", json=payload)
    assert response.status_code == 201, response.text
    epic: dict[str, Any] = response.json()
    return epic


def make_epic_cards(
    client: TestClient, project_id: str, epic_id: str, titles: list[str], *, board_id: str | None = None
) -> list[dict[str, Any]]:
    """Cards of an epic in the Backlog of `board_id` (the default board when omitted), in order."""
    cards = []
    for title in titles:
        body: dict[str, Any] = {"title": title, "epic_id": epic_id}
        if board_id is not None:
            body["board_id"] = board_id
        response = client.post(f"/api/v1/projects/{project_id}/cards", json=body)
        assert response.status_code == 201, response.text
        cards.append(response.json())
    return cards


def default_board(client: TestClient, project_id: str) -> dict[str, Any]:
    boards = client.get(f"/api/v1/projects/{project_id}/boards").json()
    return next(b for b in boards if b["is_default"])


def edit_columns(client: TestClient, board_id: str, changes: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Saves the board's columns with `changes` (by column key) applied: role, auto_merge, auto_archive..."""
    current = client.get(f"/api/v1/boards/{board_id}/columns").json()
    keys = ("key", "name", "description", "auto_advance", "role", "auto_merge", "auto_archive")
    columns = [{**{k: c[k] for k in keys}, **changes.get(c["key"], {})} for c in current["columns"]]
    response = client.put(
        f"/api/v1/boards/{board_id}/columns", json={"expected_version": current["columns_version"], "columns": columns}
    )
    assert response.status_code == 200, response.text
    return response.json()


def set_column_pipelines(
    client: TestClient,
    project_id: str,
    columns: dict[str, tuple[list[dict[str, Any]], bool]],
    *,
    board_id: str | None = None,
) -> dict[str, Any]:
    """Sets the agents and auto-advance of columns of a board (the default one when omitted);
    returns `{column: {"steps", "auto_advance"}}` as the project pipeline did before feature 026."""
    board = board_id or default_board(client, project_id)["id"]
    response = client.put(
        f"/api/v1/boards/{board}/pipeline", json={"columns": {col: steps for col, (steps, _) in columns.items()}}
    )
    assert response.status_code == 200, response.text
    pipeline = response.json()["columns"]
    for col, (_, auto_advance) in columns.items():
        r = client.put(f"/api/v1/boards/{board}/columns/{col}/auto-advance", json={"auto_advance": auto_advance})
        assert r.status_code == 200, r.text
    autos = {c["key"]: c["auto_advance"] for c in client.get(f"/api/v1/boards/{board}/columns").json()["columns"]}
    return {key: {"steps": pipeline[key], "auto_advance": autos[key]} for key in pipeline}


# ---------- card chains (feature 016) ----------


def make_chain(
    client: TestClient,
    project_id: str,
    names: tuple[str, ...] = ("Planner", "Coder", "Reviewer"),
    *,
    column: str = "doing",
    auto_advance: bool = False,
) -> list[dict[str, Any]]:
    """Catalog agents set as the column's chain, in order. Replaces that column's chain on the default board."""
    agents = [make_agent(client, project_id, name=name, skills=[]) for name in names]
    steps = [{"agent_id": a["id"]} for a in agents]
    set_column_pipelines(client, project_id, {column: (steps, auto_advance)})
    return agents


def set_card(card_id: str, **values: Any) -> None:
    """Writes card fields straight in the database (state the API only reaches through a runner)."""
    from app.models import CardStatus, TaskCard

    async def work(session: AsyncSession) -> None:
        card = await session.get(TaskCard, uuid.UUID(card_id))
        assert card is not None
        for key, value in values.items():
            if key == "status":
                value = CardStatus(value)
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


# ---------- discover (feature 019) ----------


def register_runner(ws: Any, token: str, name: str = "dev-laptop", *, sync: bool = True) -> dict[str, Any]:
    """Registers a fake Local Runner speaking the current protocol on an open /ws/runners session."""
    from app.schemas.ws_messages import RUNNER_PROTOCOL_VERSION

    ws.send_json(
        {
            "type": "RUNNER_REGISTER",
            "token": token,
            "runner_name": name,
            "system_info": {"os": "darwin", "root_dir": "/home/dev/code"},
            "repos": RUNNER_REPOS.get(token, []),
            "protocol_version": RUNNER_PROTOCOL_VERSION,
        }
    )
    reply: dict[str, Any] = ws.receive_json()
    assert reply["type"] == "RUNNER_REGISTERED", reply
    # Feature 028: the worktree reconciliation always follows the registration (research R2); a machine
    # that serves no project has nothing to reconcile and gets no message (AD-137).
    if sync:
        message: dict[str, Any] = ws.receive_json()
        assert message["type"] == "WORKTREE_SYNC", message
    return reply


@contextlib.contextmanager
def runner_online(client: TestClient, project: dict[str, Any], name: str = "dev-laptop") -> Iterator[Any]:
    """A fake runner connected to `project` for the duration of the block; yields its socket."""
    with client.websocket_connect("/ws/runners") as ws:
        register_runner(ws, project["runner_token"], name)
        yield ws


@contextlib.contextmanager
def machine_online(client: TestClient, token: str, name: str = "dev-laptop", *, sync: bool = True) -> Iterator[Any]:
    """A fake machine connected with `token`, for tests that need an owner's machine other than the
    project's default one (AD-137); yields its socket."""
    with client.websocket_connect("/ws/runners") as ws:
        register_runner(ws, token, name, sync=sync)
        yield ws


@contextlib.contextmanager
def running_card(client: TestClient) -> Iterator[tuple[dict[str, Any], dict[str, Any], Any]]:
    """A card dispatched to a connected runner; on exit the socket is closed and the app has handled the runner's
    disconnect, which flushes the logs, so the API reflects the flush.

    Shared by the log tests instead of one copy per module (review of PR #359)."""
    project = make_project(client)
    put_inline_pipeline(client, project["id"], columns={"doing": {"agents": [AGENT]}})
    epic = client.post(f"/api/v1/projects/{project['id']}/epics", json={"title": "D"}).json()
    card = client.post(f"/api/v1/epics/{epic['id']}/cards", json={"title": "Setup auth"}).json()
    assert client.portal is not None
    running = client.portal.call(_app_tasks)
    with client.websocket_connect("/ws/runners") as runner:
        register_runner(runner, project["runner_token"])
        client.post(f"/api/v1/cards/{card['id']}/move", json={"column": "doing"})
        yield project, card, runner
    # Closing the socket cancels its handler: the disconnect it shields goes on in the background.
    client.portal.call(_finish_background_work, running)


def sync_runner(ws: Any) -> list[dict[str, Any]]:
    """Round-trips a heartbeat, so every message the runner sent before is handled; returns what
    the cloud sent meanwhile (dispatches, cancels)."""
    ws.send_json({"type": "HEARTBEAT"})
    received: list[dict[str, Any]] = []
    while (msg := ws.receive_json())["type"] != "HEARTBEAT_ACK":
        received.append(msg)
    return received


def receive_until(ws: Any, message_type: str) -> dict[str, Any]:
    """Reads what the cloud sends until a `message_type` arrives (work done in the background, such as the context a
    finished step is answered with, is not covered by `sync_runner`'s round trip)."""
    while (msg := ws.receive_json())["type"] != message_type:
        pass
    return msg


def simulate_protocol(runner_id: uuid.UUID | str, protocol_version: int) -> None:
    """Records a registered runner as an older protocol.

    The minimum is 19, so a runner below it is refused at the socket; tests of the compatibility with older
    protocols register normally and downgrade the live connection (what dispatch and gating read)."""
    conn = manager.get_runner(uuid.UUID(str(runner_id)))
    assert conn is not None
    conn.protocol_version = protocol_version


def run_in_app[T](client: TestClient, work: Callable[[AsyncSession], Awaitable[T]]) -> T:
    """Like `run_db`, but on the app's event loop: needed when `work` talks to connected sockets
    (dispatching to a runner, broadcasting to browsers)."""

    async def run() -> T:
        async with db.session() as session:
            result = await work(session)
            await session.commit()
            return result

    assert client.portal is not None, "use inside the `client` fixture"
    return client.portal.call(run)


def get_idea(client: TestClient, idea_id: str) -> dict[str, Any]:
    """The idea as GET /ideas/{id} returns it (IdeaRead)."""
    from app.services import discover

    async def work(session: AsyncSession) -> dict[str, Any]:
        return (await discover.get_idea_read(session, uuid.UUID(idea_id))).model_dump(mode="json")

    return run_in_app(client, work)


def make_idea(
    client: TestClient,
    project_id: str,
    text: str = "Quero exportar relatórios em PDF",
    *,
    dispatch: bool = True,
) -> dict[str, Any]:
    """An idea whose refinement has started (`refining`, `started_at` set), written straight in the database:
    POST /projects/{pid}/ideas only registers it `awaiting`, and the card that starts it has no route yet (D7).

    It has the user's first message and, with `dispatch`, a running chat turn sent to the runner (failed at
    once when no runner is online); `dispatch=False` leaves it without any turn."""
    from app.models import DiscoverAuthor, DiscoverIdea, DiscoverMessageKind, DiscoverTurnKind, IdeaStatus
    from app.models.mixins import utcnow
    from app.services import discover
    from app.services.orchestrator import orchestrator

    # The signed-in user is the requester, as the route records it: the turn goes to their runners (D1).
    requester = get_user().id

    async def work(session: AsyncSession) -> dict[str, Any]:
        idea = DiscoverIdea(
            project_id=uuid.UUID(project_id),
            title=discover.idea_title(text),
            initial_text=text,
            status=IdeaStatus.REFINING,
            created_by_id=requester,
            started_at=utcnow(),
            started_by_id=requester,
        )
        session.add(idea)
        await session.flush()
        message = await discover.add_message(
            session, idea, author=DiscoverAuthor.USER, kind=DiscoverMessageKind.TEXT, body=text
        )
        turn = (
            await discover.start_turn(session, idea, DiscoverTurnKind.CHAT, message, requested_by=requester)
            if dispatch
            else None
        )
        await session.commit()
        if turn is not None:
            await orchestrator.dispatch_discover_turn(session, idea, turn)
        return (await discover.get_idea_read(session, idea.id)).model_dump(mode="json")

    return run_in_app(client, work)


def finish_discover_turn(
    client: TestClient,
    idea: dict[str, Any],
    envelope: dict[str, Any] | str,
    *,
    runner: Any = None,
    status: str = "success",
    error: str | None = None,
    session_id: str | None = "sess-1",
    session_reset: bool = False,
    usage: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Finishes the idea's active turn as the runner would (DISCOVER_FINISHED) and returns the idea.

    Through `runner`'s socket when given; otherwise straight into the orchestrator, as a runner
    of the idea's project."""
    from app.models import DiscoverIdea, DiscoverTurn
    from app.schemas.ws_messages import DiscoverFinished
    from app.services.connection_manager import RunnerConnection
    from app.services.orchestrator import orchestrator

    async def active_turn(session: AsyncSession) -> DiscoverTurn:
        found = await session.get(DiscoverIdea, uuid.UUID(idea["id"]))
        assert found is not None and found.active_turn_id is not None, "the idea has no active turn"
        turn = await session.get(DiscoverTurn, found.active_turn_id)
        assert turn is not None
        return turn

    turn = run_in_app(client, active_turn)
    msg = DiscoverFinished(
        type="DISCOVER_FINISHED",
        job_id=turn.job_id,
        idea_id=turn.idea_id,
        turn_id=turn.id,
        status=status,  # type: ignore[arg-type]
        output=envelope if isinstance(envelope, str) else json.dumps(envelope),
        error=error,
        session_id=session_id,
        session_reset=session_reset,
        usage=usage,
    )
    if runner is not None:
        runner.send_json(msg.model_dump(mode="json"))
        sync_runner(runner)
    else:
        conn = RunnerConnection(
            socket=_NullSocket(),
            runner_id=uuid.uuid4(),
            owner_id=uuid.uuid4(),
            token_id=uuid.uuid4(),
            name="fake",
            projects=frozenset({uuid.UUID(idea["project_id"])}),
        )
        assert client.portal is not None
        client.portal.call(orchestrator.handle_discover_finished, conn, msg)
    return get_idea(client, idea["id"])


class _NullSocket:
    async def send_json(self, data: Any) -> None:
        pass

    async def close(self, code: int = 1000, reason: str | None = None) -> None:
        pass


@pytest.fixture
def card_jobs_to_any_runner(monkeypatch: pytest.MonkeyPatch) -> None:
    """Lifts the protocol-23 floor of card jobs (epic 04edd5a0, D5) so a test can still reach what the cloud does for
    a card job running on an older runner: the effort notice, the outdated-runner fallback and the v15 translation
    stay in the code for jobs already in flight when a runner is replaced, but a new card job never gets there."""
    monkeypatch.setattr("app.services.orchestrator.CARD_CONTEXT_PROTOCOL_VERSION", 0)


def seed_decisions(epic_id: str, keys: list[str], *, removed: tuple[str, ...] = ()) -> None:
    """Technical decisions straight in the database, titled `Decisão <key>`; keys in `removed` are marked removed."""
    from app.models import TechDecision, TechDecisionVersion, TechRound
    from app.models.enums import TechRoundKind

    async def work(session: AsyncSession) -> None:
        round_ = TechRound(epic_id=uuid.UUID(epic_id), kind=TechRoundKind.INITIAL, seq=1, closed_at=utcnow())
        session.add(round_)
        await session.flush()
        for position, key in enumerate(keys, start=1):
            decision = TechDecision(
                epic_id=uuid.UUID(epic_id),
                key=key,
                position=position,
                removed_at=utcnow() if key in removed else None,
            )
            session.add(decision)
            await session.flush()
            session.add(
                TechDecisionVersion(
                    decision_id=decision.id,
                    version=1,
                    round_id=round_.id,
                    title=f"Decisão {key}",
                    description="d",
                    requirement_refs=[],
                    tradeoffs="t",
                    impacts="i",
                )
            )

    run_db(work)
