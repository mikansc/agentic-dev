import asyncio
import json
import shutil
import subprocess
import threading
from pathlib import Path
from typing import Any

import pytest
from websockets.asyncio.server import ServerConnection, serve

from agentic_runner import __version__
from agentic_runner.client import MAX_MESSAGE_BYTES, PROTOCOL_VERSION, AuthenticationError, RunnerClient, runner_endpoint
from agentic_runner.executor import Executor
from agentic_runner.repo_stats import directory_size
from tests.conftest import OTHER_PROJECT_ID, PROJECT_ID, REMOTE, REPO_URL, card_job, git

# CLONE_DELETE carries the project id as a UUID (the runner canonicalizes it, v11); these tests use a real one.
DELETE_PROJECT_ID = "3f2504e0-4f89-41d3-9a0c-0305e82c3301"


def test_runner_endpoint_normalization() -> None:
    assert runner_endpoint("http://localhost:8000") == "ws://localhost:8000/ws/runners"
    assert runner_endpoint("https://cloud.example.com/") == "wss://cloud.example.com/ws/runners"
    assert runner_endpoint("wss://x/ws/runners") == "wss://x/ws/runners"


class FakeServer:
    """Minimal control plane: accepts one token, records messages, can dispatch and drop connections."""

    def __init__(self, max_parallel: Any = 2) -> None:
        self.max_parallel = max_parallel  # None leaves it out of RUNNER_REGISTERED
        self.received: list[dict[str, Any]] = []
        self.connections: list[ServerConnection] = []
        self.registrations = 0
        self.registers: list[dict[str, Any]] = []

    async def handler(self, ws: ServerConnection) -> None:
        register = json.loads(await ws.recv())
        self.registers.append(register)
        if register.get("token") != "good":
            await ws.send(json.dumps({"type": "ERROR", "detail": "Invalid runner token"}))
            await ws.close(code=1008, reason="Invalid runner token")
            return
        self.registrations += 1
        self.connections.append(ws)
        registered: dict[str, Any] = {
            "type": "RUNNER_REGISTERED", "runner_id": "r", "heartbeat_interval_seconds": 0.1
        }
        if self.max_parallel is not None:
            registered["max_parallel"] = self.max_parallel
        await ws.send(json.dumps(registered))
        async for raw in ws:
            self.received.append(json.loads(raw))

    def of(self, kind: str) -> list[dict[str, Any]]:
        return [m for m in self.received if m["type"] == kind]


async def wait_until(predicate: Any, timeout: float = 10.0) -> None:
    deadline = asyncio.get_running_loop().time() + timeout
    while not predicate():
        if asyncio.get_running_loop().time() > deadline:
            raise AssertionError("timed out")
        await asyncio.sleep(0.02)


def make_client(port: int, token: str, repo: Path, **options: Any) -> RunnerClient:
    """A client whose root folder holds `repo` (the project's clone at `<root>/repo`)."""
    return RunnerClient(
        f"ws://127.0.0.1:{port}", token, "test-runner", lambda c: Executor(c.root_dir, c.send), root_dir=repo.parent,
        max_backoff=0.2, **options,
    )


async def test_register_heartbeat_dispatch_and_finish(repo: Path) -> None:
    fake = FakeServer()
    async with serve(fake.handler, "127.0.0.1", 0) as server:
        port = server.sockets[0].getsockname()[1]
        client = make_client(port, "good", repo)
        stop = asyncio.Event()
        task = asyncio.create_task(client.run_forever(stop))
        await asyncio.wait_for(client.registered.wait(), 5)
        # The clone's size is measured after each job, by the client's meter (D13).
        assert client.executor.on_clone_used == client.sizes.request
        # Protocol 16: repository_id in repository-scoped messages on top of v15 reconnect claims.
        register = fake.registers[0]
        assert register["protocol_version"] == PROTOCOL_VERSION == 19
        assert register["session_id"] == client.session_id
        assert register["active_jobs"] == []
        assert isinstance(register["harnesses"], list)
        assert (register["version"], register["repos"]) == (__version__, ["acme/repo"])
        assert register["system_info"]["root_dir"] == str(repo.parent) and "repo_path" not in register["system_info"]
        assert client.executor.slots.limit == 2
        await wait_until(lambda: fake.of("HEARTBEAT"))

        await fake.connections[0].send(json.dumps(card_job([{"name": "A", "command": "echo hello"}])))
        await wait_until(lambda: fake.of("JOB_FINISHED"))
        assert fake.of("JOB_FINISHED")[0]["status"] == "success"
        assert any(m["chunk"] == "hello\n" for m in fake.of("LOG_STREAM"))
        stop.set()
        await fake.connections[0].close()
        await asyncio.wait_for(task, 5)


async def test_reconnects_after_connection_drop(repo: Path) -> None:
    fake = FakeServer()
    async with serve(fake.handler, "127.0.0.1", 0) as server:
        port = server.sockets[0].getsockname()[1]
        client = make_client(port, "good", repo)
        stop = asyncio.Event()
        task = asyncio.create_task(client.run_forever(stop))
        await wait_until(lambda: fake.registrations == 1)
        await fake.connections[0].close()
        await wait_until(lambda: fake.registrations == 2)
        stop.set()
        await fake.connections[1].close()
        await asyncio.wait_for(task, 5)


