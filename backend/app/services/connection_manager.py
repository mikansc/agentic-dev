"""Tracks live WebSocket connections: Local Runners (/ws/runners) and browsers (/ws/clients)."""

import asyncio
import logging
import time
import uuid
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from typing import Any, Protocol

from pydantic import BaseModel

from app.core.harnesses import HARNESS_REGISTRY, MissingHarnesses
from app.models.enums import JobKind, ModelHarness
from app.schemas.ws_messages import CloneDeleteResult, RunnerStatusEvent

logger = logging.getLogger(__name__)


class JsonSocket(Protocol):
    async def send_json(self, data: Any) -> None: ...
    async def close(self, code: int = 1000, reason: str | None = None) -> None: ...


@dataclass(frozen=True)
class ActiveJob:
    """A job dispatched to a runner and not yet finished (feature 028, research R9)."""

    kind: JobKind
    task_id: uuid.UUID | None = None  # only for kind == card
    # The project whose clone the job works on (epic 2866c246, D2): lets the cloud check for active jobs
    # before asking the machine to delete that clone. None on jobs recorded before v11 kept it.
    project_id: uuid.UUID | None = None
    # The repository links whose clones the job uses (v16, D3).
    repository_ids: frozenset[uuid.UUID] = frozenset()
    takes_slot: bool = True


# First protocol version that understands CLONE_DELETE (epic 2866c246, D1).
CLONE_DELETE_PROTOCOL_VERSION = 11
# First protocol version that carries the step's reasoning effort (epic f075e931, D7/D11).
EFFORT_PROTOCOL_VERSION = 12
# First protocol version that claims its in-flight jobs on RUNNER_REGISTER (v15, runner disconnections).
JOB_CLAIM_PROTOCOL_VERSION = 15
# First protocol version that keys clones/worktrees by repository_id and supports multi-repo planning (v16, D3).
MULTI_REPO_PROTOCOL_VERSION = 16
# First protocol version that runs a card step's fallback model on an eligible failure (epic f80aaa16, D2).
FALLBACK_PROTOCOL_VERSION = 17
# First protocol version that puts the idea's `idea_context` in the prompt of a Discover session (epic a3d8de89, D8).
IDEA_CONTEXT_PROTOCOL_VERSION = 18
# First protocol version that runs a discover/technical turn's `fallback` (epic 3d2a411e, D2).
DISCOVER_FALLBACK_PROTOCOL_VERSION = 22
# How long a CLONE_DELETE may wait before the caller gives up (ADR D2): a later result arrives orphaned.
CLONE_DELETE_TIMEOUT_SECONDS = 60.0


@dataclass
class _PendingCloneDelete:
    """A CLONE_DELETE sent to one machine, still waiting for its correlated result (epic 2866c246, D2)."""

    runner_id: uuid.UUID
    project_id: uuid.UUID
    future: asyncio.Future[CloneDeleteResult]


# A runner session whose token was revoked or expired is closed with this code and reason (D3).
TOKEN_REVOKED_CLOSE_CODE = 1008
TOKEN_REVOKED_REASON = "Token revogado"

# Kinds that take one of the runner's slots; discover turns run outside the limit (FR-011).
SLOT_KINDS = frozenset({JobKind.CARD, JobKind.EPIC})
# `runners.max_parallel` of a machine whose session did not bring one (D6).
DEFAULT_MAX_PARALLEL = 2


