"""Safe deletion of a project's clone and worktrees (protocol v11, epic 2866c246, D4)."""

import asyncio
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from agentic_runner.cloner import Cloner
from agentic_runner.deleter import (
    BLOCKED_ACTIVE_JOBS,
    BLOCKED_GIT_PENDING,
    DELETED,
    ERROR,
    NOT_FOUND,
    CloneDeleter,
)
from agentic_runner.discover_worktree import WorkspaceRepository
from agentic_runner.executor import Executor
from agentic_runner.tools import git as git_tool
from tests.conftest import OTHER_PROJECT_ID, REMOTE, REPO_URL, Recorder, card_job
from tests.conftest import git as run_git

REQUEST_ID = "req-1"
# CLONE_DELETE carries project_id as a UUID, canonicalized by the deleter before any comparison or path.
PROJECT_UUID = "d3f4e5a6-7b8c-4d9e-a0b1-c2d3e4f5a6b7"


def push_main(repo: Path, tmp_path: Path) -> None:
    """A bare remote the fixture's origin resolves to, with `main` already on it: a clean clone."""
    subprocess.run(["git", "init", "-q", "--bare", str(tmp_path / REMOTE)], check=True)
    run_git(repo, "push", "--quiet", "--set-upstream", "origin", "main")


def delete_msg(**extra: Any) -> dict[str, Any]:
    return {
        "type": "CLONE_DELETE",
        "request_id": REQUEST_ID,
        "project_id": PROJECT_UUID,
        "repo_url": REPO_URL,
        "force": False,
        **extra,
    }


def make_deleter(
    repo: Path,
    tmp_path: Path,
    *,
    is_cloning: Callable[[str], bool] | None = None,
    sizes: Any = None,
) -> tuple[CloneDeleter, Executor]:
    data = tmp_path / "data"
    executor = Executor(repo.parent, Recorder(), data_dir=data)
    locks: dict[Path, asyncio.Lock] = {}

    def lock_for(path: Path) -> asyncio.Lock:
        return locks.setdefault(path, asyncio.Lock())

    deleter = CloneDeleter(
        repo.parent,
        data,
        executor,
        is_cloning or (lambda _project_id: False),
        lock_for,
        sizes=sizes,
    )
    return deleter, executor


def workspace_repository(clone: Path, repository_id: str, folder: str = "repo") -> WorkspaceRepository:
    """A repository of a discover turn's planning workspace (D4), read from `clone`."""
    return WorkspaceRepository(
        repository_id=repository_id, repo_url=REPO_URL, ref="main", label="acme/repo", folder=folder, origin=clone
    )


async def wait_for(predicate: Callable[[], object], timeout: float = 10.0) -> None:
    for _ in range(int(timeout / 0.05)):
        if predicate():
            return
        await asyncio.sleep(0.05)
    raise AssertionError("timed out")


async def add_worktrees(repo: Path, tmp_path: Path) -> Path:
    """The project's cards, epics and discover worktrees, as a job would leave them on disk."""
    data = tmp_path / "data"
    root = data / "worktrees" / PROJECT_UUID
    (root / "cards").mkdir(parents=True)
    (root / "epics").mkdir(parents=True)
    await git_tool.worktree_add(repo, root / "cards" / "task-1", "card-1", new_branch=True, start="main")
    await git_tool.worktree_add(repo, root / "epics" / "e-1", "epic-1", new_branch=True, start="main")
    subprocess.run(["git", "worktree", "add", "--detach", str(root / "discover"), "main"], cwd=repo, check=True)
    return root


async def test_clean_clone_and_every_worktree_are_removed(repo: Path, tmp_path: Path) -> None:
    push_main(repo, tmp_path)
    root = await add_worktrees(repo, tmp_path)
    bystander = repo.parent / "other-project"
    bystander.mkdir()
    (bystander / "keep.txt").write_text("keep")
    deleter, _ = make_deleter(repo, tmp_path)

    result = await deleter.delete(delete_msg())

    assert result["type"] == "CLONE_DELETE_RESULT"
    assert (result["request_id"], result["project_id"], result["status"]) == (REQUEST_ID, PROJECT_UUID, DELETED)
    assert not repo.exists()
    assert not root.exists()
    # Nothing outside the clone and the project's worktrees is touched.
    assert (bystander / "keep.txt").read_text() == "keep"


