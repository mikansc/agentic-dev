import shutil
import subprocess
from pathlib import Path

import pytest

from agentic_runner.tools import git
from tests.conftest import REMOTE
from tests.conftest import git as run_git


async def test_branch_exists_and_current_branch(repo: Path) -> None:
    assert await git.current_branch(repo) == "main"
    assert await git.branch_exists(repo, "refs/heads/main")
    assert not await git.branch_exists(repo, "refs/heads/nope")
    assert not await git.branch_exists(repo, "origin/main")


async def test_current_branch_is_none_when_detached_or_not_a_repo(repo: Path, tmp_path: Path) -> None:
    await git.detach(repo)
    assert await git.current_branch(repo) is None
    assert await git.is_clean(repo)
    plain = tmp_path / "plain"
    plain.mkdir()
    assert await git.current_branch(plain) is None


async def test_partial_clone_filter(repo: Path, tmp_path: Path) -> None:
    assert await git.partial_clone_filter(repo) is None
    run_git(repo, "config", "remote.origin.partialclonefilter", "blob:none")
    assert await git.partial_clone_filter(repo) == "blob:none"
    assert await git.partial_clone_filter(tmp_path) is None


async def test_is_clean(repo: Path) -> None:
    assert await git.is_clean(repo)
    (repo / "new.txt").write_text("x")
    assert not await git.is_clean(repo)


async def test_unpushed_branches_lists_local_commits_outside_the_remotes(repo: Path, tmp_path: Path) -> None:
    subprocess.run(["git", "init", "-q", "--bare", str(tmp_path / REMOTE)], check=True)
    run_git(repo, "push", "--quiet", "--set-upstream", "origin", "main")
    assert await git.unpushed_branches(repo) == []

    # A branch without upstream: its commit is not in any remote-tracking ref.
    run_git(repo, "checkout", "--quiet", "-b", "local-only")
    (repo / "a.txt").write_text("a")
    run_git(repo, "add", "a.txt")
    run_git(repo, "commit", "--quiet", "-m", "a")
    assert await git.unpushed_branches(repo) == ["local-only"]

    run_git(repo, "push", "--quiet", "--set-upstream", "origin", "local-only")
    assert await git.unpushed_branches(repo) == []

    # A branch ahead of its upstream is unpushed too.
    (repo / "a.txt").write_text("b")
    run_git(repo, "commit", "--quiet", "-am", "b")
    assert await git.unpushed_branches(repo) == ["local-only"]


async def test_stash_count(repo: Path) -> None:
    assert await git.stash_count(repo) == 0
    (repo / "wip.txt").write_text("x")
    run_git(repo, "stash", "push", "--quiet", "--include-untracked", "-m", "wip")
    assert await git.stash_count(repo) == 1
    run_git(repo, "stash", "drop", "--quiet")
    assert await git.stash_count(repo) == 0


async def test_worktree_add_existing_and_new_branch(repo: Path, tmp_path: Path) -> None:
    run_git(repo, "branch", "feature")
    existing = tmp_path / "wt" / "existing"
    await git.worktree_add(repo, existing, "feature")
    assert await git.current_branch(existing) == "feature"

    created = tmp_path / "wt" / "created"
    await git.worktree_add(repo, created, "card-1", new_branch=True, start="main")
    assert await git.current_branch(created) == "card-1"
    assert await git.branch_exists(repo, "refs/heads/card-1")
    # The user's clone stays on its branch.
    assert await git.current_branch(repo) == "main"


async def test_worktree_add_branch_checked_out_in_the_clone(repo: Path, tmp_path: Path) -> None:
    with pytest.raises(git.GitError) as info:
        await git.worktree_add(repo, tmp_path / "wt", "main")
    where = git.checked_out_at(info.value.output)
    assert where is not None and where.resolve() == repo.resolve()

    # Detaching the clone frees the branch for the worktree (FR-007).
    await git.detach(repo)
    await git.worktree_add(repo, tmp_path / "wt", "main")
    assert await git.current_branch(tmp_path / "wt") == "main"


async def test_worktree_add_new_branch_requires_start(repo: Path, tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        await git.worktree_add(repo, tmp_path / "wt", "x", new_branch=True)


async def test_worktree_remove_and_prune(repo: Path, tmp_path: Path) -> None:
    removed = tmp_path / "removed"
    await git.worktree_add(repo, removed, "a", new_branch=True, start="HEAD")
    (removed / "dirty.txt").write_text("pending")
    await git.worktree_remove(repo, removed)  # --force: pending files don't block it
    assert not removed.exists()

    gone = tmp_path / "gone"
    await git.worktree_add(repo, gone, "b", new_branch=True, start="HEAD")
    shutil.rmtree(gone)
    assert str(gone.name) in run_git(repo, "worktree", "list")
    await git.worktree_prune(repo)
    assert str(gone.name) not in run_git(repo, "worktree", "list")
    # Once pruned, its branch can be checked out again.
    await git.worktree_add(repo, tmp_path / "again", "b")


@pytest.mark.parametrize(
    ("stderr", "expected"),
    [
        ("fatal: 'card' is already checked out at '/home/u/repo'", Path("/home/u/repo")),
        ("fatal: 'card' is already used by worktree at '/tmp/wt dir'", Path("/tmp/wt dir")),
        ("fatal: invalid reference: card", None),
        ("", None),
    ],
)
def test_checked_out_at(stderr: str, expected: Path | None) -> None:
    assert git.checked_out_at(stderr) == expected


async def test_remote_url_is_the_configured_one(repo: Path, tmp_path: Path) -> None:
    assert await git.remote_url(repo, "upstream") is None
    run_git(repo, "remote", "set-url", "origin", "git@github.com:acme/demo.git")
    # An `insteadOf` rewrite changes where git fetches, not the origin the project is recognized by.
    run_git(repo, "config", f"url.{tmp_path / 'mirror.git'}.insteadOf", "git@github.com:acme/demo.git")
    assert await git.remote_url(repo) == "git@github.com:acme/demo.git"


def _commit(repo: Path, files: dict[str, str], message: str) -> None:
    for name, text in files.items():
        target = repo / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text)
    run_git(repo, "add", "-A", "-f")
    run_git(repo, "commit", "-q", "-m", message)


