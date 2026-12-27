"""Issue #456: a planning workspace is read-only by contract, whatever the caller passes to `_run_step`."""

import ast
import asyncio
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from agentic_runner import executor as executor_module
from agentic_runner.discover_worktree import PlanningWorkspace, WorkspaceRepository
from agentic_runner.executor import BuiltPrompt, Executor
from tests.conftest import PROJECT_ID, REPO_URL, Recorder, epic_job, git, steps


async def test_run_step_in_a_planning_workspace_keeps_the_guard_without_force_read_only(
    repo: Path, tmp_path: Path
) -> None:
    """`workspace=ws` with `force_read_only=False` and `can_write=True` must still be read-only and guarded."""
    (repo / "README.md").write_text("demo\n")
    git(repo, "add", "README.md")
    git(repo, "commit", "-q", "-m", "readme")
    bare = tmp_path / "remote.git"
    subprocess.run(["git", "clone", "-q", "--bare", str(repo), str(bare)], check=True)
    git(repo, "fetch", "-q", "origin")

    rec = Recorder()
    runner = Executor(repo.parent, rec, data_dir=tmp_path / "data")
    path = tmp_path / "data" / "workspaces" / PROJECT_ID / "epics" / "e-1"
    workspace = PlanningWorkspace(path)
    repository = WorkspaceRepository(
        repository_id=PROJECT_ID, repo_url=REPO_URL, ref="main", label="acme/repo", folder="repo", origin=repo
    )
    [step] = steps(
        {
            "name": "Gerador",
            "can_write": True,
            "command": "printf 'can_write=%s\\n' \"$AGENTIC_CAN_WRITE\"; echo stray > stray.txt; "
            "echo dirty >> repo/README.md",
        }
    )

    async def log(_stream: str, _chunk: str) -> None:
        pass

    async with workspace.turn([repository]):
        await workspace.prepare([repository], log)
        output = await runner._run_step(
            "job-456", step, None, lambda _s, _c, _w: BuiltPrompt("prompt"), log, cwd=path, workspace=workspace
        )

    assert "can_write=0" in output
    assert not (path / "stray.txt").exists()
    assert (path / "repo" / "README.md").read_text() == "demo\n"


def _executor_class() -> ast.ClassDef:
    tree = ast.parse(Path(executor_module.__file__).read_text())
    return next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Executor")


def test_workspaces_cache_is_written_only_by_cached_workspace() -> None:
    """`Executor._workspaces[...] = ...` and `.setdefault`/`.update` live only in `_cached_workspace`, so a new
    opener cannot create an entry (and a key) of its own."""
    writers: set[str] = set()
    for method in ast.walk(_executor_class()):
        if not isinstance(method, ast.FunctionDef | ast.AsyncFunctionDef):
            continue
        for node in ast.walk(method):
            store = (
                isinstance(node, ast.Subscript)
                and isinstance(node.ctx, ast.Store)
                and isinstance(node.value, ast.Attribute)
                and node.value.attr == "_workspaces"
            )
            call = (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr in {"setdefault", "update"}
                and isinstance(node.func.value, ast.Attribute)
                and node.func.value.attr == "_workspaces"
            )
            if store or call:
                writers.add(method.name)
    assert writers == {"_cached_workspace"}


def test_workspace_keys_are_built_by_the_key_helpers_only() -> None:
    """The `discover:` / `epic:` key formats are spelled in one place each."""
    source = Path(executor_module.__file__).read_text()
    assert source.count('f"discover:') == 1
    assert source.count('f"epic:') == 1
    assert executor_module._discover_workspace_key("p") == "discover:p"
    assert executor_module._epic_workspace_key("p", "e") == "epic:p:e"


# ---------- contract table: every opener of a PlanningWorkspace (issue #456) ----------

EPIC_ID = "6a5b4c3d-2e1f-4a0b-9c8d-7e6f5a4b3c2d"
FEATURE_BRANCH = "epic/e-1-auth"
STRAY_COMMAND = (
    "printf 'can_write=%s\\n' \"$AGENTIC_CAN_WRITE\"; echo stray > stray.txt; echo dirty >> repo/README.md"
)