async def test_second_deletion_reports_not_found(repo: Path, tmp_path: Path) -> None:
    push_main(repo, tmp_path)
    deleter, _ = make_deleter(repo, tmp_path)
    assert (await deleter.delete(delete_msg()))["status"] == DELETED
    second = await deleter.delete(delete_msg())
    assert second["status"] == NOT_FOUND and not repo.exists()


async def test_active_job_blocks_even_with_force_and_is_listed(repo: Path, tmp_path: Path) -> None:
    push_main(repo, tmp_path)
    deleter, executor = make_deleter(repo, tmp_path)
    executor.submit(card_job([{"name": "A", "command": "sleep 5"}], project_id=PROJECT_UUID))
    await wait_for(lambda: executor.active_jobs_of(PROJECT_UUID))

    result = await deleter.delete(delete_msg(force=True))

    assert result["status"] == BLOCKED_ACTIVE_JOBS
    assert result["active_jobs"] == [{"job_id": "job-1", "kind": "card", "label": "card Setup (coluna doing)"}]
    assert repo.exists()
    executor.cancel("job-1")
    await executor.shutdown(cancel=False)


async def test_uppercase_project_id_cannot_bypass_an_active_job(repo: Path, tmp_path: Path) -> None:
    """An uppercase alias reaches the same folder on a case-insensitive filesystem; canonicalize it first."""
    deleter, executor = make_deleter(repo, tmp_path)
    executor.submit(card_job([{"name": "A", "command": "sleep 5"}], project_id=PROJECT_UUID))
    await wait_for(lambda: executor.active_jobs_of(PROJECT_UUID))

    result = await deleter.delete(delete_msg(project_id=PROJECT_UUID.upper(), force=True))

    assert result["status"] == BLOCKED_ACTIVE_JOBS
    assert result["repository_id"] == PROJECT_UUID
    assert repo.exists()
    executor.cancel("job-1")
    await executor.shutdown(cancel=False)


async def test_uppercase_job_cannot_bypass_a_canonical_delete(repo: Path, tmp_path: Path) -> None:
    """The inverse direction: the job submitted with an alias, the deletion with the canonical id."""
    deleter, executor = make_deleter(repo, tmp_path)
    executor.submit(card_job([{"name": "A", "command": "sleep 5"}], project_id=PROJECT_UUID.upper()))
    await wait_for(lambda: executor.active_jobs_of(PROJECT_UUID))

    result = await deleter.delete(delete_msg(force=True))

    assert result["status"] == BLOCKED_ACTIVE_JOBS
    assert result["active_jobs"] == [{"job_id": "job-1", "kind": "card", "label": "card Setup (coluna doing)"}]
    assert result["project_id"] == PROJECT_UUID
    assert repo.exists()
    executor.cancel("job-1")
    await executor.shutdown(cancel=False)


async def test_job_of_another_project_using_the_same_clone_blocks_even_with_force(
    repo: Path, tmp_path: Path
) -> None:
    """Issue #177: an idle `project_id` plus the `repo_url` of an active project does not bypass the block.

    `<root>/<repo>` is not unique per project: the deletion must consult the jobs using that folder, not only
    the jobs of the project named in the message."""
    push_main(repo, tmp_path)
    deleter, executor = make_deleter(repo, tmp_path)
    executor.submit(card_job([{"name": "A", "command": "sleep 5"}], project_id=OTHER_PROJECT_ID))
    await wait_for(lambda: executor.active_jobs_of(OTHER_PROJECT_ID))
    assert executor.active_jobs_of(PROJECT_UUID) == []

    result = await deleter.delete(delete_msg(force=True))

    assert result["status"] == BLOCKED_ACTIVE_JOBS
    assert result["active_jobs"] == [{"job_id": "job-1", "kind": "card", "label": "card Setup (coluna doing)"}]
    assert repo.exists()
    executor.cancel("job-1")
    await executor.shutdown(cancel=False)