async def test_reports_the_close_code_and_running_jobs_on_a_drop(repo: Path) -> None:
    """The report tells a restart (1001) from a lost network and lists the jobs the drop interrupted."""
    fake = FakeServer()
    reports: list[dict[str, Any]] = []
    async with serve(fake.handler, "127.0.0.1", 0) as server:
        port = server.sockets[0].getsockname()[1]
        client = make_client(port, "good", repo, on_disconnect=reports.append)
        stop = asyncio.Event()
        task = asyncio.create_task(client.run_forever(stop))
        await asyncio.wait_for(client.registered.wait(), 5)
        await fake.connections[0].send(json.dumps(card_job([{"name": "A", "command": "echo go; sleep 30"}])))
        await wait_until(lambda: any(m.get("chunk") == "go\n" for m in fake.of("LOG_STREAM")))
        await fake.connections[0].close(code=1001, reason="restart")
        await wait_until(lambda: fake.registrations == 2)
        [report] = reports
        assert (report["reason"], report["close_code"], report["close_reason"]) == (
            "closed",
            1001,
            "restart",
        )
        assert report["active_jobs"] == ["job-1"]
        stop.set()
        await fake.connections[1].close()
        await asyncio.wait_for(task, 5)


async def test_a_job_finding_the_clone_gone_reports_it_before_the_result(repo: Path) -> None:
    """D1/D6: the fresh RUNNER_REPOS and CLONE_MISSING go out before the job's failure."""
    fake = FakeServer()
    async with serve(fake.handler, "127.0.0.1", 0) as server:
        port = server.sockets[0].getsockname()[1]
        client = make_client(port, "good", repo)
        stop = asyncio.Event()
        task = asyncio.create_task(client.run_forever(stop))
        await asyncio.wait_for(client.registered.wait(), 5)
        shutil.rmtree(repo)
        await fake.connections[0].send(json.dumps(card_job([{"name": "A", "command": "echo ok"}])))
        await wait_until(lambda: fake.of("JOB_FINISHED"))
        kinds = [m["type"] for m in fake.received]
        missing = kinds.index("CLONE_MISSING")
        assert kinds.index("RUNNER_REPOS") < missing < kinds.index("JOB_FINISHED")
        assert (fake.received[missing]["repository_id"], fake.received[missing]["reason"]) == (PROJECT_ID, "missing")
        assert fake.received[missing]["path"] == str(repo)
        assert [m for m in fake.of("RUNNER_REPOS") if m["repos"] == []]
        assert fake.of("JOB_FINISHED")[0]["error_code"] == "clone_missing"
        stop.set()
        await fake.connections[0].close()
        await asyncio.wait_for(task, 5)


async def test_cancel_message_stops_job(repo: Path) -> None:
    fake = FakeServer()
    async with serve(fake.handler, "127.0.0.1", 0) as server:
        port = server.sockets[0].getsockname()[1]
        client = make_client(port, "good", repo)
        stop = asyncio.Event()
        task = asyncio.create_task(client.run_forever(stop))
        await wait_until(lambda: fake.registrations == 1)
        await fake.connections[0].send(json.dumps(card_job([{"name": "A", "command": "echo go; sleep 30"}])))
        await wait_until(lambda: any(m.get("chunk") == "go\n" for m in fake.of("LOG_STREAM")))
        await fake.connections[0].send(json.dumps({"type": "JOB_CANCEL", "task_id": "task-1", "job_id": "job-1"}))
        await wait_until(lambda: fake.of("JOB_FINISHED"))
        assert fake.of("JOB_FINISHED")[0]["status"] == "cancelled"
        stop.set()
        await fake.connections[0].close()
        await asyncio.wait_for(task, 5)


async def test_invalid_token_raises(repo: Path) -> None:
    fake = FakeServer()
    async with serve(fake.handler, "127.0.0.1", 0) as server:
        port = server.sockets[0].getsockname()[1]
        with pytest.raises(AuthenticationError):
            await asyncio.wait_for(make_client(port, "bad", repo).run_forever(), 5)


async def test_stop_disconnects_promptly(repo: Path) -> None:
    fake = FakeServer()
    async with serve(fake.handler, "127.0.0.1", 0) as server:
        port = server.sockets[0].getsockname()[1]
        client = RunnerClient(
            f"ws://127.0.0.1:{port}", "good", "r", lambda c: Executor(c.root_dir, c.send), root_dir=repo.parent
        )
        stop = asyncio.Event()
        task = asyncio.create_task(client.run_forever(stop))
        await wait_until(lambda: fake.registrations == 1)
        stop.set()
        # The server never closes the socket here; the client must do it itself.
        await asyncio.wait_for(task, 1)


def test_protocol_version_is_19() -> None:
    assert PROTOCOL_VERSION == 19


async def test_accepts_messages_larger_than_the_library_default(repo: Path) -> None:
    """A DISCOVER_DISPATCH with the idea's context passes 1 MiB (the default limit, which closes with 1009)."""
    fake = FakeServer()
    async with serve(fake.handler, "127.0.0.1", 0, max_size=MAX_MESSAGE_BYTES) as server:
        port = server.sockets[0].getsockname()[1]
        client = make_client(port, "good", repo)
        stop = asyncio.Event()
        task = asyncio.create_task(client.run_forever(stop))
        await asyncio.wait_for(client.registered.wait(), 5)
        received: list[dict[str, Any]] = []
        client.executor.submit = received.append  # type: ignore[method-assign]
        big = {"type": "DISCOVER_DISPATCH", "idea_id": "i-1", "idea_context": "x" * (3 * 1024 * 1024)}
        await fake.connections[0].send(json.dumps(big))
        await wait_until(lambda: received)
        assert len(received[0]["idea_context"]) == 3 * 1024 * 1024
        assert fake.registrations == 1
        stop.set()
        await fake.connections[0].close()
        await asyncio.wait_for(task, 5)