@dataclass(eq=False)
class RunnerConnection:
    """The live session of one machine (v8, D5): its owner's token, and the projects it serves (D17)."""

    socket: JsonSocket
    runner_id: uuid.UUID
    owner_id: uuid.UUID
    token_id: uuid.UUID
    name: str
    # Projects whose repository the runner reported under its root folder (`repos`, RUNNER_REPOS).
    projects: frozenset[uuid.UUID] = frozenset()
    # Active repository links whose slug the runner reported under its root folder (v16, D3).
    repositories: frozenset[uuid.UUID] = frozenset()
    # CLI harnesses available on this machine (v10+ RUNNER_REGISTER/RUNNER_REPOS; v9 defaults to {"claude"}).
    harnesses: frozenset[str] = frozenset({ModelHarness.CLAUDE.value})
    protocol_version: int = 9
    # The machine's limit of card and epic jobs at once (`runners.max_parallel`, D6).
    max_parallel: int = DEFAULT_MAX_PARALLEL
    last_seen: float = field(default_factory=time.monotonic)
    # Jobs dispatched to this runner and not yet finished.
    active_jobs: dict[uuid.UUID, ActiveJob] = field(default_factory=dict)
    # RUNNER_DRAINING (D9): `stop` waits for the jobs above, so no new job goes here. Gone with the session.
    draining: bool = False
    # v15: the runner process's own id across reconnections, and the jobs it claims still to be running.
    session_id: str | None = None
    claimed_jobs: list[uuid.UUID] = field(default_factory=list)

    @property
    def slot_jobs(self) -> int:
        """Card and epic jobs in flight: what the runner's `max_parallel` limits."""
        return sum(1 for job in self.active_jobs.values() if job.kind in SLOT_KINDS and job.takes_slot)

    @property
    def has_free_slot(self) -> bool:
        return self.slot_jobs < self.max_parallel

    @property
    def supports_clone_delete(self) -> bool:
        """Whether the machine understands CLONE_DELETE (v11, D1): v9/v10 machines never receive it."""
        return self.protocol_version >= CLONE_DELETE_PROTOCOL_VERSION

    @property
    def supports_effort(self) -> bool:
        """Whether the machine understands a step's `effort` (v12, D7): older ones run the CLI default."""
        return self.protocol_version >= EFFORT_PROTOCOL_VERSION

    @property
    def supports_job_claim(self) -> bool:
        """Whether the machine re-claims its in-flight jobs on reconnection (v15): it gets the grace window."""
        return self.protocol_version >= JOB_CLAIM_PROTOCOL_VERSION

    @property
    def supports_multi_repo(self) -> bool:
        """Whether the machine speaks protocol v16+ for multi-repository planning/generation (D3)."""
        return self.protocol_version >= MULTI_REPO_PROTOCOL_VERSION

    @property
    def supports_fallback(self) -> bool:
        """Whether the machine runs a step's `fallback` (v17, D2): older ones run the card without it."""
        return self.protocol_version >= FALLBACK_PROTOCOL_VERSION

    @property
    def supports_discover_fallback(self) -> bool:
        """Whether the machine runs a discover/technical turn's `fallback` (v22, D2)."""
        return self.protocol_version >= DISCOVER_FALLBACK_PROTOCOL_VERSION

    def serves(self, project_id: uuid.UUID) -> bool:
        """Whether the machine has at least one active repository clone of the project (D3, D17)."""
        return project_id in self.projects

    def serves_repository(self, repository_id: uuid.UUID) -> bool:
        """Whether the machine has this repository link's clone under its root folder (v16, D3)."""
        return repository_id in self.repositories

    def serves_all(self, repository_ids: Iterable[uuid.UUID]) -> bool:
        """Whether the machine has clones for every repository in `repository_ids` (v16, D3)."""
        wanted = frozenset(repository_ids)
        return wanted <= self.repositories or wanted <= self.projects

    def supports(self, required: Iterable[str]) -> bool:
        """Whether the machine has every CLI harness in `required`."""
        return frozenset(required) <= self.harnesses

    def touch(self) -> None:
        self.last_seen = time.monotonic()


_REPO_SCOPED_OUTBOUND = frozenset(
    {
        "JOB_DISPATCH",
        "EPIC_DISPATCH",
        "DISCOVER_DISPATCH",
        "CLONE_REQUEST",
        "CLONE_DELETE",
        "WORKTREE_SYNC",
        "WORKTREE_RELEASE",
    }
)


def _payload(message: BaseModel | dict[str, Any]) -> dict[str, Any]:
    return message.model_dump(mode="json") if isinstance(message, BaseModel) else dict(message)


def translate_for_runner(conn: RunnerConnection, message: BaseModel | dict[str, Any]) -> dict[str, Any]:
    """Compatibility layer (D3): translates v16 `repository_id` messages to `project_id` for v14/v15 runners."""
    payload = _payload(message)
    if conn.supports_multi_repo:
        return payload
    kind = payload.get("type")
    if kind in _REPO_SCOPED_OUTBOUND:
        repo_id = payload.pop("repository_id", None)
        if repo_id is not None:
            payload["project_id"] = repo_id
    elif kind == "RUNNER_RESCAN":
        repos = payload.pop("repositories", None)
        if repos:
            payload["projects"] = [
                {
                    "project_id": item.get("repository_id") or item.get("project_id"),
                    "repo_url": item["repo_url"],
                }
                for item in repos
            ]
    return payload


