import shutil
from pathlib import Path

import pytest

from agentic_runner.tools.workspace_guard import (
    NotAGitRepository,
    restore,
    restore_workspace,
    snapshot,
    snapshot_workspace,
)
from tests.conftest import git


@pytest.fixture
def project(repo: Path) -> Path:
    (repo / "src").mkdir()
    (repo / "src" / "app.py").write_text("print('v1')\n")
    (repo / "run.sh").write_text("#!/bin/sh\n")
    (repo / "run.sh").chmod(0o755)
    (repo / ".gitignore").write_text("build/\n")
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "base")
    return repo


async def test_new_files_are_removed(project: Path) -> None:
    snap = await snapshot(project)
    (project / "NOTES.md").write_text("notes")
    (project / "docs" / "deep").mkdir(parents=True)
    (project / "docs" / "deep" / "x.md").write_text("x")
    assert await restore(project, snap) == ["NOTES.md", "docs/deep/x.md"]
    assert git(project, "status", "--porcelain") == ""
    assert not (project / "docs").exists()


async def test_modified_and_deleted_tracked_files_come_back(project: Path) -> None:
    snap = await snapshot(project)
    (project / "src" / "app.py").write_text("hacked")
    (project / "run.sh").unlink()
    assert await restore(project, snap) == ["run.sh", "src/app.py"]
    assert (project / "src" / "app.py").read_text() == "print('v1')\n"
    assert (project / "run.sh").stat().st_mode & 0o111
    assert git(project, "status", "--porcelain") == ""


async def test_developer_changes_made_before_are_preserved(project: Path) -> None:
    (project / "src" / "app.py").write_text("print('wip')\n")
    (project / "draft.txt").write_text("mine")
    git(project, "add", "draft.txt")
    before = git(project, "status", "--porcelain")
    snap = await snapshot(project)

    # The agent touches the developer's files and reverts one of them to HEAD.
    (project / "draft.txt").write_text("agent")
    git(project, "checkout", "--", "src/app.py")
    git(project, "add", "-A")

    assert await restore(project, snap) == ["draft.txt", "src/app.py"]
    assert (project / "src" / "app.py").read_text() == "print('wip')\n"
    assert (project / "draft.txt").read_text() == "mine"
    assert git(project, "status", "--porcelain") == before


async def test_staged_changes_are_unstaged(project: Path) -> None:
    snap = await snapshot(project)
    (project / "src" / "app.py").write_text("x")
    git(project, "add", "src/app.py")
    await restore(project, snap)
    assert git(project, "status", "--porcelain") == ""


async def test_commits_and_branch_switches_are_undone(project: Path) -> None:
    head = git(project, "rev-parse", "HEAD").strip()
    snap = await snapshot(project)
    (project / "src" / "app.py").write_text("committed by agent")
    git(project, "commit", "-q", "-am", "agent commit")
    git(project, "checkout", "-q", "-b", "other")
    (project / "other.txt").write_text("o")

    reverted = await restore(project, snap)
    assert reverted[0] == "HEAD"
    assert "other.txt" in reverted
    assert git(project, "branch", "--show-current").strip() == "main"
    assert git(project, "rev-parse", "HEAD").strip() == head
    assert (project / "src" / "app.py").read_text() == "print('v1')\n"
    assert git(project, "status", "--porcelain") == ""


async def test_ignored_paths_are_left_alone(project: Path) -> None:
    snap = await snapshot(project)
    (project / "build").mkdir()
    (project / "build" / "out.js").write_text("bundle")
    assert await restore(project, snap) == []
    assert (project / "build" / "out.js").exists()


async def test_nothing_to_revert(project: Path) -> None:
    snap = await snapshot(project)
    assert await restore(project, snap) == []


async def test_requires_a_git_repository(tmp_path: Path) -> None:
    with pytest.raises(NotAGitRepository):
        await snapshot(tmp_path)


# ---------- workspace mode (epic 1e9a218d, D4) ----------


@pytest.fixture
def common(project: Path, tmp_path: Path) -> Path:
    """A planning workspace: a plain folder with two worktrees of `project`, at `api/` and `web/`."""
    root = tmp_path / "workspace"
    root.mkdir()
    for folder in ("api", "web"):
        git(project, "worktree", "add", "-q", "--detach", str(root / folder), "HEAD")
    return root


async def test_workspace_writes_in_every_child_are_reverted(common: Path) -> None:
    snap = await snapshot_workspace(common, ["api", "web"])
    (common / "api" / "src" / "app.py").write_text("hacked")
    (common / "web" / "NOTES.md").write_text("notes")
    git(common / "web", "commit", "-q", "--allow-empty", "-m", "agent")

    reverted = await restore_workspace(common, snap)

    assert reverted == ["api/src/app.py", "web/HEAD", "web/NOTES.md"]
    for folder in ("api", "web"):
        assert git(common / folder, "status", "--porcelain") == ""
    assert (common / "api" / "src" / "app.py").read_text() == "print('v1')\n"


async def test_files_created_in_the_common_folder_are_removed(common: Path) -> None:
    snap = await snapshot_workspace(common, ["api", "web"])
    (common / "PLAN.md").write_text("plan")
    (common / "notes" / "deep").mkdir(parents=True)
    (common / "notes" / "deep" / "x.md").write_text("x")

    assert await restore_workspace(common, snap) == ["PLAN.md", "notes/"]
    assert sorted(p.name for p in common.iterdir()) == ["api", "web"]


async def test_a_worktree_mounted_meanwhile_is_kept(common: Path, project: Path) -> None:
    snap = await snapshot_workspace(common, ["api"])
    git(project, "worktree", "add", "-q", "--detach", str(common / "mobile"), "HEAD")
    (common / "stray.txt").write_text("x")

    assert await restore_workspace(common, snap, keep={"api", "web", "mobile"}) == ["stray.txt"]
    assert (common / "mobile" / "src" / "app.py").exists()


async def test_a_removed_child_is_reported_and_the_rest_restored(common: Path) -> None:
    snap = await snapshot_workspace(common, ["api", "web"])
    shutil.rmtree(common / "api")
    (common / "web" / "run.sh").unlink()

    assert await restore_workspace(common, snap) == ["api/", "web/run.sh"]
    assert (common / "web" / "run.sh").exists()


async def test_nothing_to_revert_in_the_workspace(common: Path) -> None:
    snap = await snapshot_workspace(common, ["api", "web"])
    assert await restore_workspace(common, snap) == []