async def test_a_message_over_the_limit_drops_the_connection(repo: Path) -> None:
    fake = FakeServer()
    async with serve(fake.handler, "127.0.0.1", 0, max_size=2 * MAX_MESSAGE_BYTES) as server:
        port = server.sockets[0].getsockname()[1]
        client = make_client(port, "good", repo)
        stop = asyncio.Event()
        task = asyncio.create_task(client.run_forever(stop))
        await wait_until(lambda: fake.registrations == 1)
        await fake.connections[0].send("x" * (MAX_MESSAGE_BYTES + 1))
        await wait_until(lambda: fake.registrations == 2)
        stop.set()
        await fake.connections[1].close()
        await asyncio.wait_for(task, 5)


def test_the_message_limit_is_8_mib() -> None:
    assert MAX_MESSAGE_BYTES == 8 * 1024 * 1024


@pytest.mark.parametrize(("max_parallel", "expected"), [(3, 3), (None, 1), (0, 1), ("4", 1)])
async def test_registration_applies_max_parallel(repo: Path, max_parallel: Any, expected: int) -> None:
    """The slot limit follows RUNNER_REGISTERED; a missing or invalid value keeps the initial limit of 1."""
    fake = FakeServer(max_parallel)
    async with serve(fake.handler, "127.0.0.1", 0) as server:
        port = server.sockets[0].getsockname()[1]
        client = make_client(port, "good", repo)
        stop = asyncio.Event()
        task = asyncio.create_task(client.run_forever(stop))
        await asyncio.wait_for(client.registered.wait(), 5)
        assert client.executor.slots.limit == expected
        stop.set()
        await fake.connections[0].close()
        await asyncio.wait_for(task, 5)


async def test_discover_dispatch_reaches_the_executor(repo: Path, tmp_path: Path) -> None:
    fake = FakeServer()
    async with serve(fake.handler, "127.0.0.1", 0) as server:
        port = server.sockets[0].getsockname()[1]
        client = RunnerClient(
            f"ws://127.0.0.1:{port}",
            "good",
            "test-runner",
            lambda c: Executor(c.root_dir, c.send, data_dir=tmp_path / "data", discover_command="echo answer; : {tool_flags} {session_flags} {prompt}"),
            root_dir=repo.parent,
            max_backoff=0.2,
        )
        stop = asyncio.Event()
        task = asyncio.create_task(client.run_forever(stop))
        await asyncio.wait_for(client.registered.wait(), 5)
        # The project comes with the dispatch (v8): the planning workspace is keyed by it (D4).
        dispatch: dict[str, Any] = {
            "type": "DISCOVER_DISPATCH", "job_id": "dj-1", "idea_id": "i-1", "turn_id": "t-1", "kind": "chat",
            "project_id": PROJECT_ID, "repo_url": REPO_URL,
            "project_name": "P", "base_branch": "main", "session_id": None, "message": "hi", "transcript": "",
            "step": {"name": "Discover", "prompt": "x", "skills": [], "can_write": False, "command": None,
                     "chain_previous": False, "step_index": 0},
        }
        await fake.connections[0].send(json.dumps(dispatch))
        await wait_until(lambda: fake.of("DISCOVER_FINISHED"))
        finished = fake.of("DISCOVER_FINISHED")[0]
        assert (finished["status"], finished["output"], finished["turn_id"]) == ("success", "answer", "t-1")
        assert (tmp_path / "data" / "workspaces" / PROJECT_ID / "discover" / "repo" / ".git").exists()
        stop.set()
        await fake.connections[0].close()
        await asyncio.wait_for(task, 5)


async def test_discover_finished_is_queued_while_offline(repo: Path) -> None:
    client = RunnerClient("ws://127.0.0.1:1", "good", "r", lambda c: Executor(c.root_dir, c.send), root_dir=repo.parent)
    await client.send({"type": "DISCOVER_FINISHED", "job_id": "dj-1", "status": "success"})
    assert list(client._pending) == [{"type": "DISCOVER_FINISHED", "job_id": "dj-1", "status": "success"}]


async def start_client(fake: FakeServer, port: int, repo: Path) -> tuple[RunnerClient, asyncio.Event, "asyncio.Task[None]"]:
    client = make_client(port, "good", repo)
    stop = asyncio.Event()
    task = asyncio.create_task(client.run_forever(stop))
    await asyncio.wait_for(client.registered.wait(), 5)
    return client, stop, task


async def test_runner_config_resizes_slots_without_reconnecting(repo: Path) -> None:
    """T033."""
    fake = FakeServer(max_parallel=1)
    async with serve(fake.handler, "127.0.0.1", 0) as server:
        client, stop, task = await start_client(fake, server.sockets[0].getsockname()[1], repo)
        assert client.executor.slots.limit == 1
        await fake.connections[0].send(json.dumps({"type": "RUNNER_CONFIG", "max_parallel": 3}))
        await wait_until(lambda: client.executor.slots.limit == 3)
        # Invalid values are ignored.
        await fake.connections[0].send(json.dumps({"type": "RUNNER_CONFIG", "max_parallel": 0}))
        await asyncio.sleep(0.2)
        assert client.executor.slots.limit == 3
        assert fake.registrations == 1
        stop.set()
        await fake.connections[0].close()
        await asyncio.wait_for(task, 5)


