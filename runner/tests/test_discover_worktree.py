import subprocess
from pathlib import Path

import pytest

from agentic_runner.discover_worktree import (
    DiscoverWorktree,
    PlanningWorkspace,
    WorkspaceError,
    WorkspaceRepository,
    discover_workspace_path,
    epic_workspace_path,
    valid_folder,
)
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


# ---------- planning workspace (epic 1e9a218d, D4) ----------

OTHER_REPOSITORY_ID = "0f1e2d3c-4b5a-4968-8776-655443322110"


def second_clone(tmp_path: Path, origin: Path, name: str, content: str) -> tuple[Path, Path]:
    """Another repository: its own origin (one more commit than `origin`) and its clone."""
    other_origin = tmp_path / f"{name}-origin"
    subprocess.run(["git", "clone", "-q", str(origin), str(other_origin)], check=True)
    git(other_origin, "config", "user.email", "t@example.com")
    git(other_origin, "config", "user.name", "Test")
    commit(other_origin, content)
    other_clone = tmp_path / name
    subprocess.run(["git", "clone", "-q", str(other_origin), str(other_clone)], check=True)
    return other_origin, other_clone


def member(clone: Path, folder: str, repository_id: str = PROJECT_ID, ref: str = "main") -> WorkspaceRepository:
    return WorkspaceRepository(
        repository_id=repository_id,
        repo_url=f"https://github.com/acme/{folder}",
        ref=ref,
        label=f"acme/{folder}",
        folder=folder,
        origin=clone,
    )


def workspace(tmp_path: Path, legacy: list[Path] | None = None) -> PlanningWorkspace:
    return PlanningWorkspace(discover_workspace_path(tmp_path / "data", PROJECT_ID), legacy or [])


async def mount(ws: PlanningWorkspace, repos: list[WorkspaceRepository], logs: Logs | None = None) -> None:
    async with ws.turn(repos):
        await ws.prepare(repos, logs or Logs())


def registered(clone: Path) -> list[str]:
    return [line.split()[0] for line in git(clone, "worktree", "list").splitlines()[1:]]


def test_workspace_paths_are_per_project_and_canonical(tmp_path: Path) -> None:
    data = tmp_path / "data"
    assert discover_workspace_path(data, PROJECT_ID.upper()) == data / "workspaces" / PROJECT_ID / "discover"
    epic = "6a5b4c3d-2e1f-4a0b-9c8d-7e6f5a4b3c2d"
    assert epic_workspace_path(data, PROJECT_ID, epic.upper()) == data / "workspaces" / PROJECT_ID / "epics" / epic
    with pytest.raises(ValueError):
        discover_workspace_path(data, "proj-1")


@pytest.mark.parametrize(
    ("folder", "valid"),
    [("api", True), ("acme-web.v2", True), ("..", False), (".git", False), ("a/b", False), ("", False), ("-x", False)],
)
def test_only_plain_child_folders_are_valid(folder: str, valid: bool) -> None:
    assert valid_folder(folder) is valid


async def test_one_detached_worktree_per_repository_in_a_plain_common_folder(
    tmp_path: Path, origin: Path, clone: Path
) -> None:
    other_origin, other_clone = second_clone(tmp_path, origin, "web", "web\n")
    ws = workspace(tmp_path)
    await mount(ws, [member(clone, "api"), member(other_clone, "web", OTHER_REPOSITORY_ID)])

    assert sorted(p.name for p in ws.path.iterdir()) == ["api", "web"]
    # The common folder is not a git repository: only its children are.
    assert not (ws.path / ".git").exists()
    assert (ws.path / "api" / "README.md").read_text() == "v1\n"
    assert (ws.path / "web" / "README.md").read_text() == "web\n"
    assert head(ws.path / "api") == head(origin) and head(ws.path / "web") == head(other_origin)
    for child in ("api", "web"):
        assert git(ws.path / child, "branch", "--show-current").strip() == ""  # detached
    # The developer's checkouts are untouched.
    assert git(clone, "branch", "--show-current").strip() == "main"
    assert ws.folders() == {"api", "web"}


async def test_a_single_repository_project_uses_the_same_layout(tmp_path: Path, origin: Path, clone: Path) -> None:
    ws = workspace(tmp_path)
    await mount(ws, [member(clone, "repo")])
    assert [p.name for p in ws.path.iterdir()] == ["repo"]
    assert head(ws.path / "repo") == head(origin)