@dataclass(frozen=True)
class Opener:
    """One way to open a planning workspace: the `Executor` method that does it and what the contract says."""

    name: str
    method: str  # the only `Executor` method calling `_cached_workspace` for it
    key: str
    persistent: bool  # kept after release/sync (Discover) or removed once idle (epic card generation)
    takes_slot: bool = True  # Discover turns take no job slot (FR-011): a full SlotLimiter does not hold them back

    def job(self) -> dict[str, Any]:
        step = steps({"name": "Agent", "can_write": True, "command": STRAY_COMMAND})
        if self.name == "discover":
            return {
                "type": "DISCOVER_DISPATCH", "job_id": "dj-1", "idea_id": "idea-1", "turn_id": "turn-1",
                "kind": "chat", "project_name": "Shop", "base_branch": "main", "project_id": PROJECT_ID,
                "repo_url": REPO_URL, "session_id": None, "message": "oi", "transcript": "", "step": step[0],
            }
        return epic_job(
            "generate_cards",
            epic_id=EPIC_ID,
            feature_branch=FEATURE_BRANCH,
            repositories=[
                {"repository_id": PROJECT_ID, "repo_url": REPO_URL, "base_branch": FEATURE_BRANCH,
                 "label": "acme/repo", "folder": "repo"}
            ],
            steps=step,
        )

    def path(self, data: Path) -> Path:
        if self.name == "discover":
            return data / "workspaces" / PROJECT_ID / "discover"
        return data / "workspaces" / PROJECT_ID / "epics" / EPIC_ID


OPENERS = [
    Opener("discover", "_workspace_of", f"discover:{PROJECT_ID}", persistent=True, takes_slot=False),
    Opener("epic generate_cards", "_epic_workspace", f"epic:{PROJECT_ID}:{EPIC_ID}", persistent=False),
]


@pytest.fixture
def origin(repo: Path, tmp_path: Path) -> Path:
    """`repo` with a README on main and the epic's feature branch, both fetched from a bare remote."""
    (repo / "README.md").write_text("demo\n")
    git(repo, "add", "README.md")
    git(repo, "commit", "-q", "-m", "readme")
    bare = tmp_path / "remote.git"
    subprocess.run(["git", "clone", "-q", "--bare", str(repo), str(bare)], check=True)
    git(bare, "branch", FEATURE_BRANCH, "main")
    git(repo, "fetch", "-q", "origin")
    return repo


async def _run(opener: Opener, origin: Path, tmp_path: Path) -> tuple[Executor, Recorder]:
    rec = Recorder()
    runner = Executor(origin.parent, rec, data_dir=tmp_path / "data")
    runner.submit(opener.job())
    # Reserved synchronously by `submit`, before the job waits for a slot: the clone cannot be deleted under it.
    assert runner.active_jobs_of(PROJECT_ID)
    [task] = list(runner._tasks.values())
    await asyncio.wait_for(task, 60)
    return runner, rec


@pytest.mark.parametrize("opener", OPENERS, ids=lambda o: o.name)
async def test_opener_reserves_the_clone_before_taking_a_slot(opener: Opener, origin: Path, tmp_path: Path) -> None:
    rec = Recorder()
    runner = Executor(origin.parent, rec, data_dir=tmp_path / "data")
    async with runner.slots:  # no slot left for the job
        runner.submit(opener.job())
        assert runner.active_jobs_of(PROJECT_ID)
        assert runner.active_jobs_at(origin)
        [task] = list(runner._tasks.values())
        await asyncio.sleep(0.1)
        if opener.takes_slot:  # a Discover turn takes no slot, so it may legitimately finish meanwhile
            assert not task.done()
    await asyncio.wait_for(task, 60)
    assert not runner.active_jobs_of(PROJECT_ID)


@pytest.mark.parametrize("opener", OPENERS, ids=lambda o: o.name)
async def test_opener_runs_its_agent_read_only_with_the_guard(opener: Opener, origin: Path, tmp_path: Path) -> None:
    runner, rec = await _run(opener, origin, tmp_path)

    assert "can_write=0" in rec.output()
    path = opener.path(tmp_path / "data")
    assert not (path / "stray.txt").exists()
    assert (path / "repo" / "README.md").read_text() == "demo\n"
    assert opener.key in runner._workspaces


@pytest.mark.parametrize("opener", OPENERS, ids=lambda o: o.name)
async def test_opener_cleanup_policy_on_sync(opener: Opener, origin: Path, tmp_path: Path) -> None:
    runner, _ = await _run(opener, origin, tmp_path)
    path = opener.path(tmp_path / "data")
    assert path.exists() and opener.key in runner._workspaces

    await asyncio.wait_for(runner.sync_worktrees(PROJECT_ID, [], [], workspace_project_id=PROJECT_ID), 30)

    assert path.exists() is opener.persistent
    assert (opener.key in runner._workspaces) is opener.persistent


def test_openers_table_covers_every_workspace_opener() -> None:
    """Every `Executor` method calling `_cached_workspace` is a row of `OPENERS`: a new opener must add its row
    (and with it the reserve / read-only / cleanup cases above)."""
    callers = {
        method.name
        for method in ast.walk(_executor_class())
        if isinstance(method, ast.FunctionDef | ast.AsyncFunctionDef)
        and any(
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "_cached_workspace"
            for node in ast.walk(method)
        )
    }
    assert callers == {opener.method for opener in OPENERS}