async def test_worktree_release_and_sync_do_not_block_the_message_loop(repo: Path) -> None:
    """T072: a release waiting for a running job and a sync waiting for the clone run in the background."""
    fake = FakeServer(max_parallel=1)
    async with serve(fake.handler, "127.0.0.1", 0) as server:
        client, stop, task = await start_client(fake, server.sockets[0].getsockname()[1], repo)
        executor = client.executor
        worktrees = executor.worktrees_of(PROJECT_ID, repo)
        job_lock = worktrees.lock(worktrees.card_path("c-1"))
        await job_lock.acquire()  # a job is running in the card's worktree
        await worktrees.origin_lock.acquire()  # and the clone is busy: the sync's prune waits
        ws = fake.connections[0]
        await ws.send(json.dumps({"type": "WORKTREE_RELEASE", "project_id": PROJECT_ID, "kind": "card", "id": "c-1"}))
        await ws.send(json.dumps({"type": "WORKTREE_SYNC", "project_id": PROJECT_ID, "cards": [], "epics": []}))
        await ws.send(json.dumps({"type": "RUNNER_CONFIG", "max_parallel": 4}))
        await wait_until(lambda: executor.slots.limit == 4)
        assert len(executor.maintenance_tasks) == 2
        assert executor.active_jobs == []
        worktrees.origin_lock.release()
        job_lock.release()
        await wait_until(lambda: not executor.maintenance_tasks)
        # A sync without project or without lists never starts.
        await ws.send(json.dumps({"type": "WORKTREE_SYNC", "cards": [], "epics": []}))
        await ws.send(json.dumps({"type": "WORKTREE_SYNC", "project_id": PROJECT_ID}))
        await ws.send(json.dumps({"type": "RUNNER_CONFIG", "max_parallel": 2}))
        await wait_until(lambda: executor.slots.limit == 2)
        assert executor.maintenance_tasks == []
        stop.set()
        await ws.close()
        await asyncio.wait_for(task, 5)


async def test_one_session_serves_jobs_of_two_projects(repo: Path, tmp_path: Path) -> None:
    """D5: a single WebSocket runs jobs of two projects cloned under the root, each in its own worktree."""
    api = tmp_path / "api"
    subprocess.run(["git", "clone", "-q", str(repo), str(api)], check=True)
    git(api, "remote", "set-url", "origin", "git@github.com:acme/api.git")
    fake = FakeServer()
    async with serve(fake.handler, "127.0.0.1", 0) as server:
        client, stop, task = await start_client(fake, server.sockets[0].getsockname()[1], repo)
        assert fake.registers[0]["repos"] == ["acme/api", "acme/repo"]
        ws = fake.connections[0]
        await ws.send(json.dumps(card_job([{"name": "A", "command": "pwd"}])))
        await ws.send(
            json.dumps(
                card_job([{"name": "A", "command": "pwd"}], job_id="job-2", project_id=OTHER_PROJECT_ID,
                         repo_url="https://github.com/acme/api")
            )
        )
        await wait_until(lambda: len(fake.of("JOB_FINISHED")) == 2)
        assert [m["status"] for m in fake.of("JOB_FINISHED")] == ["success", "success"]
        cwds = {Path(m["output"]).resolve() for m in fake.of("AGENT_RUN_FINISHED")}
        assert cwds == {
            client.executor.worktrees_of(PROJECT_ID, repo).card_path("task-1").resolve(),
            client.executor.worktrees_of(OTHER_PROJECT_ID, api).card_path("task-1").resolve(),
        }
        assert fake.registrations == 1 and len(fake.connections) == 1
        stop.set()
        await ws.close()
        await asyncio.wait_for(task, 5)


async def test_a_crashed_clone_is_cleaned_before_the_first_registration(repo: Path, tmp_path: Path) -> None:
    """D7: the marker left by a clone a crash interrupted removes exactly its temporary folder at startup."""
    markers = tmp_path / "home" / "clones"
    markers.mkdir(parents=True)
    leftover = repo.parent / ".agentic-clone-demo-req-1"
    leftover.mkdir()
    (leftover / "partial").write_text("half")
    (markers / "req-1.json").write_text(json.dumps({
        "request_id": "req-1", "project_id": "p-1", "path": str(leftover), "created_at": "2026-01-01T00:00:00+00:00",
    }))
    fake = FakeServer()
    async with serve(fake.handler, "127.0.0.1", 0) as server:
        client = make_client(server.sockets[0].getsockname()[1], "good", repo, markers_dir=markers)
        stop = asyncio.Event()
        task = asyncio.create_task(client.run_forever(stop))
        await asyncio.wait_for(client.registered.wait(), 5)
        assert not leftover.exists()
        assert not (markers / "req-1.json").exists()
        stop.set()
        await fake.connections[0].close()
        await asyncio.wait_for(task, 5)


async def test_a_new_clone_is_reported_only_on_demand(repo: Path, tmp_path: Path) -> None:
    """D5 (epic 2866c246): the root is not scanned on a timer; RUNNER_RESCAN reports a clone made by hand."""
    fake = FakeServer()
    async with serve(fake.handler, "127.0.0.1", 0) as server:
        client = make_client(server.sockets[0].getsockname()[1], "good", repo)
        stop = asyncio.Event()
        task = asyncio.create_task(client.run_forever(stop))
        await asyncio.wait_for(client.registered.wait(), 5)
        api = tmp_path / "api"
        subprocess.run(["git", "clone", "-q", str(repo), str(api)], check=True)
        git(api, "remote", "set-url", "origin", "https://github.com/Acme/API.git")
        # No periodic scan: the clone stays unreported until the cloud asks for it.
        await asyncio.sleep(0.3)
        assert fake.of("RUNNER_REPOS") == []
        await fake.connections[0].send(json.dumps({"type": "RUNNER_RESCAN"}))
        await wait_until(lambda: fake.of("RUNNER_REPOS"))
        assert fake.of("RUNNER_REPOS")[0]["repos"] == ["acme/api", "acme/repo"]
        shutil.rmtree(api)
        await fake.connections[0].send(json.dumps({"type": "RUNNER_RESCAN"}))
        await wait_until(lambda: len(fake.of("RUNNER_REPOS")) == 2)
        assert fake.of("RUNNER_REPOS")[1]["repos"] == ["acme/repo"]
        await asyncio.sleep(0.3)
        assert len(fake.of("RUNNER_REPOS")) == 2
        stop.set()
        await fake.connections[0].close()
        await asyncio.wait_for(task, 5)