async def test_clone_in_flight_of_another_project_using_the_same_clone_blocks(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The in-flight clone is found by its destination folder, even when it names another project."""
    data = tmp_path / "data"
    executor = Executor(repo.parent, Recorder(), data_dir=data)
    cloner = Cloner(repo.parent, Recorder())
    gate = asyncio.Event()

    async def hold(_request_id: str, _project_id: str, _repo_url: str) -> None:
        await gate.wait()

    monkeypatch.setattr(cloner, "_run", hold)
    deleter = CloneDeleter(
        repo.parent, data, executor, cloner.is_active, cloner.destination_lock, cloner.is_active_at
    )
    assert cloner.submit(
        {"type": "CLONE_REQUEST", "request_id": REQUEST_ID, "project_id": OTHER_PROJECT_ID, "repo_url": REPO_URL}
    ) is not None
    await wait_for(lambda: cloner.is_active_at(repo))
    try:
        result = await deleter.delete(delete_msg(force=True))
        assert result["status"] == BLOCKED_ACTIVE_JOBS and result["active_jobs"] == []
        assert repo.exists()
    finally:
        gate.set()
        await cloner.shutdown()


async def test_discover_turn_of_another_project_using_the_same_clone_blocks(
    repo: Path, tmp_path: Path
) -> None:
    """A discover turn reading a worktree of the same clone blocks the deletion too (D5)."""
    deleter, executor = make_deleter(repo, tmp_path)
    workspace = executor._workspace_of(OTHER_PROJECT_ID)

    async with workspace.turn([workspace_repository(repo, OTHER_PROJECT_ID)]):
        result = await deleter.delete(delete_msg(force=True))

    assert result["status"] == BLOCKED_ACTIVE_JOBS and result["active_jobs"] == []
    assert "deste clone" in result["message"]
    assert repo.exists()


async def test_discover_turn_of_another_project_in_a_renamed_clone_blocks(
    repo: Path, tmp_path: Path
) -> None:
    """The clone may be a folder renamed outside the platform: the turn sees the real folder (#256)."""
    renamed = repo.with_name("design-system")
    repo.rename(renamed)
    deleter, executor = make_deleter(renamed, tmp_path)
    workspace = executor._workspace_of(OTHER_PROJECT_ID)

    async with workspace.turn([workspace_repository(renamed, OTHER_PROJECT_ID)]):
        result = await deleter.delete(delete_msg(force=True))

    assert result["status"] == BLOCKED_ACTIVE_JOBS and result["active_jobs"] == []
    assert "deste clone" in result["message"]
    assert renamed.exists()


async def test_job_of_another_project_before_resolving_the_clone_blocks_a_renamed_delete(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A job still dispatched under `<root>/<repo>` must block the deletion of the renamed clone too (#256)."""
    renamed = repo.with_name("design-system")
    repo.rename(renamed)
    deleter, executor = make_deleter(renamed, tmp_path)
    gate = asyncio.Event()
    resolve = executor.resolve_clone

    async def hold(job: dict[str, Any]) -> Path:
        await gate.wait()
        return await resolve(job)

    monkeypatch.setattr(executor, "resolve_clone", hold)
    executor.submit(card_job([{"name": "A", "command": "sleep 5"}], project_id=OTHER_PROJECT_ID))
    await wait_for(lambda: executor.active_jobs_of(OTHER_PROJECT_ID))
    try:
        result = await deleter.delete(delete_msg(force=True))
        assert result["status"] == BLOCKED_ACTIVE_JOBS
        assert renamed.exists()
    finally:
        gate.set()
        executor.cancel("job-1")
        await executor.shutdown(cancel=False)


async def test_a_renamed_clone_is_deleted_when_the_default_folder_is_absent(
    repo: Path, tmp_path: Path
) -> None:
    """`<root>/<repo>` is absent but the origin identifies a renamed copy: that copy is the project's clone."""
    renamed = repo.with_name("design-system")
    repo.rename(renamed)
    push_main(renamed, tmp_path)
    deleter, _ = make_deleter(renamed, tmp_path)

    result = await deleter.delete(delete_msg())

    assert result["status"] == DELETED
    assert not renamed.exists()


async def test_case_variant_repo_url_of_another_project_using_the_same_clone_blocks(
    repo: Path, tmp_path: Path
) -> None:
    """Issue #177 on a case-insensitive filesystem: `<root>/Repo` and `<root>/repo` are one clone.

    The job of another project uses `.../repo`; the deletion names the same clone as `.../REPO`, so the
    active-job check by path must still see it."""
    upper = repo.with_name(repo.name.upper())
    if not upper.exists():
        pytest.skip("a case-insensitive filesystem is required")
    deleter, executor = make_deleter(repo, tmp_path)
    executor.submit(card_job([{"name": "A", "command": "sleep 5"}], project_id=OTHER_PROJECT_ID))
    await wait_for(lambda: executor.active_jobs_of(OTHER_PROJECT_ID))

    result = await deleter.delete(
        delete_msg(repo_url=f"https://github.com/acme/{repo.name.upper()}", force=True)
    )

    assert result["status"] == BLOCKED_ACTIVE_JOBS
    assert result["active_jobs"] == [{"job_id": "job-1", "kind": "card", "label": "card Setup (coluna doing)"}]
    assert repo.exists()
    executor.cancel("job-1")
    await executor.shutdown(cancel=False)


async def test_uppercase_clone_in_flight_cannot_bypass_a_canonical_delete(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    data = tmp_path / "data"
    executor = Executor(repo.parent, Recorder(), data_dir=data)
    cloner = Cloner(repo.parent, Recorder())
    gate = asyncio.Event()

    async def hold(_request_id: str, _project_id: str, _repo_url: str) -> None:
        await gate.wait()

    monkeypatch.setattr(cloner, "_run", hold)
    deleter = CloneDeleter(repo.parent, data, executor, cloner.is_active, cloner.destination_lock)
    task = cloner.submit(
        {"type": "CLONE_REQUEST", "request_id": REQUEST_ID, "project_id": PROJECT_UUID.upper(),
         "repo_url": REPO_URL}
    )
    assert task is not None
    try:
        result = await deleter.delete(delete_msg(force=True))
        assert result["status"] == BLOCKED_ACTIVE_JOBS and result["active_jobs"] == []
        assert repo.exists()
    finally:
        gate.set()
        await cloner.shutdown()


async def test_a_non_uuid_project_id_is_refused(repo: Path, tmp_path: Path) -> None:
    deleter, _ = make_deleter(repo, tmp_path)
    result = await deleter.delete(delete_msg(project_id="proj-1", force=True))
    assert result["status"] == ERROR and "repository_id inválido" in result["message"]
    assert repo.exists()


async def test_clone_in_flight_and_discover_turn_block_the_deletion(repo: Path, tmp_path: Path) -> None:
    push_main(repo, tmp_path)
    deleter, executor = make_deleter(repo, tmp_path, is_cloning=lambda project_id: project_id == PROJECT_UUID)
    cloning = await deleter.delete(delete_msg(force=True))
    assert cloning["status"] == BLOCKED_ACTIVE_JOBS and cloning["active_jobs"] == []
    assert repo.exists()

    deleter, executor = make_deleter(repo, tmp_path)
    async with executor._workspace_of(PROJECT_UUID).turn([workspace_repository(repo, PROJECT_UUID)]):
        discover = await deleter.delete(delete_msg(force=True))
    assert discover["status"] == BLOCKED_ACTIVE_JOBS and discover["active_jobs"] == []
    assert repo.exists()


async def test_dirty_clone_blocks_the_normal_deletion(repo: Path, tmp_path: Path) -> None:
    push_main(repo, tmp_path)
    (repo / "notes.txt").write_text("wip")
    deleter, _ = make_deleter(repo, tmp_path)

    result = await deleter.delete(delete_msg())

    assert result["status"] == BLOCKED_GIT_PENDING
    [issue] = result["git_issues"]
    assert (issue["path"], issue["scope"], issue["dirty"]) == (str(repo), "clone", True)
    assert repo.exists()


async def test_unpushed_branch_blocks_the_normal_deletion(repo: Path, tmp_path: Path) -> None:
    push_main(repo, tmp_path)
    run_git(repo, "commit", "--quiet", "--allow-empty", "-m", "local work")
    deleter, _ = make_deleter(repo, tmp_path)

    result = await deleter.delete(delete_msg())

    assert result["status"] == BLOCKED_GIT_PENDING
    [issue] = result["git_issues"]
    assert issue["unpushed_branches"] == ["main"] and issue["dirty"] is False


async def test_stash_blocks_the_normal_deletion(repo: Path, tmp_path: Path) -> None:
    push_main(repo, tmp_path)
    (repo / "wip.txt").write_text("x")
    run_git(repo, "stash", "push", "--quiet", "--include-untracked", "-m", "wip")
    deleter, _ = make_deleter(repo, tmp_path)

    result = await deleter.delete(delete_msg())

    assert result["status"] == BLOCKED_GIT_PENDING
    [issue] = result["git_issues"]
    assert (issue["stash_count"], issue["dirty"], issue["unpushed_branches"]) == (1, False, [])


async def test_dirty_worktree_blocks_the_normal_deletion(repo: Path, tmp_path: Path) -> None:
    push_main(repo, tmp_path)
    root = await add_worktrees(repo, tmp_path)
    card = root / "cards" / "task-1"
    (card / "leftover.txt").write_text("wip")
    deleter, _ = make_deleter(repo, tmp_path)

    result = await deleter.delete(delete_msg())

    assert result["status"] == BLOCKED_GIT_PENDING
    [issue] = result["git_issues"]
    assert (issue["path"], issue["scope"], issue["dirty"]) == (str(card), "worktree", True)
    assert repo.exists() and card.exists()


async def test_force_ignores_only_git_pending(repo: Path, tmp_path: Path) -> None:
    push_main(repo, tmp_path)
    root = await add_worktrees(repo, tmp_path)
    (repo / "notes.txt").write_text("wip")
    (root / "cards" / "task-1" / "leftover.txt").write_text("wip")
    deleter, _ = make_deleter(repo, tmp_path)

    assert (await deleter.delete(delete_msg()))["status"] == BLOCKED_GIT_PENDING

    result = await deleter.delete(delete_msg(force=True))
    assert result["status"] == DELETED
    assert not repo.exists() and not root.exists()


async def test_a_path_escaping_the_root_is_refused_before_any_removal(repo: Path, tmp_path: Path) -> None:
    deleter, _ = make_deleter(repo, tmp_path)
    result = await deleter.delete(delete_msg(project_id="../outside"))
    assert result["status"] == ERROR and repo.exists()

    # A symlink at the clone's place is refused instead of followed.
    root = tmp_path / "symlink-root"
    outside = tmp_path / "outside"
    root.mkdir()
    outside.mkdir()
    (outside / "keep.txt").write_text("keep")
    (root / "repo").symlink_to(outside)
    executor = Executor(root, Recorder(), data_dir=tmp_path / "symlink-data")
    unsafe = CloneDeleter(root, tmp_path / "symlink-data", executor, lambda _: False, lambda _: asyncio.Lock())
    result = await unsafe.delete(delete_msg())
    assert result["status"] == ERROR
    assert (outside / "keep.txt").read_text() == "keep" and (root / "repo").is_symlink()


async def test_a_worktrees_path_escaping_the_data_dir_is_refused(repo: Path, tmp_path: Path) -> None:
    push_main(repo, tmp_path)
    data = tmp_path / "data"
    (data / "worktrees").mkdir(parents=True)
    outside = tmp_path / "outside-worktrees"
    outside.mkdir()
    (outside / "keep.txt").write_text("keep")
    (data / "worktrees" / PROJECT_UUID).symlink_to(outside)
    executor = Executor(repo.parent, Recorder(), data_dir=data)
    deleter = CloneDeleter(repo.parent, data, executor, lambda _: False, lambda _: asyncio.Lock())

    result = await deleter.delete(delete_msg(force=True))

    assert result["status"] == ERROR
    assert repo.exists() and (outside / "keep.txt").read_text() == "keep"


async def test_an_origin_that_is_not_the_projects_is_refused(repo: Path, tmp_path: Path) -> None:
    run_git(repo, "remote", "set-url", "origin", "https://github.com/acme/other.git")
    deleter, _ = make_deleter(repo, tmp_path)

    result = await deleter.delete(delete_msg(force=True))

    assert result["status"] == ERROR and repo.exists()


async def test_without_repo_url_the_clone_is_resolved_from_the_known_worktrees(repo: Path, tmp_path: Path) -> None:
    push_main(repo, tmp_path)
    deleter, executor = make_deleter(repo, tmp_path)
    executor.worktrees_of(PROJECT_UUID, repo)

    result = await deleter.delete(delete_msg(repo_url=None))

    assert result["status"] == DELETED and not repo.exists()


async def test_missing_ids_are_an_error() -> None:
    executor = Executor(Path("."), Recorder())
    deleter = CloneDeleter(Path("."), Path("."), executor, lambda _: False, lambda _: asyncio.Lock())
    result = await deleter.delete({"type": "CLONE_DELETE", "request_id": "", "project_id": ""})
    assert result["status"] == ERROR and "request_id" in result["message"]


async def test_size_measurement_of_the_project_is_cancelled(repo: Path, tmp_path: Path) -> None:
    push_main(repo, tmp_path)

    class Meter:
        def __init__(self) -> None:
            self.cancelled: list[str] = []

        def cancel(self, project_id: str) -> None:
            self.cancelled.append(project_id)

    meter = Meter()
    deleter, _ = make_deleter(repo, tmp_path, sizes=meter)
    assert (await deleter.delete(delete_msg()))["status"] == DELETED
    assert meter.cancelled == [PROJECT_UUID]


async def test_the_cloner_lock_keeps_a_clone_and_a_deletion_apart(repo: Path, tmp_path: Path) -> None:
    push_main(repo, tmp_path)
    data = tmp_path / "data"
    executor = Executor(repo.parent, Recorder(), data_dir=data)
    cloner = Cloner(repo.parent, Recorder())
    deleter = CloneDeleter(repo.parent, data, executor, cloner.is_active, cloner.destination_lock)

    async with cloner.destination_lock(repo):
        task = asyncio.create_task(deleter.delete(delete_msg(force=True)))
        await asyncio.sleep(0.1)
        assert repo.exists()  # waiting for the destination lock
    result = await task
    assert result["status"] == DELETED and not repo.exists()


@pytest.mark.parametrize("force", [False, True])
async def test_discover_worktree_is_inspected_too(repo: Path, tmp_path: Path, force: bool) -> None:
    push_main(repo, tmp_path)
    root = await add_worktrees(repo, tmp_path)
    (root / "discover" / "leftover.txt").write_text("wip")
    deleter, _ = make_deleter(repo, tmp_path)

    result = await deleter.delete(delete_msg(force=force))

    if force:
        assert result["status"] == DELETED
    else:
        assert result["status"] == BLOCKED_GIT_PENDING
        assert any(issue["path"] == str(root / "discover") for issue in result["git_issues"])


def make_second_clone(tmp_path: Path, name: str = "other") -> Path:
    """A second clean clone beside the fixture's `repo`."""
    other = tmp_path / "repos" / name
    other.mkdir(parents=True)
    run_git(other, "init", "-q", "-b", "main")
    run_git(other, "config", "user.email", "test@example.com")
    run_git(other, "config", "user.name", "Test")
    (other / "README.md").write_text(f"# {name}\n")
    run_git(other, "add", ".")
    run_git(other, "commit", "-q", "-m", "init")
    run_git(other, "remote", "add", "origin", f"https://github.com/acme/{name}.git")
    return other


async def test_deleting_a_clone_removes_its_workspace_worktrees_and_keeps_others(
    repo: Path, tmp_path: Path
) -> None:
    """D4: workspace worktrees of the clone (discover and epics) go with it, without blocking git checks;
    worktrees of other clones in the same workspace stay intact."""
    push_main(repo, tmp_path)
    other = make_second_clone(tmp_path)
    data = tmp_path / "data"
    discover_common = data / "workspaces" / OTHER_PROJECT_ID / "discover"
    epic_common = data / "workspaces" / OTHER_PROJECT_ID / "epics" / "e-1"
    discover_common.mkdir(parents=True)
    epic_common.mkdir(parents=True)
    subprocess.run(
        ["git", "worktree", "add", "--detach", str(discover_common / "repo"), "main"], cwd=repo, check=True
    )
    subprocess.run(
        ["git", "worktree", "add", "--detach", str(discover_common / "other"), "main"], cwd=other, check=True
    )
    subprocess.run(
        ["git", "worktree", "add", "--detach", str(epic_common / "repo"), "main"], cwd=repo, check=True
    )
    # Read-only workspace worktrees are not git-checked even with force=False.
    (discover_common / "repo" / "leftover.txt").write_text("temp")
    deleter, _ = make_deleter(repo, tmp_path)

    result = await deleter.delete(delete_msg(force=False))

    assert result["status"] == DELETED
    assert not repo.exists()
    assert not (discover_common / "repo").exists()
    assert not (epic_common / "repo").exists()
    assert (discover_common / "other").exists()
    assert other.exists()


async def test_deleting_a_clone_already_gone_still_removes_its_workspace_worktree(
    repo: Path, tmp_path: Path
) -> None:
    """The clone is read from each worktree's `.git` file, so orphaned workspace worktrees are still found."""
    data = tmp_path / "data"
    discover_common = data / "workspaces" / OTHER_PROJECT_ID / "discover"
    discover_common.mkdir(parents=True)
    wt = discover_common / "repo"
    subprocess.run(["git", "worktree", "add", "--detach", str(wt), "main"], cwd=repo, check=True)
    # Remove the clone outside the platform.
    import shutil

    shutil.rmtree(repo)
    deleter, _ = make_deleter(repo, tmp_path)

    result = await deleter.delete(delete_msg(force=False))

    assert result["status"] == DELETED
    assert not wt.exists()


async def test_multi_repo_discover_turn_blocks_deleting_each_origin_clone(
    repo: Path, tmp_path: Path
) -> None:
    """A discover turn in a multi-repository workspace blocks deleting every origin clone it reads (D4)."""
    other = make_second_clone(tmp_path)
    other_url = "https://github.com/acme/other.git"
    other_id = "e4f5a6b7-8c9d-4e0f-a1b2-c3d4e5f6a7b8"
    deleter, executor = make_deleter(repo, tmp_path)
    workspace = executor._workspace_of(OTHER_PROJECT_ID)
    repos = [
        workspace_repository(repo, PROJECT_UUID, folder="repo"),
        WorkspaceRepository(
            repository_id=other_id, repo_url=other_url, ref="main", label="acme/other", folder="other", origin=other
        ),
    ]

    async with workspace.turn(repos):
        first = await deleter.delete(delete_msg(force=True))
        second = await deleter.delete(
            delete_msg(repository_id=other_id, repo_url=other_url, force=True)
        )

    assert first["status"] == BLOCKED_ACTIVE_JOBS
    assert second["status"] == BLOCKED_ACTIVE_JOBS
    assert repo.exists() and other.exists()


async def test_multi_repo_discover_blocks_deleting_secondary_clone_during_resolve_clone(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R2: secondary repositories of a DISCOVER_DISPATCH are claimed in submit() before resolve_clone awaits."""
    other = make_second_clone(tmp_path)
    renamed_other = repo.parent / "other-renamed"
    other.rename(renamed_other)
    other_url = "https://github.com/acme/other.git"
    other_id = "e4f5a6b7-8c9d-4e0f-a1b2-c3d4e5f6a7b8"
    third_src = make_second_clone(tmp_path, name="third")
    third = repo.parent / "third"
    third_src.rename(third)
    third_url = "https://github.com/acme/third.git"
    third_id = "f5a6b7c8-9d0e-4f1a-b2c3-d4e5f6a7b8c9"
    deleter, executor = make_deleter(repo, tmp_path)

    gate = asyncio.Event()
    third_started = asyncio.Event()
    resolve = executor.resolve_clone

    async def hold_third(job: dict[str, Any]) -> Path:
        if job.get("repo_url") == third_url:
            third_started.set()
            await gate.wait()
        return await resolve(job)

    monkeypatch.setattr(executor, "resolve_clone", hold_third)
    executor.submit(
        {
            "type": "DISCOVER_DISPATCH",
            "job_id": "dj-r2",
            "idea_id": "idea-1",
            "turn_id": "turn-1",
            "kind": "chat",
            "project_name": "Shop",
            "base_branch": "main",
            "project_id": OTHER_PROJECT_ID,
            "repository_id": PROJECT_UUID,
            "repo_url": REPO_URL,
            "repositories": [
                {"repository_id": PROJECT_UUID, "repo_url": REPO_URL, "base_branch": "main", "label": "repo", "folder": "repo"},
                {"repository_id": other_id, "repo_url": other_url, "base_branch": "main", "label": "other", "folder": "other"},
                {"repository_id": third_id, "repo_url": third_url, "base_branch": "main", "label": "third", "folder": "third"},
            ],
            "session_id": None,
            "message": "Oi",
            "transcript": "",
            "step": {"agent_id": "a-1", "version": 1, "name": "Discover", "prompt": "p", "skills": [],
                     "can_write": False, "chain_previous": False, "command": "echo ok", "step_index": 0},
        }
    )
    try:
        await asyncio.wait_for(third_started.wait(), timeout=5)
        # Renamed secondary repo resolved before the stall, and unresolved third repo: both must block delete.
        assert executor.active_jobs_at(renamed_other)
        assert not executor.active_jobs_at(repo.parent / "other")
        assert executor.active_jobs_of(other_id)
        assert executor.active_jobs_of(third_id)
        assert executor.active_jobs_at(third)
        deleted_other = await deleter.delete(delete_msg(repository_id=other_id, repo_url=other_url, force=True))
        deleted_third = await deleter.delete(delete_msg(repository_id=third_id, repo_url=third_url, force=True))
        assert deleted_other["status"] == BLOCKED_ACTIVE_JOBS
        assert deleted_third["status"] == BLOCKED_ACTIVE_JOBS
        assert renamed_other.exists() and third.exists()
    finally:
        gate.set()
        executor.cancel("dj-r2")
        await executor.shutdown(cancel=False)


async def test_deleting_a_clone_removes_workspace_worktree_with_relative_gitdir(
    repo: Path, tmp_path: Path
) -> None:
    """R5: worktrees created with `worktree.useRelativePaths = true` store a relative `gitdir:` in `.git`."""
    import os

    push_main(repo, tmp_path)
    data = tmp_path / "data"
    discover_common = data / "workspaces" / OTHER_PROJECT_ID / "discover"
    discover_common.mkdir(parents=True)
    wt = discover_common / "repo"
    subprocess.run(["git", "worktree", "add", "--detach", str(wt), "main"], cwd=repo, check=True)
    rel_gitdir = os.path.relpath(repo / ".git" / "worktrees" / "repo", wt)
    (wt / ".git").write_text(f"gitdir: {rel_gitdir}\n")
    deleter, _ = make_deleter(repo, tmp_path)

    result = await deleter.delete(delete_msg(force=False))

    assert result["status"] == DELETED
    assert not repo.exists()
    assert not wt.exists()
