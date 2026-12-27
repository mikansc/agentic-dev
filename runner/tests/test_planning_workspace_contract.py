"""Issue #456: a planning workspace is read-only by contract, whatever the caller passes to `_run_step`."""

import subprocess
from pathlib import Path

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
