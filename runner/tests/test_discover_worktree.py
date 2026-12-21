import subprocess
from pathlib import Path

import pytest

from agentic_runner.discover_worktree import DiscoverWorktree
from tests.conftest import OTHER_PROJECT_ID, PROJECT_ID, git


class Logs:
    def __init__(self) -> None:
        self.lines: list[tuple[str, str]] = []

    async def __call__(self, stream: str, chunk: str) -> None:
        self.lines.append((stream, chunk))

    def text(self) -> str:
        return "".join(chunk for _, chunk in self.lines)


@pytest.fixture
def origin(tmp_path: Path) -> Path:
    path = tmp_path / "origin"
    path.mkdir()
    for cmd in (
        ["git", "init", "-q", "-b", "main"],
        ["git", "config", "user.email", "t@example.com"],
        ["git", "config", "user.name", "Test"],
    ):
        subprocess.run(cmd, cwd=path, check=True)
    (path / "README.md").write_text("v1\n")
    git(path, "add", "README.md")
    git(path, "commit", "-q", "-m", "v1")
    return path


@pytest.fixture
def clone(tmp_path: Path, origin: Path) -> Path:
    path = tmp_path / "clone"
    subprocess.run(["git", "clone", "-q", str(origin), str(path)], check=True)
    return path


def commit(origin: Path, content: str) -> str:
    (origin / "README.md").write_text(content)
    git(origin, "commit", "-q", "-am", content.strip())
    return git(origin, "rev-parse", "HEAD").strip()


def head(path: Path) -> str:
    return git(path, "rev-parse", "HEAD").strip()


async def test_creates_detached_worktree_from_origin(tmp_path: Path, origin: Path, clone: Path) -> None:
    wt = DiscoverWorktree(tmp_path / "data", clone, PROJECT_ID)
    assert wt.path == tmp_path / "data" / "worktrees" / PROJECT_ID / "discover"
    await wt.prepare("main", Logs())
    assert (wt.path / "README.md").read_text() == "v1\n"
    assert head(wt.path) == head(origin)
    assert git(wt.path, "branch", "--show-current").strip() == ""  # detached
    # The developer's checkout is untouched.
    assert git(clone, "branch", "--show-current").strip() == "main"


def test_an_alias_names_the_canonical_discover_worktree(tmp_path: Path, clone: Path) -> None:
    """R1: the constructor canonicalizes the id, so an alias in another case reuses the same worktree."""
    wt = DiscoverWorktree(tmp_path / "data", clone, PROJECT_ID.upper())
    assert wt.path == tmp_path / "data" / "worktrees" / PROJECT_ID / "discover"


def test_a_non_uuid_project_id_is_refused(tmp_path: Path, clone: Path) -> None:
    with pytest.raises(ValueError, match="repository_id inválido"):
        DiscoverWorktree(tmp_path / "data", clone, "proj-1")


async def test_new_origin_commit_appears_after_prepare(tmp_path: Path, origin: Path, clone: Path) -> None:
    wt = DiscoverWorktree(tmp_path / "data", clone, PROJECT_ID)
    await wt.prepare("main", Logs())
    new = commit(origin, "v2\n")
    await wt.prepare("main", Logs())
    assert head(wt.path) == new
    assert (wt.path / "README.md").read_text() == "v2\n"


async def test_prepare_does_not_refresh_while_a_turn_is_active(tmp_path: Path, origin: Path, clone: Path) -> None:
    wt = DiscoverWorktree(tmp_path / "data", clone, PROJECT_ID)
    await wt.prepare("main", Logs())
    old = head(wt.path)
    commit(origin, "v2\n")
    async with wt.turn():
        assert wt.active == 1
        await wt.prepare("main", Logs())
        assert head(wt.path) == old
    assert wt.active == 0


async def test_fetch_failure_only_warns(tmp_path: Path, origin: Path, clone: Path) -> None:
    wt = DiscoverWorktree(tmp_path / "data", clone, PROJECT_ID)
    await wt.prepare("main", Logs())
    old = head(wt.path)
    git(clone, "remote", "set-url", "origin", str(tmp_path / "missing"))
    logs = Logs()
    await wt.prepare("main", logs)
    assert head(wt.path) == old
    assert any(stream == "system" for stream, _ in logs.lines)
    assert "fetch" in logs.text().lower()


async def test_path_is_stable_across_calls(tmp_path: Path, clone: Path) -> None:
    first = DiscoverWorktree(tmp_path / "data", clone, PROJECT_ID)
    await first.prepare("main", Logs())
    await first.prepare("main", Logs())
    second = DiscoverWorktree(tmp_path / "data", clone, PROJECT_ID)
    await second.prepare("main", Logs())
    assert first.path == second.path
    assert len([line for line in git(clone, "worktree", "list").splitlines() if "discover" in line]) == 1


async def test_unknown_base_branch_fails_readably(tmp_path: Path, clone: Path) -> None:
    from agentic_runner.discover_worktree import DiscoverWorktreeError

    wt = DiscoverWorktree(tmp_path / "data", clone, PROJECT_ID)
    with pytest.raises(DiscoverWorktreeError, match="nope"):
        await wt.prepare("nope", Logs())


async def test_each_project_reads_its_own_clone(tmp_path: Path, origin: Path, clone: Path) -> None:
    """Protocol v8: one discover worktree per project, created from that project's clone."""
    other_origin = tmp_path / "other-origin"
    subprocess.run(["git", "clone", "-q", str(origin), str(other_origin)], check=True)
    git(other_origin, "config", "user.email", "t@example.com")
    git(other_origin, "config", "user.name", "Test")
    commit(other_origin, "other\n")
    other_clone = tmp_path / "other-clone"
    subprocess.run(["git", "clone", "-q", str(other_origin), str(other_clone)], check=True)
    first = DiscoverWorktree(tmp_path / "data", clone, PROJECT_ID)
    second = DiscoverWorktree(tmp_path / "data", other_clone, OTHER_PROJECT_ID)
    await first.prepare("main", Logs())
    await second.prepare("main", Logs())
    assert (first.path / "README.md").read_text() == "v1\n"
    assert (second.path / "README.md").read_text() == "other\n"
    assert first.origin == clone and second.origin == other_clone