async def test_a_free_workspace_is_refreshed_and_a_busy_one_is_not(tmp_path: Path, origin: Path, clone: Path) -> None:
    ws = workspace(tmp_path)
    repos = [member(clone, "api")]
    await mount(ws, repos)
    old = head(ws.path / "api")
    new = commit(origin, "v2\n")
    async with ws.turn(repos):
        # Another turn is reading the workspace: this one reads the current version.
        logs = Logs()
        await mount(ws, repos, logs)
        assert head(ws.path / "api") == old
        assert "em uso" in logs.text()
    await mount(ws, repos)
    assert head(ws.path / "api") == new


async def test_a_new_repository_is_added_even_while_another_turn_reads(
    tmp_path: Path, origin: Path, clone: Path
) -> None:
    _, other_clone = second_clone(tmp_path, origin, "web", "web\n")
    ws = workspace(tmp_path)
    await mount(ws, [member(clone, "api")])
    repos = [member(clone, "api"), member(other_clone, "web", OTHER_REPOSITORY_ID)]
    async with ws.turn([member(clone, "api")]):
        await mount(ws, repos)
    assert (ws.path / "web" / "README.md").read_text() == "web\n"


async def test_a_repository_that_left_the_project_loses_its_worktree(
    tmp_path: Path, origin: Path, clone: Path
) -> None:
    _, other_clone = second_clone(tmp_path, origin, "web", "web\n")
    ws = workspace(tmp_path)
    both = [member(clone, "api"), member(other_clone, "web", OTHER_REPOSITORY_ID)]
    await mount(ws, both)
    # Not while another turn reads it ...
    async with ws.turn(both):
        await mount(ws, [member(clone, "api")])
        assert (ws.path / "web").exists()
    # ... but on the next free mount, unregistered from its clone too.
    await mount(ws, [member(clone, "api")])
    assert [p.name for p in ws.path.iterdir()] == ["api"]
    assert registered(other_clone) == []
    assert ws.folders() == {"api"}


async def test_a_folder_now_naming_another_repository_is_checked_out_again(
    tmp_path: Path, origin: Path, clone: Path
) -> None:
    _, other_clone = second_clone(tmp_path, origin, "web", "web\n")
    ws = workspace(tmp_path)
    await mount(ws, [member(clone, "app")])
    await mount(ws, [member(other_clone, "app", OTHER_REPOSITORY_ID)])
    assert (ws.path / "app" / "README.md").read_text() == "web\n"
    assert registered(clone) == []


async def test_workspace_fetch_failure_only_warns(tmp_path: Path, origin: Path, clone: Path) -> None:
    ws = workspace(tmp_path)
    await mount(ws, [member(clone, "api")])
    old = head(ws.path / "api")
    git(clone, "remote", "set-url", "origin", str(tmp_path / "missing"))
    logs = Logs()
    await mount(ws, [member(clone, "api")], logs)
    assert head(ws.path / "api") == old
    assert "fetch" in logs.text() and "acme/api" in logs.text()


async def test_an_unknown_base_branch_names_the_repository(tmp_path: Path, clone: Path) -> None:
    ws = workspace(tmp_path)
    with pytest.raises(WorkspaceError, match="acme/api.*nope"):
        await mount(ws, [member(clone, "api", ref="nope")])


async def test_the_first_mount_removes_the_legacy_discover_worktree(tmp_path: Path, clone: Path) -> None:
    legacy = DiscoverWorktree(tmp_path / "data", clone, PROJECT_ID)
    await legacy.prepare("main", Logs())
    assert len(registered(clone)) == 1
    ws = workspace(tmp_path, legacy=[legacy.path])
    logs = Logs()
    await mount(ws, [member(clone, "api")], logs)
    assert not legacy.path.exists()
    assert len(registered(clone)) == 1 and registered(clone)[0].endswith("/discover/api")
    assert "legada" in logs.text()


async def test_a_turn_claims_its_clones_until_it_ends(tmp_path: Path, origin: Path, clone: Path) -> None:
    _, other_clone = second_clone(tmp_path, origin, "web", "web\n")
    ws = workspace(tmp_path)
    repos = [member(clone, "api"), member(other_clone, "web", OTHER_REPOSITORY_ID)]
    assert not ws.uses_clone(clone) and not ws.uses_repository(PROJECT_ID)
    async with ws.turn(repos):
        assert ws.uses_clone(clone) and ws.uses_clone(other_clone)
        assert ws.uses_repository(OTHER_REPOSITORY_ID)
        assert not ws.uses_clone(tmp_path / "elsewhere")
        await ws.prepare(repos, Logs())
    assert not ws.uses_clone(clone) and ws.active == 0
    assert ws.worktrees_of(other_clone) == [ws.path / "web"]
    ws.forget_repository(OTHER_REPOSITORY_ID)
    assert ws.worktrees_of(other_clone) == []