async def test_rescan_reports_a_clone_made_by_hand_right_away(repo: Path, tmp_path: Path) -> None:
    """RF-26: RUNNER_RESCAN scans the root now and answers with RUNNER_REPOS, even when nothing changed."""
    fake = FakeServer()
    async with serve(fake.handler, "127.0.0.1", 0) as server:
        client = make_client(server.sockets[0].getsockname()[1], "good", repo)
        stop = asyncio.Event()
        task = asyncio.create_task(client.run_forever(stop))
        await asyncio.wait_for(client.registered.wait(), 5)
        await fake.connections[0].send(json.dumps({"type": "RUNNER_RESCAN"}))
        await wait_until(lambda: fake.of("RUNNER_REPOS"))
        assert fake.of("RUNNER_REPOS")[0]["repos"] == ["acme/repo"]
        api = tmp_path / "api"
        subprocess.run(["git", "clone", "-q", str(repo), str(api)], check=True)
        git(api, "remote", "set-url", "origin", "https://github.com/Acme/API.git")
        await fake.connections[0].send(json.dumps({"type": "RUNNER_RESCAN"}))
        await wait_until(lambda: len(fake.of("RUNNER_REPOS")) == 2)
        assert fake.of("RUNNER_REPOS")[1]["repos"] == ["acme/api", "acme/repo"]
        assert client.repos == ["acme/api", "acme/repo"]
        stop.set()
        await fake.connections[0].close()
        await asyncio.wait_for(task, 5)


async def test_rescan_measures_the_requested_projects_with_their_worktrees(repo: Path) -> None:
    """v11 (D5): RUNNER_RESCAN answers RUNNER_REPOS and measures each requested clone plus its worktrees."""
    fake = FakeServer()
    async with serve(fake.handler, "127.0.0.1", 0) as server:
        client, stop, task = await start_client(fake, server.sockets[0].getsockname()[1], repo)
        worktrees = client.executor.data_dir / "worktrees" / PROJECT_ID
        worktrees.mkdir(parents=True)
        (worktrees / "work.bin").write_bytes(b"x" * 50_000)
        await fake.connections[0].send(
            json.dumps(
                {"type": "RUNNER_RESCAN", "projects": [{"project_id": PROJECT_ID, "repo_url": REPO_URL}]}
            )
        )
        await wait_until(lambda: fake.of("REPO_STATS"))
        kinds = [m["type"] for m in fake.received if m["type"] in ("RUNNER_REPOS", "REPO_STATS")]
        assert kinds == ["RUNNER_REPOS", "REPO_STATS"]
        stats = fake.of("REPO_STATS")[0]
        assert stats["repository_id"] == PROJECT_ID
        assert stats["path"] == str(repo)
        assert stats["worktrees_size_bytes"] >= 50_000
        assert stats["size_bytes"] == directory_size(repo) + stats["worktrees_size_bytes"]
        stop.set()
        await fake.connections[0].close()
        await asyncio.wait_for(task, 5)


async def test_rescan_measures_a_renamed_clone_instead_of_reporting_it_missing(
    repo: Path, tmp_path: Path
) -> None:
    """#256: the folder is not `<root>/<repo>`, but its `origin` matches, so the rescan measures it."""
    renamed = repo.rename(repo.parent / "design-system")
    fake = FakeServer()
    async with serve(fake.handler, "127.0.0.1", 0) as server:
        client, stop, task = await start_client(fake, server.sockets[0].getsockname()[1], renamed)
        await fake.connections[0].send(
            json.dumps(
                {"type": "RUNNER_RESCAN", "projects": [{"project_id": PROJECT_ID, "repo_url": REPO_URL}]}
            )
        )
        await wait_until(lambda: fake.of("REPO_STATS"))
        assert fake.of("CLONE_MISSING") == []
        assert fake.of("REPO_STATS")[0]["path"] == str(renamed)
        stop.set()
        await fake.connections[0].close()
        await asyncio.wait_for(task, 5)


async def test_rescan_reports_an_unusable_clone_as_clone_missing(repo: Path) -> None:
    """v11 (D1): a requested project without a usable clone gets CLONE_MISSING instead of a measurement."""
    fake = FakeServer()
    async with serve(fake.handler, "127.0.0.1", 0) as server:
        client, stop, task = await start_client(fake, server.sockets[0].getsockname()[1], repo)
        await fake.connections[0].send(
            json.dumps(
                {
                    "type": "RUNNER_RESCAN",
                    "projects": [
                        {"project_id": PROJECT_ID, "repo_url": "https://github.com/acme/absent"},
                    ],
                }
            )
        )
        await wait_until(lambda: fake.of("CLONE_MISSING"))
        missing = fake.of("CLONE_MISSING")[0]
        assert (missing["repository_id"], missing["reason"]) == (PROJECT_ID, "missing")
        assert missing["path"] == str(repo.parent / "absent")
        # The message loop and the session stay healthy; nothing is measured for the missing clone.
        await fake.connections[0].send(json.dumps({"type": "RUNNER_CONFIG", "max_parallel": 4}))
        await wait_until(lambda: client.executor.slots.limit == 4)
        await asyncio.sleep(0.2)
        assert fake.of("REPO_STATS") == []
        stop.set()
        await fake.connections[0].close()
        await asyncio.wait_for(task, 5)


