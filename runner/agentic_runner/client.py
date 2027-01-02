"""Outbound (reverse) WebSocket connection to the Cloud Control Plane, with automatic reconnection."""

import asyncio
import collections
import contextlib
import json
import logging
import platform
import random
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse, urlunparse

from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import ConnectionClosed

from agentic_runner import __version__, repos
from agentic_runner.cloner import Cloner
from agentic_runner.deleter import CloneDeleter
from agentic_runner.executor import Executor
from agentic_runner.harnesses import detect_available_harnesses
from agentic_runner.ids import canonical_repository_id
from agentic_runner.repo_stats import SizeMeter

logger = logging.getLogger(__name__)

AUTH_FAILURE_CLOSE_CODE = 1008
# Version of the runner <-> cloud protocol this runner speaks (v2: catalog steps, AGENT_RUN_* events;
# v3: `previous_output` of restarted chains; v4: DISCOVER_DISPATCH / DISCOVER_FINISHED;
# v5: column handoff in JOB_DISPATCH / AGENT_RUN_FINISHED, feature 027;
# v6: jobs in dedicated worktrees, `max_parallel` slot limit, WORKTREE_*, feature 028; v7: epics, feature 029;
# v8: one session per machine serving the projects cloned under the root folder, `repos` and RUNNER_REPOS, D5/D17;
# v9: CLONE_REQUEST / CLONE_PROGRESS / CLONE_RESULT, RUNNER_RESCAN and REPO_STATS, epic 3a00a718, D5;
# v10: CLI `harnesses` detected in PATH on RUNNER_REGISTER and RUNNER_RESCAN RUNNER_REPOS, feature 035;
# v11: CLONE_DELETE / CLONE_DELETE_RESULT, with RUNNER_REPOS sent before the result, epic 2866c246, D1;
# v12: optional `effort` in each StepSpec, additive and ignored by older runners, epic f075e931, D7;
# v13: optional `github_issue_number` in JOB_DISPATCH for `Closes #XXX` in card PR bodies, epic ebeccf26, D3;
# v14: optional `outcome`/`outcome_reason` in AGENT_RUN_FINISHED for the agent verdict block, feature 039;
#      the backend raises its minimum to 14 and refuses older runners (close 4426);
# v15: RUNNER_REGISTER carries `session_id` and `active_jobs`, the jobs this process still has in flight;
#      the cloud keeps them for a reconnect grace instead of failing the card on a short disconnect;
# v16: `repository_id` in repository-scoped messages (JOB_DISPATCH, EPIC_DISPATCH, CLONE_*, REPO_STATS,
#      RUNNER_RESCAN, WORKTREE_SYNC, WORKTREE_RELEASE), keying clones, worktrees, locks and sizes by repository;
# v17: optional `fallback` in a card StepSpec, tried once in the same slot and job when the primary fails for
#      an eligible reason, and optional `fallback`/`primary_attempt` in AGENT_RUN_FINISHED, epic f80aaa16, D2;
# v18: optional `idea_context` in DISCOVER_DISPATCH, the files and links of a product idea, put in the prompt of a
#      new Discover session; the messages of the cloud may be as large as MAX_MESSAGE_BYTES, epic a3d8de89, D8;
# v19: handoff references: `handoff.refs` and `handoff_chars` in AGENT_RUN_FINISHED, `handoff_system_refs` in
#      JOB_FINISHED and the optional `reason` of a run warning, epic 3d19367b, D6. The cloud refuses runners below
#      19 on connect (close 4426), so deploy this runner before the backend that raises the minimum.
# v20: `restricted`, `actions` and `denied_actions` in a card StepSpec, the agent's selected Agentic Dev actions and
#      what the harness must deny; the cloud only sends card jobs to runners at 20 or more, epic 1cc2aba3, D5, D8.
# v21: `write_adrs`, `adr_comment` and `adr_comment_id` in EPIC_DISPATCH, `adr_comment_status`, `adr_comment_error`,
#      `adr_comment_id` and `adr_comment_url` in EPIC_FINISHED: the single ADR comment on the epic's feature PR when
#      ADR writing is off, epic 3d2480e6, D3. Additive: a runner at 19 or 20 still prepares the epic.
# v22: automatic fallback in DISCOVER_DISPATCH (epic 3d2a411e, D2): `step.fallback` and optional
#      `fallback`/`primary_attempt` in DISCOVER_FINISHED.
# v23: context per step, a round trip inside one card job (epic 04edd5a0, D5): after each step but the last the runner
#      waits for the cloud's STEP_CONTEXT (up to 10 minutes) and sends AGENT_RUN_FINISHED again after a reconnection;
#      JOB_DISPATCH carries `context_text` of the first step and each StepSpec its `agent_run_id`, `context_manifest`
#      and `produces`; JOB_CANCEL may carry `reason` and `error`; `handoff_system_refs` moves to the AGENT_RUN_FINISHED of
#      the producing step. `chain_previous`, `previous_output`, `produce_handoff`, `handoff`, `chained_input` and
#      `handoff_chars` are gone. The cloud only sends card jobs to runners at 23 or more.
# v24: the Codex CLI as an agent tool (epic 0a700664): no new field, it only marks the runners able to run it.
# v25: JOB_DISPATCH carries `card_key`, shown in the card prompt (issue #664).
# v26: neutral prompts, no runner-authored card PR description, and configurable `open_pr` column (issue #683).
PROTOCOL_VERSION = 26
# The largest message the runner accepts from the cloud (the library's default is 1 MiB): a DISCOVER_DISPATCH
# carries the idea's context, up to 200,000 characters of files, plus the conversation transcript.
MAX_MESSAGE_BYTES = 8 * 1024 * 1024
# Prefixes of the cloud's refusal of an older protocol (closed with 4426).
OUTDATED_PREFIXES = ("Runner outdated", "Runner desatualizado")
# on_status text after each heartbeat sent; the other texts describe the connection and the jobs.
HEARTBEAT_STATUS = "heartbeat"