def test_parse_name_status_maps_changes_and_drops_unsafe_paths() -> None:
    raw = "\0".join(
        ["A", "a.py", "M", "b.py", "T", "t.py", "D", "gone.py", "R100", "old.py", "new.py", "C90", "src.py", "copy.py"]
        + ["A", ".agentic-tmp/out.txt", "A", "../escape.py", "A", "/abs.py", "R90", "../x", "moved.py", ""]
    )
    assert git.parse_name_status(raw) == [
        {"path": "a.py", "change": "created"},
        {"path": "b.py", "change": "modified"},
        {"path": "t.py", "change": "modified"},
        {"path": "gone.py", "change": "deleted"},
        {"path": "new.py", "change": "renamed", "previous_path": "old.py"},
        {"path": "copy.py", "change": "created"},
        {"path": "moved.py", "change": "created"},
    ]


async def test_changed_files_and_commits_cover_only_what_was_committed(repo: Path) -> None:
    _commit(repo, {"keep.txt": "k\n", "gone.txt": "g\n", "old name.txt": "same content here\n" * 5}, "base")
    run_git(repo, "branch", "-M", "main")
    run_git(repo, "checkout", "-q", "-b", "feature")
    _commit(repo, {"keep.txt": "k2\n", "new.txt": "n\n", ".agentic-tmp/log.txt": "x"}, "one")
    run_git(repo, "rm", "-q", "gone.txt")
    run_git(repo, "mv", "old name.txt", "renamed.txt")
    run_git(repo, "commit", "-q", "-m", "two")
    (repo / "dirty.txt").write_text("uncommitted")
    (repo / ".agentic-tmp").mkdir(exist_ok=True)

    base = await git.merge_base(repo, "main")
    assert base == run_git(repo, "rev-parse", "main").strip()
    files = await git.changed_files(repo, base)
    assert sorted(files, key=lambda f: f["path"]) == [
        {"path": "gone.txt", "change": "deleted"},
        {"path": "keep.txt", "change": "modified"},
        {"path": "new.txt", "change": "created"},
        {"path": "renamed.txt", "change": "renamed", "previous_path": "old name.txt"},
    ]
    shas = await git.commits_since(repo, base)
    assert shas == run_git(repo, "rev-list", "--reverse", "main..HEAD").split()
    assert len(shas) == 2 and all(len(sha) == 40 for sha in shas)


async def test_tracked_files_are_exact_files_without_folders_or_untracked(repo: Path) -> None:
    _commit(repo, {"src/a.py": "a", "src/deep/b.py": "b", "with space.txt": "s", "ação.txt": "ç"}, "files")
    (repo / "loose.txt").write_text("not added")
    tracked = await git.tracked_files(repo)
    assert {"src/a.py", "src/deep/b.py", "with space.txt", "ação.txt"} <= tracked
    assert "src" not in tracked and "src/deep" not in tracked
    assert "loose.txt" not in tracked and "SRC/A.PY" not in tracked
    run_git(repo, "rm", "-q", "src/a.py")
    assert "src/a.py" not in await git.tracked_files(repo)


async def test_tracked_files_leave_out_submodules_and_fail_outside_a_repo(repo: Path, tmp_path: Path) -> None:
    sha = run_git(repo, "rev-parse", "HEAD").strip()
    run_git(repo, "update-index", "--add", "--cacheinfo", f"160000,{sha},vendor/lib")
    assert "vendor/lib" not in await git.tracked_files(repo)
    plain = tmp_path / "plain"
    plain.mkdir()
    with pytest.raises(git.GitError):
        await git.tracked_files(plain)


async def test_nothing_committed_means_no_files_and_no_commits(repo: Path) -> None:
    base = await git.merge_base(repo, "main")
    assert await git.changed_files(repo, base) == []
    assert await git.commits_since(repo, base) == []


async def test_merge_base_prefers_origin_and_fails_without_the_base(repo: Path, tmp_path: Path) -> None:
    with pytest.raises(git.GitError):
        await git.merge_base(repo, "nope")
    subprocess.run(["git", "init", "-q", "--bare", str(tmp_path / REMOTE)], check=True)
    run_git(repo, "push", "--quiet", "origin", "main")
    run_git(repo, "fetch", "--quiet", "origin")
    first = run_git(repo, "rev-parse", "HEAD").strip()
    _commit(repo, {"a.txt": "a"}, "local only")  # local main moves ahead of origin/main
    assert await git.merge_base(repo, "main") == first


async def test_fetch_base_is_best_effort(repo: Path, tmp_path: Path) -> None:
    assert not await git.fetch_base(repo, "main")  # the remote does not exist yet
    subprocess.run(["git", "init", "-q", "--bare", str(tmp_path / REMOTE)], check=True)
    run_git(repo, "push", "--quiet", "origin", "main")
    assert await git.fetch_base(repo, "main")