async def test_rescan_canonicalizes_the_requested_project_id(repo: Path) -> None:
    """R3: an alias in RUNNER_RESCAN is measured under the canonical id and its canonical worktrees folder."""
    fake = FakeServer()
    async with serve(fake.handler, "127.0.0.1", 0) as server:
        client, stop, task = await start_client(fake, server.sockets[0].getsockname()[1], repo)
        worktrees = client.executor.data_dir / "worktrees" / PROJECT_ID
        worktrees.mkdir(parents=True)
        (worktrees / "work.bin").write_bytes(b"x" * 50_000)
        await fake.connections[0].send(
            json.dumps(
                {"type": "RUNNER_RESCAN", "repositories": [{"repository_id": PROJECT_ID.upper(), "repo_url": REPO_URL}]}
            )
        )
        await wait_until(lambda: fake.of("REPO_STATS"))
        stats = fake.of("REPO_STATS")[0]
        assert stats["repository_id"] == PROJECT_ID
        assert stats["worktrees_size_bytes"] >= 50_000
        stop.set()
        await fake.connections[0].close()
        await asyncio.wait_for(task, 5)


async def test_rescan_reports_clone_missing_with_the_canonical_id(repo: Path) -> None:
    """R3: CLONE_MISSING carries the canonical id too, so the cloud sees one project, not an alias."""
    fake = FakeServer()
    async with serve(fake.handler, "127.0.0.1", 0) as server:
        _, stop, task = await start_client(fake, server.sockets[0].getsockname()[1], repo)
        await fake.connections[0].send(
            json.dumps(
                {
                    "type": "RUNNER_RESCAN",
                    "projects": [
                        {"project_id": PROJECT_ID.upper(), "repo_url": "https://github.com/acme/absent"},
                    ],
                }
            )
        )
        await wait_until(lambda: fake.of("CLONE_MISSING"))
        missing = fake.of("CLONE_MISSING")[0]
        assert (missing["repository_id"], missing["reason"]) == (PROJECT_ID, "missing")
        stop.set()
        await fake.connections[0].close()
        await asyncio.wait_for(task, 5)


async def test_rescan_ignores_a_project_with_an_invalid_id(repo: Path) -> None:
    """R3: a non-UUID id cannot reach the measurement or CLONE_MISSING; the other entries still run."""
    fake = FakeServer()
    async with serve(fake.handler, "127.0.0.1", 0) as server:
        client, stop, task = await start_client(fake, server.sockets[0].getsockname()[1], repo)
        await fake.connections[0].send(
            json.dumps(
                {
                    "type": "RUNNER_RESCAN",
                    "projects": [
                        {"project_id": "proj-1", "repo_url": REPO_URL},
                        {"project_id": PROJECT_ID, "repo_url": REPO_URL},
                    ],
                }
            )
        )
        await wait_until(lambda: fake.of("REPO_STATS"))
        assert [m["repository_id"] for m in fake.of("REPO_STATS")] == [PROJECT_ID]
        assert fake.of("CLONE_MISSING") == []
        # The message loop and the session stay healthy after the ignored entry.
        await fake.connections[0].send(json.dumps({"type": "RUNNER_CONFIG", "max_parallel": 4}))
        await wait_until(lambda: client.executor.slots.limit == 4)
        stop.set()
        await fake.connections[0].close()
        await asyncio.wait_for(task, 5)


async def test_rescan_measures_off_the_message_loop(repo: Path) -> None:
    """RF-31: walking the disk runs in a thread; RUNNER_REPOS and the heartbeat never wait for it."""
    started, release = threading.Event(), threading.Event()

    def slow(_: Path) -> int:
        started.set()
        release.wait(5)
        return 1

    fake = FakeServer(max_parallel=1)
    async with serve(fake.handler, "127.0.0.1", 0) as server:
        client, stop, task = await start_client(fake, server.sockets[0].getsockname()[1], repo)
        client.sizes.measure = slow
        ws = fake.connections[0]
        await ws.send(
            json.dumps(
                {"type": "RUNNER_RESCAN", "projects": [{"project_id": PROJECT_ID, "repo_url": REPO_URL}]}
            )
        )
        await asyncio.to_thread(started.wait, 5)
        # The answer to the rescan is already out while the disk is being walked.
        assert fake.of("RUNNER_REPOS")
        assert client.registered.is_set()
        await ws.send(json.dumps({"type": "RUNNER_CONFIG", "max_parallel": 4}))
        await wait_until(lambda: client.executor.slots.limit == 4)
        release.set()
        await wait_until(lambda: fake.of("REPO_STATS"))
        assert fake.of("REPO_STATS")[0]["size_bytes"] == 1
        stop.set()
        await ws.close()
        await asyncio.wait_for(task, 5)


async def test_drain_tells_the_cloud_and_again_after_reconnecting(repo: Path) -> None:
    fake = FakeServer()
    async with serve(fake.handler, "127.0.0.1", 0) as server:
        client, stop, task = await start_client(fake, server.sockets[0].getsockname()[1], repo)
        await client.drain()
        await client.drain()  # idempotent: a second `stop --wait` sends nothing new
        await wait_until(lambda: len(fake.of("RUNNER_DRAINING")) == 1)
        assert client.draining
        # The new session is unknown to the cloud: the runner says it again after registering (D9).
        await fake.connections[0].close()
        await wait_until(lambda: len(fake.of("RUNNER_DRAINING")) == 2)
        assert fake.registrations == 2
        stop.set()
        await fake.connections[1].close()
        await asyncio.wait_for(task, 5)