class AuthenticationError(RuntimeError):
    pass


class RunnerOutdatedError(AuthenticationError):
    """The cloud requires a newer protocol: the runner must be upgraded, retrying will not help."""


def runner_endpoint(server_url: str) -> str:
    """Accepts http(s)/ws(s) base URLs and returns the /ws/runners endpoint."""
    parsed = urlparse(server_url)
    scheme = {"http": "ws", "https": "wss"}.get(parsed.scheme, parsed.scheme or "ws")
    path = parsed.path.rstrip("/")
    if not path.endswith("/ws/runners"):
        path += "/ws/runners"
    return urlunparse((scheme, parsed.netloc, path, "", parsed.query, ""))


async def system_info(root_dir: Path) -> dict[str, Any]:
    from agentic_runner.tools import git

    return {
        "os": platform.system().lower(),
        "arch": platform.machine(),
        "python": platform.python_version(),
        "git_version": await git.version(Path.cwd()),
        "root_dir": str(root_dir),
    }


class RunnerClient:
    def __init__(
        self,
        server_url: str,
        token: str,
        runner_name: str,
        executor_factory: Callable[["RunnerClient"], Executor],
        *,
        root_dir: Path,
        markers_dir: Path | None = None,
        max_backoff: float = 30.0,
        buffer_size: int = 5000,
        on_status: Callable[[str], None] | None = None,
        on_disconnect: Callable[[dict[str, Any]], None] | None = None,
    ) -> None:
        self.url = runner_endpoint(server_url)
        self.token = token
        self.runner_name = runner_name
        # v15: identifies this process across reconnections; the jobs still running are claimed on register.
        self.session_id = uuid.uuid4().hex
        # Folder holding the projects' clones (D10); the executor factory reads it from here.
        self.root_dir = root_dir
        # `owner/repo` of the clones last reported to the cloud (RUNNER_REGISTER / RUNNER_REPOS, D17).
        self.repos: list[str] = []
        # CLI harness IDs detected in PATH on registration or RUNNER_RESCAN (feature 035).
        self.harnesses: list[str] = []
        self.max_backoff = max_backoff
        self.on_status = on_status or (lambda _: None)
        # Last unexpected loss of the WebSocket (close code/reason and the jobs that were running), for
        # state.json and runner.log: the backend restart and machine sleep look alike from the job side.
        self.on_disconnect = on_disconnect or (lambda _: None)
        self.executor = executor_factory(self)
        # CLONE_REQUEST (v9): clones under the root, outside the executor's job slots (RNF-05). The markers
        # under the runner home let a restart remove a temporary folder a crashed clone left (D7).
        self.cloner = Cloner(root_dir, self.send, self._cloned, markers_dir=markers_dir)
        # Size of the clones on disk, measured in the background (REPO_STATS, D13): after a clone and after
        # each job, turn or epic action that used the clone, outside the job slots (RNF-04). The project's
        # worktrees add to the total (v11, epic 2866c246, D5).
        self.sizes = SizeMeter(self.send, data_dir=self.executor.data_dir)
        self.executor.on_clone_used = self.sizes.request
        # A job found the clone gone or unusable (v11, D6): the cloud forgets the project and asks again.
        self.executor.on_clone_missing = self._clone_missing
        # CLONE_DELETE (v11): removes the clone and the project's worktrees behind the Cloner's destination
        # lock, after the job checks (D4).
        self.deleter = CloneDeleter(
            root_dir,
            self.executor.data_dir,
            self.executor,
            self.cloner.is_active,
            self.cloner.destination_lock,
            self.cloner.is_active_at,
            sizes=self.sizes,
        )
        self._ws: ClientConnection | None = None
        # Messages produced while offline (logs, results) are delivered after reconnecting.
        self._pending: collections.deque[dict[str, Any]] = collections.deque(maxlen=buffer_size)
        self._send_lock = asyncio.Lock()
        self.registered = asyncio.Event()
        # `agentic-runner stop` waits for the running jobs (SIGUSR1, D9): the cloud sends no new ones.
        self.draining = False

    async def send(self, message: dict[str, Any]) -> None:
        async with self._send_lock:
            ws = self._ws
            if ws is not None:
                try:
                    await ws.send(json.dumps(message))
                    return
                except ConnectionClosed:
                    pass
            self._pending.append(message)

    async def _flush_pending(self, ws: ClientConnection) -> None:
        async with self._send_lock:
            while self._pending:
                await ws.send(json.dumps(self._pending[0]))
                self._pending.popleft()

    def _record_disconnect(self, exc: BaseException) -> None:
        """Logs and reports an exceptional loss of the session, with its close frame and interrupted jobs."""
        received = getattr(exc, "rcvd", None)
        sent = getattr(exc, "sent", None)
        self._report_disconnect(
            type(exc).__name__,
            getattr(received, "code", None) or getattr(sent, "code", None),
            getattr(received, "reason", None) or getattr(sent, "reason", None) or None,
        )

    def _report_disconnect(self, reason: str, close_code: int | None, close_reason: str | None) -> None:
        """The close code is what tells a backend restart (1001/1006 right after a deploy) from a machine that
        slept (the socket is usually gone after a long silence) and from a network blip."""
        info: dict[str, Any] = {
            "at": datetime.now(UTC).isoformat(timespec="seconds"),
            "reason": reason,
            "close_code": close_code,
            "close_reason": close_reason,
            "active_jobs": list(self.executor.active_jobs),
        }
        logger.warning(
            "Connection lost: %s (code=%s reason=%r running jobs=%s)",
            reason,
            close_code,
            close_reason,
            ", ".join(info["active_jobs"]) or "none",
        )
        self.on_disconnect(info)

    async def run_forever(self, stop: asyncio.Event | None = None) -> None:
        stop = stop or asyncio.Event()
        # A clone interrupted by a crash or a stop left a temporary folder: remove it before cloning again (D7).
        await self.cloner.cleanup_markers()
        attempt = 0
        try:
            while not stop.is_set():
                try:
                    await self._session(stop)
                    attempt = 0
                except AuthenticationError:
                    raise
                except (OSError, ConnectionClosed, TimeoutError) as exc:
                    if stop.is_set():
                        logger.info("Connection closed during shutdown: %s", exc)
                    else:
                        self._record_disconnect(exc)
                if stop.is_set():
                    break
                attempt += 1
                delay = min(self.max_backoff, 0.5 * 2 ** min(attempt, 10)) * (0.8 + random.random() * 0.4)
                self.on_status(f"reconnecting in {delay:.1f}s")
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(stop.wait(), delay)
        finally:
            await self.cloner.shutdown()
            # Jobs first: a cancelled job still asks for a measurement, which the meter's shutdown then drops.
            await self.executor.shutdown()
            await self.sizes.shutdown()

    async def _session(self, stop: asyncio.Event) -> None:
        self.on_status(f"connecting to {self.url}")
        async with connect(self.url, open_timeout=10, ping_interval=20, max_size=MAX_MESSAGE_BYTES) as ws:
            # One session for the whole machine (v8): it serves every project cloned under the root.
            # A clone of a previous session that ended abruptly is cleaned before the scan reports the root.
            await self.cloner.cleanup_markers()
            self.repos = await repos.scan(self.root_dir)
            self.harnesses = detect_available_harnesses()
            await ws.send(
                json.dumps(
                    {
                        "type": "RUNNER_REGISTER",
                        "token": self.token,
                        "runner_name": self.runner_name,
                        "version": __version__,
                        "system_info": await system_info(self.root_dir),
                        "repos": self.repos,
                        "harnesses": self.harnesses,
                        "protocol_version": PROTOCOL_VERSION,
                        # v15: the cloud reserves these card jobs for a grace window instead of failing them.
                        "session_id": self.session_id,
                        "active_jobs": list(self.executor.active_jobs),
                    }
                )
            )
            try:
                reply = json.loads(await asyncio.wait_for(ws.recv(), 10))
            except ConnectionClosed as exc:
                if exc.rcvd is not None and exc.rcvd.code == AUTH_FAILURE_CLOSE_CODE:
                    raise AuthenticationError(exc.rcvd.reason or "Runner token rejected") from exc
                raise
            if reply.get("type") != "RUNNER_REGISTERED":
                detail = str(reply.get("detail", "Registration rejected"))
                if detail.startswith(OUTDATED_PREFIXES):
                    raise RunnerOutdatedError(detail)
                raise AuthenticationError(detail)

            await self._apply_max_parallel(reply)
            self._ws = ws
            if self.draining:
                # A new session is a new connection in the cloud: it does not know about the drain yet.
                await ws.send(json.dumps({"type": "RUNNER_DRAINING"}))
            self.registered.set()
            self.on_status("online")
            await self._flush_pending(ws)
            # A step waiting for its context may have lost the answer with the connection: ask for it again (D10).
            await self.executor.resend_awaiting_steps()
            heartbeat = asyncio.create_task(self._heartbeat(ws, float(reply.get("heartbeat_interval_seconds", 10))))
            stopper = asyncio.create_task(stop.wait())
            # Close promptly on shutdown instead of waiting for the next incoming frame.
            stopper.add_done_callback(lambda t: t.cancelled() or asyncio.ensure_future(ws.close()))
            try:
                async for raw in ws:
                    await self._handle(json.loads(raw))
                # A clean close (1000/1001, e.g. the backend restarted for a deploy) ends the loop without an
                # exception; the cloud closing a session it still needs is an unexpected loss all the same.
                if not stop.is_set():
                    self._report_disconnect("closed", ws.close_code, ws.close_reason or None)
            finally:
                self._ws = None
                self.registered.clear()
                heartbeat.cancel()
                stopper.cancel()

    async def drain(self) -> None:
        """Drain mode (D9): tells the cloud to send no more jobs here, now or right after the next registration.

        Jobs dispatched before the cloud reads RUNNER_DRAINING still run: the protocol has no way to give one
        back, and refusing it would fail or cancel the user's card."""
        if self.draining:
            return
        self.draining = True
        logger.info("Draining: no new jobs, waiting for %d running job(s)", len(self.executor.active_jobs))
        if self._ws is not None:
            await self.send({"type": "RUNNER_DRAINING"})

    async def _apply_max_parallel(self, message: dict[str, Any]) -> None:
        """Follows the machine's `max_parallel` (D6); a missing or invalid value keeps the current limit."""
        value = message.get("max_parallel")
        if isinstance(value, int) and not isinstance(value, bool) and value >= 1:
            await self.executor.slots.set_limit(value)
        elif value is not None:
            logger.warning("Ignoring invalid max_parallel %r", value)

    async def _heartbeat(self, ws: ClientConnection, interval: float) -> None:
        with contextlib.suppress(ConnectionClosed):
            while True:
                await asyncio.sleep(interval)
                await ws.send(json.dumps({"type": "HEARTBEAT"}))
                # The daemon records it in state.json, read by `status` (D11).
                self.on_status(HEARTBEAT_STATUS)

    async def report_repos(self, *, always: bool = False) -> None:
        """Scans the root now and sends RUNNER_REPOS when the clones changed (RF-15); `always` sends it even
        when nothing changed and re-detects `harnesses`, as the answer to RUNNER_RESCAN.

        There is no periodic scan (epic 2866c246, D5): this runs on registration-like moments only (a clone
        finished, a deletion, RUNNER_RESCAN), so an idle runner does no disk I/O in the background."""
        current = await repos.scan(self.root_dir)
        if always or current != self.repos:
            self.repos = current
            payload: dict[str, Any] = {"type": "RUNNER_REPOS", "repos": current}
            if always:
                harnesses = detect_available_harnesses()
                self.harnesses = harnesses
                payload["harnesses"] = harnesses
            await self.send(payload)
            logger.info("Repositories under %s: %s", self.root_dir, ", ".join(current) or "none")

    async def _measure_rescanned_projects(self, entries: Any) -> None:
        """Measures each repository the cloud asked for in RUNNER_RESCAN (v11/v16, D5), in the background.

        A repository whose clone is missing, is not a clone or points to another remote gets CLONE_MISSING
        instead, so the cloud can show it as unusable; a malformed entry is ignored without failing the
        session, since the RUNNER_REPOS above already carried what the root has.

        The repository id is canonicalized before the measurement or CLONE_MISSING (R3): an alias in another
        case is the same repository, so the cancel of a CLONE_DELETE reaches its measurement and the cloud sees
        one id. A non-UUID id is ignored with a warning, like any other malformed entry."""
        if not isinstance(entries, list):
            return
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            raw_repo_id = entry.get("repository_id") or entry.get("project_id")
            repository_id = str(raw_repo_id or "")
            repo_url = str(entry.get("repo_url") or "")
            if not repository_id or not repo_url:
                continue
            try:
                repository_id = canonical_repository_id(repository_id)
            except ValueError:
                logger.warning("Ignoring RUNNER_RESCAN entry with invalid repository_id %r", raw_repo_id)
                continue
            location = await repos.locate_clone(self.root_dir, repo_url)
            if location.usable:
                assert location.path is not None  # a usable clone always has its folder
                self.sizes.request(repository_id, location.path)
                continue
            payload: dict[str, Any] = {
                "type": "CLONE_MISSING",
                "repository_id": repository_id,
                "repo_url": repo_url,
                "reason": location.reason,
                "path": str(location.path) if location.path is not None else None,
            }
            if entry.get("project_id"):
                payload["project_id"] = str(entry["project_id"])
            await self.send(payload)
            logger.warning(
                "Clone of repository %s unusable on %s: %s", repository_id, self.root_dir, location.reason
            )

    async def _cloned(self, repository_id: str, path: Path) -> None:
        """A clone is in place: the cloud learns of it right away (RF-15), then of its size (D13)."""
        await self.report_repos()
        self.sizes.request(repository_id, path)

    async def _clone_missing(self, repository_id: str, repo_url: str, reason: str, path: Path | None) -> None:
        """A job found the repository's clone gone or unusable (v11/v16, D1, D6): the fresh RUNNER_REPOS goes
        first, so the cloud forgets the served repository, then CLONE_MISSING classifies why."""
        await self.report_repos(always=True)
        await self.send(
            {
                "type": "CLONE_MISSING",
                "repository_id": repository_id,
                "repo_url": repo_url or None,
                "reason": reason,
                "path": str(path) if path is not None else None,
            }
        )

    async def _handle(self, message: dict[str, Any]) -> None:
        kind = message.get("type")
        if kind in ("JOB_DISPATCH", "EPIC_DISPATCH"):
            target = message.get("task_id") or f"{message.get('action')} of epic {message.get('epic_id')}"
            if self.draining:
                logger.warning("Job %s dispatched before the cloud saw the drain: running it", target)
            self.on_status(f"job received: {target}")
            self.executor.submit(message)
        elif kind == "DISCOVER_DISPATCH":
            self.on_status(f"discover turn received: idea {message.get('idea_id')}")
            self.executor.submit(message)
        elif kind == "CLONE_REQUEST":
            self.on_status(f"clone requested: repository {message.get('repository_id') or message.get('project_id')}")
            self.cloner.submit(message)
        elif kind == "CLONE_DELETE":
            # v11/v16 (D1, D4): the correlated answer goes after the fresh RUNNER_REPOS, so the cloud stops
            # serving the repository before it learns the deletion is done.
            self.on_status(
                f"clone deletion requested: repository {message.get('repository_id') or message.get('project_id')}"
            )
            result = await self.deleter.delete(message)
            await self.report_repos()
            await self.send(result)
        elif kind == "RUNNER_RESCAN":
            # "Verificar agora" (RF-26): the root is read on demand; a clone made by hand is reported here
            # because there is no periodic scan (epic 2866c246, D5). The repositories in the message are measured
            # in the background, and one whose clone is unusable is reported as CLONE_MISSING (v11/v16).
            self.on_status("rescan requested")
            await self.report_repos(always=True)
            await self._measure_rescanned_projects(message.get("repositories") or message.get("projects"))
        elif kind == "STEP_CONTEXT":
            self.executor.deliver_step_context(message)
        elif kind == "JOB_CANCEL":
            self.executor.cancel(message.get("job_id"), message.get("reason"))
            if message.get("reason"):
                logger.warning("Job %s cancelled by the cloud: %s", message.get("job_id"), message.get("error") or message["reason"])
            self.on_status(f"job cancelled: {message.get('task_id') or message.get('job_id')}")
        elif kind in ("WORKTREE_RELEASE", "WORKTREE_SYNC") and not (
            message.get("repository_id") or message.get("project_id")
        ):
            logger.warning("Ignoring %s without repository_id", kind)
        elif kind == "RUNNER_CONFIG":
            await self._apply_max_parallel(message)
            logger.info("max_parallel is now %d", self.executor.slots.limit)
            self.on_status(f"max_parallel: {self.executor.slots.limit}")
        elif kind == "WORKTREE_RELEASE":
            # Background task: waiting for the worktree's job must not block the message loop (FR-038).
            target_id = str(message.get("repository_id") or message["project_id"])
            ws_project_id = str(message.get("project_id") or target_id)
            self.executor.release_worktree(
                target_id,
                str(message.get("kind")),
                str(message.get("id") or ""),
                workspace_project_id=ws_project_id,
            )
        elif kind == "WORKTREE_SYNC":
            cards, epics = message.get("cards"), message.get("epics")
            if isinstance(cards, list) and isinstance(epics, list):
                target_id = str(message.get("repository_id") or message["project_id"])
                ws_project_id = str(message.get("project_id") or target_id)
                self.executor.sync_worktrees(
                    target_id,
                    [str(c) for c in cards],
                    [str(e) for e in epics],
                    workspace_project_id=ws_project_id,
                )
            else:  # a malformed list would remove every worktree
                logger.warning("Ignoring WORKTREE_SYNC without card and epic lists")
        elif kind == "ERROR":
            logger.error("Server error: %s", message.get("detail"))
