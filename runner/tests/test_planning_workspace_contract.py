"""Issue #456: a planning workspace is read-only by contract, whatever the caller passes to `_run_step`."""

import ast
import subprocess
from pathlib import Path

from agentic_runner import executor as executor_module
from agentic_runner.discover_worktree import PlanningWorkspace, WorkspaceRepository
from agentic_runner.executor import Executor
from tests.conftest import PROJECT_ID, REPO_URL, Recorder, git, steps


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
            "job-456", step, None, lambda _s, _c, _w: "prompt", log, cwd=path, workspace=workspace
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