async def test_drain_while_offline_is_sent_on_registration(repo: Path) -> None:
    client = RunnerClient("ws://127.0.0.1:1", "good", "r", lambda c: Executor(c.root_dir, c.send), root_dir=repo.parent)
    await client.drain()
    # Not buffered: the next session sends it right after RUNNER_REGISTERED.
    assert client.draining and list(client._pending) == []


async def test_a_job_dispatched_during_the_drain_still_runs(repo: Path) -> None:
    fake = FakeServer()
    async with serve(fake.handler, "127.0.0.1", 0) as server:
        client, stop, task = await start_client(fake, server.sockets[0].getsockname()[1], repo)
        await client.drain()
        # Dispatched before the cloud read RUNNER_DRAINING: giving it back would fail the user's card.
        await fake.connections[0].send(json.dumps(card_job([{"name": "A", "command": "echo late"}])))
        await wait_until(lambda: fake.of("JOB_FINISHED"))
        assert fake.of("JOB_FINISHED")[0]["status"] == "success"
        stop.set()
        await fake.connections[0].close()
        await asyncio.wait_for(task, 5)


async def test_clone_request_reports_repos_right_away_outside_the_slots(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "source"
    source.mkdir()
    git(source, "init", "-q", "-b", "main")
    git(source, "-c", "user.email=t@example.com", "-c", "user.name=T", "commit", "-q", "--allow-empty", "-m", "init")
    monkeypatch.setenv("GIT_CONFIG_COUNT", "1")
    monkeypatch.setenv("GIT_CONFIG_KEY_0", f"url.file://{source}.insteadOf")
    monkeypatch.setenv("GIT_CONFIG_VALUE_0", "https://github.com/acme/demo")
    fake = FakeServer(max_parallel=1)
    async with serve(fake.handler, "127.0.0.1", 0) as server:
        port = server.sockets[0].getsockname()[1]
        # No periodic scan: only the clone itself can send RUNNER_REPOS in this test (RF-15).
        client = make_client(port, "good", repo)
        stop = asyncio.Event()
        task = asyncio.create_task(client.run_forever(stop))
        await asyncio.wait_for(client.registered.wait(), 5)
        await wait_until(lambda: client.executor.slots.limit == 1)
        # Every job slot is taken: the clone does not need one (RNF-05).
        await client.executor.slots.acquire()
        await fake.connections[0].send(
            json.dumps(
                {"type": "CLONE_REQUEST", "request_id": "req-1", "project_id": PROJECT_ID,
                 "repo_url": "https://github.com/acme/demo", "attempt": 1}
            )
        )
        await wait_until(lambda: fake.of("CLONE_RESULT"))
        kinds = [m["type"] for m in fake.received if m["type"] in ("RUNNER_REPOS", "CLONE_RESULT")]
        assert kinds == ["RUNNER_REPOS", "CLONE_RESULT"]
        assert fake.of("RUNNER_REPOS")[0]["repos"] == ["acme/demo", "acme/repo"]
        assert fake.of("CLONE_RESULT")[0]["status"] == "success"
        # Then the clone's size, measured in the background (D13).
        await wait_until(lambda: fake.of("REPO_STATS"))
        stats = fake.of("REPO_STATS")[0]
        assert stats["repository_id"] == PROJECT_ID and stats["size_bytes"] > 0
        assert client.executor.slots.active == 1
        await client.executor.slots.release()
        stop.set()
        await fake.connections[0].close()
        await asyncio.wait_for(task, 5)


async def test_clone_delete_removes_the_clone_and_reports_repos_first(repo: Path) -> None:
    """v11 (D1, D4): CLONE_DELETE_RESULT is correlated and comes after RUNNER_REPOS with the project gone."""
    subprocess.run(["git", "init", "-q", "--bare", str(repo.parent / REMOTE)], check=True)
    git(repo, "push", "--quiet", "--set-upstream", "origin", "main")
    fake = FakeServer()
    async with serve(fake.handler, "127.0.0.1", 0) as server:
        port = server.sockets[0].getsockname()[1]
        client = make_client(port, "good", repo)
        stop = asyncio.Event()
        task = asyncio.create_task(client.run_forever(stop))
        await asyncio.wait_for(client.registered.wait(), 5)
        await fake.connections[0].send(
            json.dumps(
                {"type": "CLONE_DELETE", "request_id": "req-1", "project_id": DELETE_PROJECT_ID,
                 "repo_url": REPO_URL, "force": False}
            )
        )
        await wait_until(lambda: fake.of("CLONE_DELETE_RESULT"))
        kinds = [m["type"] for m in fake.received if m["type"] in ("RUNNER_REPOS", "CLONE_DELETE_RESULT")]
        assert kinds == ["RUNNER_REPOS", "CLONE_DELETE_RESULT"]
        assert fake.of("RUNNER_REPOS")[0]["repos"] == []
        result = fake.of("CLONE_DELETE_RESULT")[0]
        assert (result["request_id"], result["project_id"], result["status"]) == ("req-1", DELETE_PROJECT_ID, "deleted")
        assert not repo.exists()
        stop.set()
        await fake.connections[0].close()
        await asyncio.wait_for(task, 5)


async def test_clone_delete_is_blocked_by_git_pending_unless_forced(repo: Path) -> None:
    """v11 (D4): a dirty clone blocks the normal deletion; `force` then skips only the git check."""
    (repo / "notes.txt").write_text("wip")
    fake = FakeServer()
    async with serve(fake.handler, "127.0.0.1", 0) as server:
        port = server.sockets[0].getsockname()[1]
        client = make_client(port, "good", repo)
        stop = asyncio.Event()
        task = asyncio.create_task(client.run_forever(stop))
        await asyncio.wait_for(client.registered.wait(), 5)
        request = {"type": "CLONE_DELETE", "request_id": "req-1", "project_id": DELETE_PROJECT_ID, "repo_url": REPO_URL}
        await fake.connections[0].send(json.dumps({**request, "force": False}))
        await wait_until(lambda: fake.of("CLONE_DELETE_RESULT"))
        blocked = fake.of("CLONE_DELETE_RESULT")[0]
        assert blocked["status"] == "blocked_git_pending"
        assert blocked["git_issues"][0]["dirty"] is True
        assert repo.exists()
        await fake.connections[0].send(json.dumps({**request, "force": True}))
        await wait_until(lambda: len(fake.of("CLONE_DELETE_RESULT")) == 2)
        assert fake.of("CLONE_DELETE_RESULT")[1]["status"] == "deleted"
        assert not repo.exists()
        stop.set()
        await fake.connections[0].close()
        await asyncio.wait_for(task, 5)


async def test_register_includes_detected_harnesses(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """T037/T040: RUNNER_REGISTER reports the CLI harnesses detected in PATH at connection time."""
    monkeypatch.setattr(
        "agentic_runner.harnesses.base.shutil.which",
        lambda b: f"/usr/local/bin/{b}" if b in {"agy", "claude"} else None,
    )
    fake = FakeServer()
    async with serve(fake.handler, "127.0.0.1", 0) as server:
        client, stop, task = await start_client(fake, server.sockets[0].getsockname()[1], repo)
        register = fake.registers[0]
        assert register["protocol_version"] == 19
        assert register["harnesses"] == ["agy", "claude"]
        assert client.harnesses == ["agy", "claude"]
        stop.set()
        await fake.connections[0].close()
        await asyncio.wait_for(task, 5)


async def test_rescan_redetects_harnesses_and_nothing_else_scans(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """T037/T040 + D5 (epic 2866c246): only RUNNER_RESCAN re-detects harnesses; no background scan does."""
    from agentic_runner.harnesses import detect_available_harnesses as real_detect

    available = {"claude"}
    detect_calls = 0

    def spy_detect() -> list[str]:
        nonlocal detect_calls
        detect_calls += 1
        return real_detect()

    monkeypatch.setattr(
        "agentic_runner.harnesses.base.shutil.which",
        lambda b: f"/usr/local/bin/{b}" if b in available else None,
    )
    monkeypatch.setattr("agentic_runner.client.detect_available_harnesses", spy_detect)

    fake = FakeServer()
    async with serve(fake.handler, "127.0.0.1", 0) as server:
        client = make_client(server.sockets[0].getsockname()[1], "good", repo)
        stop = asyncio.Event()
        task = asyncio.create_task(client.run_forever(stop))
        await asyncio.wait_for(client.registered.wait(), 5)
        assert fake.registers[0]["harnesses"] == ["claude"]
        assert detect_calls == 1

        # A clone appearing is not scanned in the background, and PATH is not polled.
        api = tmp_path / "api"
        subprocess.run(["git", "clone", "-q", str(repo), str(api)], check=True)
        git(api, "remote", "set-url", "origin", "https://github.com/Acme/API.git")
        await asyncio.sleep(0.3)
        assert fake.of("RUNNER_REPOS") == []
        assert detect_calls == 1

        # Now `agy` becomes available; RUNNER_RESCAN ("Verificar agora") re-detects and reports it.
        available.add("agy")
        await fake.connections[0].send(json.dumps({"type": "RUNNER_RESCAN"}))
        await wait_until(lambda: fake.of("RUNNER_REPOS"))
        rescan_msg = fake.of("RUNNER_REPOS")[0]
        assert rescan_msg["repos"] == ["acme/api", "acme/repo"]
        assert rescan_msg["harnesses"] == ["agy", "claude"]
        assert client.harnesses == ["agy", "claude"]
        assert detect_calls == 2

        stop.set()
        await fake.connections[0].close()
        await asyncio.wait_for(task, 5)


async def test_worktree_release_and_sync_forward_workspace_project_id(repo: Path) -> None:
    """R3: multi-repo WORKTREE_RELEASE/WORKTREE_SYNC forward project_id for epic workspace cleanup."""
    repo_id = "11111111-1111-1111-1111-111111111111"
    epic_id = "6a5b4c3d-2e1f-4a0b-9c8d-7e6f5a4b3c2d"
    calls: list[tuple[str, tuple[Any, ...], dict[str, Any]]] = []
    fake = FakeServer()
    async with serve(fake.handler, "127.0.0.1", 0) as server:
        client, stop, task = await start_client(fake, server.sockets[0].getsockname()[1], repo)
        client.executor.release_worktree = lambda *a, **kw: calls.append(("release", a, kw))  # type: ignore[method-assign]
        client.executor.sync_worktrees = lambda *a, **kw: calls.append(("sync", a, kw))  # type: ignore[method-assign]
        ws = fake.connections[0]
        await ws.send(
            json.dumps(
                {
                    "type": "WORKTREE_RELEASE",
                    "project_id": PROJECT_ID,
                    "repository_id": repo_id,
                    "kind": "epic",
                    "id": epic_id,
                }
            )
        )
        await ws.send(
            json.dumps(
                {
                    "type": "WORKTREE_SYNC",
                    "project_id": PROJECT_ID,
                    "repository_id": repo_id,
                    "cards": [],
                    "epics": [epic_id],
                }
            )
        )
        await wait_until(lambda: len(calls) == 2)
        assert calls == [
            ("release", (repo_id, "epic", epic_id), {"workspace_project_id": PROJECT_ID}),
            ("sync", (repo_id, [], [epic_id]), {"workspace_project_id": PROJECT_ID}),
        ]
        stop.set()
        await ws.close()
        await asyncio.wait_for(task, 5)