class ConnectionManager:
    def __init__(self) -> None:
        # One live session per machine (`runners` row), and the machines of each owner (D5, D6).
        self._runners: dict[uuid.UUID, RunnerConnection] = {}
        self._owners: dict[uuid.UUID, set[uuid.UUID]] = {}
        self._clients: dict[uuid.UUID, set[JsonSocket]] = {}
        # Browser sockets of each signed-in user, with the project each one follows (None: no project).
        self._user_clients: dict[uuid.UUID, dict[JsonSocket, uuid.UUID | None]] = {}
        # CLONE_DELETE sent and not yet answered, by `request_id` (epic 2866c246, D1, D2).
        self._clone_deletes: dict[uuid.UUID, _PendingCloneDelete] = {}
        # (runner, project) pairs with a manual deletion in progress (D2): at most one per machine and project.
        self._clone_deletions: set[tuple[uuid.UUID, uuid.UUID]] = set()
        self._lock = asyncio.Lock()

    def clear(self) -> None:
        self._runners.clear()
        self._owners.clear()
        self._clients.clear()
        self._user_clients.clear()
        for pending in self._clone_deletes.values():
            pending.future.cancel()
        self._clone_deletes.clear()
        self._clone_deletions.clear()

    # ---------- runners ----------

    async def add_runner(self, conn: RunnerConnection) -> RunnerConnection | None:
        """Indexes the session; returns the previous session of the same machine, which it replaces (a
        reconnect seen before the old socket died). The caller releases that one's jobs."""
        async with self._lock:
            previous = self._runners.get(conn.runner_id)
            if previous is not None:
                # The old socket is gone: whatever it was asked to delete will never be answered there.
                self._drop_clone_deletes(conn.runner_id)
            self._runners[conn.runner_id] = conn
            self._owners.setdefault(conn.owner_id, set()).add(conn.runner_id)
            return previous

    async def remove_runner(self, conn: RunnerConnection) -> bool:
        """Returns False when the connection was already removed (e.g. by the heartbeat monitor) or replaced."""
        async with self._lock:
            if self._runners.get(conn.runner_id) is not conn:
                return False
            del self._runners[conn.runner_id]
            machines = self._owners.get(conn.owner_id, set())
            machines.discard(conn.runner_id)
            if not machines:
                self._owners.pop(conn.owner_id, None)
            # Its pending deletions can no longer be answered; the caller's wait ends now (D2).
            self._drop_clone_deletes(conn.runner_id)
            return True

    def get_runner(self, runner_id: uuid.UUID) -> RunnerConnection | None:
        return self._runners.get(runner_id)

    def all_runners(self) -> list[RunnerConnection]:
        """Every machine online, whatever the owner: used only to match a job claim (v15)."""
        return list(self._runners.values())

    def runners_of(self, owner_id: uuid.UUID) -> list[RunnerConnection]:
        """The owner's machines online."""
        return [self._runners[rid] for rid in self._owners.get(owner_id, ()) if rid in self._runners]

    def _dispatchable(self, owner_id: uuid.UUID) -> list[RunnerConnection]:
        """The owner's machines online that take new jobs: not draining for a `stop` (D9)."""
        return [conn for conn in self.runners_of(owner_id) if not conn.draining]

    def runners_for(self, project_id: uuid.UUID) -> list[RunnerConnection]:
        """Machines online, of any owner, with the project's clone: what the project's browsers see."""
        return [conn for conn in self._runners.values() if conn.serves(project_id)]

    def has_runner(self, project_id: uuid.UUID) -> bool:
        """Whether any machine with the project's clone is online."""
        return any(conn.serves(project_id) for conn in self._runners.values())

    def dispatchable_runners(self, owner_id: uuid.UUID | None) -> list[RunnerConnection]:
        """The owner's machines online that take new jobs, by name; empty without an owner."""
        if owner_id is None:
            return []
        return sorted(self._dispatchable(owner_id), key=lambda c: (c.name, c.runner_id))

    def has_compatible_runner(
        self,
        owner_id: uuid.UUID | None,
        harnesses: Iterable[str] = (),
        *,
        min_protocol: int | None = None,
    ) -> bool:
        """Whether the owner has at least one dispatchable machine online supporting all `harnesses`."""
        required = frozenset(harnesses)
        return any(
            conn.supports(required) and (min_protocol is None or conn.protocol_version >= min_protocol)
            for conn in self.dispatchable_runners(owner_id)
        )

    def has_outdated_only(
        self,
        owner_id: uuid.UUID | None,
        harnesses: Iterable[str] = (),
        *,
        min_protocol: int = MULTI_REPO_PROTOCOL_VERSION,
    ) -> bool:
        """True when the owner has compatible runners online, but none meeting `min_protocol` (D3)."""
        return self.has_compatible_runner(owner_id, harnesses) and not self.has_compatible_runner(
            owner_id, harnesses, min_protocol=min_protocol
        )

    def missing_harnesses(self, owner_id: uuid.UUID | None, harnesses: Iterable[str]) -> MissingHarnesses:
        """Why no online dispatchable machine of `owner_id` can run `harnesses`, by tool (D7, D11, D12).

        A tool no machine reports is `outdated` when every machine is below its `min_protocol` (it could not
        detect the tool at all) and `absent` otherwise; with every tool present somewhere but never together
        on one machine, the whole set comes back as `combined`."""
        required = frozenset(harnesses)
        if not required:
            return MissingHarnesses()
        machines = self.dispatchable_runners(owner_id)
        if any(conn.supports(required) for conn in machines):
            return MissingHarnesses()
        available_anywhere = frozenset().union(*(conn.harnesses for conn in machines))
        absent: list[str] = []
        outdated: list[str] = []
        for harness in sorted(required - available_anywhere):
            spec = HARNESS_REGISTRY.get(harness)
            min_protocol = spec.min_protocol if spec is not None else 0
            if machines and all(conn.protocol_version < min_protocol for conn in machines):
                outdated.append(harness)
            else:
                absent.append(harness)
        if absent or outdated:
            return MissingHarnesses(absent=tuple(absent), outdated=tuple(outdated))
        return MissingHarnesses(combined=tuple(sorted(required)))

    def candidates(
        self,
        owner_id: uuid.UUID | None,
        target: uuid.UUID | Iterable[uuid.UUID],
        *,
        any_machine: bool = False,
        harnesses: Iterable[str] = (),
        min_protocol: int | None = None,
        repository: bool = False,
    ) -> list[RunnerConnection]:
        """The owner's machines online with the required clone(s) and supporting `harnesses` (D3).

        A single `target` is a project, served by a machine with any of its clones, or, with `repository`, a
        repository link, served only by a machine with that very clone: a card runs in its target repository,
        and a legacy link whose id is the project's must not match a machine with another clone of it (R1)."""
        required = frozenset(harnesses)
        machines = [
            c
            for c in self.dispatchable_runners(owner_id)
            if c.supports(required) and (min_protocol is None or c.protocol_version >= min_protocol)
        ]
        if isinstance(target, uuid.UUID):
            serving = [
                c
                for c in machines
                if c.serves_repository(target) or (not repository and c.serves(target))
            ]
        else:
            wanted = frozenset(target)
            serving = [c for c in machines if c.serves_all(wanted)]
        return serving or machines if any_machine else serving

    def has_runner_for(
        self,
        owner_id: uuid.UUID | None,
        target: uuid.UUID | Iterable[uuid.UUID],
        *,
        any_machine: bool = False,
        harnesses: Iterable[str] = (),
        min_protocol: int | None = None,
        repository: bool = False,
    ) -> bool:
        """Whether the owner has a compatible machine online with the required clone(s)."""
        return bool(
            self.candidates(
                owner_id,
                target,
                any_machine=any_machine,
                harnesses=harnesses,
                min_protocol=min_protocol,
                repository=repository,
            )
        )

    def needs_clone(
        self,
        owner_id: uuid.UUID | None,
        target: uuid.UUID | Iterable[uuid.UUID],
        *,
        harnesses: Iterable[str] = (),
        min_protocol: int | None = None,
        repository: bool = False,
    ) -> bool:
        """Whether the owner has a compatible machine online taking jobs but none has all required clones."""
        required = frozenset(harnesses)
        return self.has_compatible_runner(
            owner_id, required, min_protocol=min_protocol
        ) and not self.has_runner_for(
            owner_id, target, harnesses=required, min_protocol=min_protocol, repository=repository
        )

    def pick_runner(
        self,
        owner_id: uuid.UUID | None,
        target: uuid.UUID | Iterable[uuid.UUID],
        *,
        slots: bool = True,
        any_machine: bool = False,
        harnesses: Iterable[str] = (),
        min_protocol: int | None = None,
        repository: bool = False,
    ) -> RunnerConnection | None:
        """The owner's machine to dispatch a job to (D1, D3, D6, D17)."""
        conns = self.candidates(
            owner_id,
            target,
            any_machine=any_machine,
            harnesses=harnesses,
            min_protocol=min_protocol,
            repository=repository,
        )
        if not slots:
            return min(conns, key=lambda c: len(c.active_jobs), default=None)
        return min((c for c in conns if c.has_free_slot), key=lambda c: c.slot_jobs, default=None)

    def find_job(self, job_id: uuid.UUID) -> RunnerConnection | None:
        """The machine running the job, even if a RUNNER_REPOS dropped its project meanwhile."""
        for conn in self._runners.values():
            if job_id in conn.active_jobs:
                return conn
        return None

    # ---------- clone deletion (epic 2866c246, D1, D2) ----------

    def reserve_clone_delete(
        self, conn: RunnerConnection, project_id: uuid.UUID, request_id: uuid.UUID
    ) -> asyncio.Future[CloneDeleteResult]:
        """Registers the Future a CLONE_DELETE waits on, by `request_id`, bound to the target machine: only a
        result that machine sends for this id resolves it (ADR D2). The caller waits with a timeout."""
        if request_id in self._clone_deletes:
            raise ValueError(f"CLONE_DELETE {request_id} already reserved")
        future: asyncio.Future[CloneDeleteResult] = asyncio.get_running_loop().create_future()
        self._clone_deletes[request_id] = _PendingCloneDelete(conn.runner_id, project_id, future)
        return future

    def resolve_clone_delete(self, conn: RunnerConnection, msg: CloneDeleteResult) -> bool:
        """Hands a CLONE_DELETE_RESULT to the Future reserved for its `request_id`, machine and project.
        Returns False, without raising, for a result nobody waits for: an unknown id, another machine's
        request, a project diverging from the reservation, or one that already timed out (D1, D2).
        Correlation is by the reservation's `project_id`, not by `conn.serves(msg.project_id)`: the
        RUNNER_REPOS sent right before the result has already removed the project from the served set, so
        checking it here would reject every legitimate deletion."""
        pending = self._clone_deletes.get(msg.request_id)
        if (
            pending is None
            or pending.runner_id != conn.runner_id
            # The reservation already names the repository/project that was asked to be deleted (defense in depth):
            # a result claiming another one must not resolve this waiter, even from the right machine.
            or msg.resolved_repository_id != pending.project_id
        ):
            return False
        del self._clone_deletes[msg.request_id]
        if pending.future.done():
            # The waiter timed out or was cancelled: its result arrives too late and is dropped.
            return False
        pending.future.set_result(msg)
        return True

    def forget_clone_delete(self, request_id: uuid.UUID) -> None:
        """Gives up on a CLONE_DELETE (timeout or cancel): drops the reservation and cancels the Future, so a
        late result is discarded as orphaned (D2)."""
        pending = self._clone_deletes.pop(request_id, None)
        if pending is not None:
            pending.future.cancel()

    def begin_clone_deletion(self, runner_id: uuid.UUID, project_id: uuid.UUID) -> bool:
        """Marks a manual deletion in progress on one machine and project (D2). Returns False when another
        deletion of the same pair is already running, which the caller refuses."""
        key = (runner_id, project_id)
        if key in self._clone_deletions:
            return False
        self._clone_deletions.add(key)
        return True

    def end_clone_deletion(self, runner_id: uuid.UUID, project_id: uuid.UUID) -> None:
        """The deletion finished on that machine and project (whatever its result)."""
        self._clone_deletions.discard((runner_id, project_id))

    def clone_deletion_in_progress(self, runner_id: uuid.UUID, project_id: uuid.UUID) -> bool:
        return (runner_id, project_id) in self._clone_deletions

    def _drop_clone_deletes(self, runner_id: uuid.UUID) -> None:
        """Cleans, for a gone session, its pending results and in-progress deletion marks."""
        for request_id, pending in list(self._clone_deletes.items()):
            if pending.runner_id == runner_id:
                del self._clone_deletes[request_id]
                pending.future.cancel()
        for key in [key for key in self._clone_deletions if key[0] == runner_id]:
            self._clone_deletions.discard(key)

    def token_ids(self) -> set[uuid.UUID]:
        """Tokens of the sessions online, checked by the heartbeat monitor for expiry (D3)."""
        return {conn.token_id for conn in self._runners.values()}

    async def disconnect_token(self, token_id: uuid.UUID) -> int:
        """Closes the sessions of a revoked or expired runner token with 1008 "Token revogado" (D3, CA-06).

        Only closes: each session's handler then releases its jobs and marks the machine offline, as for any
        disconnect. The runner stops reconnecting because the token now fails authentication."""
        conns = [conn for conn in self._runners.values() if conn.token_id == token_id]
        for conn in conns:
            try:
                await conn.socket.close(code=TOKEN_REVOKED_CLOSE_CODE, reason=TOKEN_REVOKED_REASON)
            except Exception:  # noqa: BLE001 - already gone: its handler cleans up
                logger.info("Runner %s socket already closed", conn.name)
        return len(conns)

    def stale_runners(self, timeout_seconds: float) -> list[RunnerConnection]:
        deadline = time.monotonic() - timeout_seconds
        return [c for c in self._runners.values() if c.last_seen < deadline]

    async def send_to_runner(self, conn: RunnerConnection, message: BaseModel | dict[str, Any]) -> bool:
        try:
            await conn.socket.send_json(translate_for_runner(conn, message))
            return True
        except Exception:  # noqa: BLE001 - a dead socket is handled by the disconnect path
            logger.warning("Failed to send to runner %s", conn.name, exc_info=True)
            return False

    # ---------- browser clients ----------

    async def add_client(self, user_id: uuid.UUID, project_id: uuid.UUID | None, socket: JsonSocket) -> None:
        """A signed-in user's browser socket: one project's events, or only their own (no project)."""
        async with self._lock:
            if project_id is not None:
                self._clients.setdefault(project_id, set()).add(socket)
            self._user_clients.setdefault(user_id, {})[socket] = project_id

    async def remove_client(self, socket: JsonSocket) -> None:
        async with self._lock:
            for user_id, sockets in list(self._user_clients.items()):
                project_id = sockets.pop(socket, None)
                if not sockets:
                    del self._user_clients[user_id]
                if project_id is not None:
                    project_sockets = self._clients.get(project_id)
                    if project_sockets is not None:
                        project_sockets.discard(socket)
                        if not project_sockets:
                            self._clients.pop(project_id, None)

    def runner_status(self, owner_id: uuid.UUID, project_id: uuid.UUID | None) -> RunnerStatusEvent:
        """RUNNER_STATUS as `owner_id` sees it: only their machines online, those serving the project when
        there is one (D8, D12)."""
        machines = self.runners_of(owner_id)
        if project_id is not None:
            machines = [conn for conn in machines if conn.serves(project_id)]
        return RunnerStatusEvent(project_id=project_id, online=bool(machines), runners=sorted(c.name for c in machines))

    async def send_runner_status(self, owner_id: uuid.UUID, projects: Iterable[uuid.UUID] = ()) -> None:
        """A machine of `owner_id` came online, went away or changed: RUNNER_STATUS to their sockets only.
        Their sockets without a project always get it; a project's socket only when `projects` has it."""
        affected = set(projects)
        dead: list[JsonSocket] = []
        for socket, project_id in list(self._user_clients.get(owner_id, {}).items()):
            if project_id is not None and project_id not in affected:
                continue
            try:
                await socket.send_json(_payload(self.runner_status(owner_id, project_id)))
            except Exception:  # noqa: BLE001
                dead.append(socket)
        for socket in dead:
            await self.remove_client(socket)

    async def send_to_user(self, user_id: uuid.UUID, message: BaseModel | dict[str, Any]) -> None:
        """Every browser socket of the user, whatever project it follows (clone state, D9, D11)."""
        payload = _payload(message)
        dead: list[JsonSocket] = []
        for socket in list(self._user_clients.get(user_id, {})):
            try:
                await socket.send_json(payload)
            except Exception:  # noqa: BLE001
                dead.append(socket)
        for socket in dead:
            await self.remove_client(socket)

    async def broadcast(self, project_id: uuid.UUID, message: BaseModel | dict[str, Any]) -> None:
        payload = _payload(message)
        dead: list[JsonSocket] = []
        for socket in list(self._clients.get(project_id, ())):
            try:
                await socket.send_json(payload)
            except Exception:  # noqa: BLE001
                dead.append(socket)
        for socket in dead:
            await self.remove_client(socket)

    async def broadcast_all_projects(
        self, message_factory: Callable[[uuid.UUID], BaseModel | dict[str, Any]]
    ) -> None:
        """Broadcast a project-scoped message to every project with connected browser sockets (D5)."""
        for project_id in list(self._clients.keys()):
            await self.broadcast(project_id, message_factory(project_id))


manager = ConnectionManager()
