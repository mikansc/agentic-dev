"""Card and delivery worktrees of the runner (feature 028, research R12–R15)."""

import asyncio
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from agentic_runner.job_worktrees import JobWorktreeError, JobWorktrees, setup_hash
from agentic_runner.tools import git as git_tools
from tests.conftest import git


class LogRecorder:
    def __init__(self) -> None:
        self.lines: list[tuple[str, str]] = []

    async def __call__(self, stream: str, chunk: str) -> None:
        self.lines.append((stream, chunk))

    def text(self) -> str:
        return "".join(chunk for _, chunk in self.lines)

    def system(self) -> list[str]:
        return [chunk for stream, chunk in self.lines if stream == "system"]


def sha(path: Path, ref: str = "HEAD") -> str:
    return git(path, "rev-parse", ref).strip()


def commit(path: Path, name: str, content: str, message: str) -> str:
    (path / name).write_text(content)
    git(path, "add", name)
    git(path, "commit", "-q", "-m", message)
    return sha(path)


@pytest.fixture
def remote(repo: Path, tmp_path: Path) -> Path:
    """A bare `origin` for `repo`, plus `repo` fetched from it."""
    bare = tmp_path / "remote.git"
    subprocess.run(["git", "clone", "-q", "--bare", str(repo), str(bare)], check=True)
    git(repo, "remote", "add", "origin", str(bare))
    git(repo, "fetch", "-q", "origin")
    return bare


@pytest.fixture
def other(remote: Path, tmp_path: Path) -> Path:
    """Another clone of the remote, standing in for another machine pushing commits."""
    path = tmp_path / "other"
    subprocess.run(["git", "clone", "-q", str(remote), str(path)], check=True)
    git(path, "config", "user.email", "o@example.com")
    git(path, "config", "user.name", "Other")
    return path


def worktrees(repo: Path, tmp_path: Path) -> JobWorktrees:
    return JobWorktrees(tmp_path / "data", repo, "proj-1")


def test_paths_live_under_the_project(repo: Path, tmp_path: Path) -> None:
    wt = worktrees(repo, tmp_path)
    assert wt.card_path("c-1") == tmp_path / "data" / "worktrees" / "proj-1" / "cards" / "c-1"
    assert wt.delivery_path("d-1") == tmp_path / "data" / "worktrees" / "proj-1" / "deliveries" / "d-1"


def test_one_lock_per_worktree(repo: Path, tmp_path: Path) -> None:
    wt = worktrees(repo, tmp_path)
    assert wt.lock(wt.card_path("c-1")) is wt.lock(wt.card_path("c-1"))
    assert wt.lock(wt.card_path("c-1")) is not wt.lock(wt.card_path("c-2"))
    assert wt.lock(wt.card_path("c-1")) is not wt.origin_lock


# ---------- card worktrees (T017) ----------


async def test_new_branch_starts_from_origin_base(repo: Path, remote: Path, other: Path, tmp_path: Path) -> None:
    remote_head = commit(other, "remote.txt", "r\n", "remote work")
    git(other, "push", "-q", "origin", "main")
    local_head = sha(repo)
    log = LogRecorder()
    path = await worktrees(repo, tmp_path).ensure_card_worktree("c-1", "feature/c-1", "main", log)
    assert path == tmp_path / "data" / "worktrees" / "proj-1" / "cards" / "c-1"
    assert await git_tools.current_branch(path) == "feature/c-1"
    assert sha(path) == remote_head
    # The clone is only the origin: same branch, same commit, nothing pending.
    assert await git_tools.current_branch(repo) == "main"
    assert sha(repo) == local_head
    assert git(repo, "status", "--porcelain") == ""
    # FR-041: the job's first system line names the worktree.
    assert str(path) in log.system()[0]


async def test_new_branch_falls_back_to_local_base_then_head(repo: Path, tmp_path: Path) -> None:
    git(repo, "checkout", "-q", "-b", "develop")
    develop = commit(repo, "d.txt", "d\n", "develop")
    git(repo, "checkout", "-q", "main")
    wt = worktrees(repo, tmp_path)
    log = LogRecorder()
    from_base = await wt.ensure_card_worktree("c-1", "feature/c-1", "develop", log)
    assert sha(from_base) == develop
    from_head = await wt.ensure_card_worktree("c-2", "feature/c-2", "missing", log)
    assert sha(from_head) == sha(repo)
    assert await git_tools.current_branch(repo) == "main"


async def test_existing_worktree_on_the_branch_is_reused(repo: Path, tmp_path: Path) -> None:
    wt = worktrees(repo, tmp_path)
    path = await wt.ensure_card_worktree("c-1", "feature/c-1", "main", LogRecorder())
    (path / "work.txt").write_text("in progress\n")
    again = await wt.ensure_card_worktree("c-1", "feature/c-1", "main", LogRecorder())
    assert again == path
    assert (path / "work.txt").read_text() == "in progress\n"


async def test_branch_only_on_the_remote_keeps_its_commits(repo: Path, remote: Path, other: Path, tmp_path: Path) -> None:
    """The card ran on another runner before (FR-002)."""
    git(other, "checkout", "-q", "-b", "feature/c-1")
    previous_runner = commit(other, "card.txt", "done elsewhere\n", "card work")
    git(other, "push", "-q", "origin", "feature/c-1")
    path = await worktrees(repo, tmp_path).ensure_card_worktree("c-1", "feature/c-1", "main", LogRecorder())
    assert await git_tools.current_branch(path) == "feature/c-1"
    assert sha(path) == previous_runner
    assert (path / "card.txt").read_text() == "done elsewhere\n"


async def test_existing_local_branch_is_checked_out(repo: Path, tmp_path: Path) -> None:
    git(repo, "checkout", "-q", "-b", "feature/c-1")
    card_head = commit(repo, "card.txt", "x\n", "card")
    git(repo, "checkout", "-q", "main")
    path = await worktrees(repo, tmp_path).ensure_card_worktree("c-1", "feature/c-1", "main", LogRecorder())
    assert sha(path) == card_head


async def test_worktree_deleted_by_hand_is_recreated(repo: Path, tmp_path: Path) -> None:
    """FR-006: the stale registration is pruned before `worktree add`."""
    wt = worktrees(repo, tmp_path)
    path = await wt.ensure_card_worktree("c-1", "feature/c-1", "main", LogRecorder())
    commit(path, "card.txt", "kept\n", "card work")
    shutil.rmtree(path)
    again = await wt.ensure_card_worktree("c-1", "feature/c-1", "main", LogRecorder())
    assert again == path
    assert await git_tools.current_branch(path) == "feature/c-1"
    assert (path / "card.txt").read_text() == "kept\n"


# ---------- branch checked out elsewhere (T018) ----------


async def test_clean_clone_on_the_card_branch_is_detached(repo: Path, tmp_path: Path) -> None:
    git(repo, "checkout", "-q", "-b", "feature/c-1")
    head = sha(repo)
    log = LogRecorder()
    path = await worktrees(repo, tmp_path).ensure_card_worktree("c-1", "feature/c-1", "main", log)
    assert await git_tools.current_branch(path) == "feature/c-1"
    assert await git_tools.current_branch(repo) is None
    assert sha(repo) == head
    assert any(line.startswith("⚠ Clone") and "foi desanexado" in line and "feature/c-1" in line for line in log.system())


async def test_dirty_clone_on_the_card_branch_fails(repo: Path, tmp_path: Path) -> None:
    git(repo, "checkout", "-q", "-b", "feature/c-1")
    (repo / "wip.txt").write_text("wip\n")
    with pytest.raises(JobWorktreeError) as info:
        await worktrees(repo, tmp_path).ensure_card_worktree("c-1", "feature/c-1", "main", LogRecorder())
    message = str(info.value)
    assert message.startswith("O branch feature/c-1 está em checkout em ")
    assert "com mudanças pendentes" in message and "git switch main" in message
    assert await git_tools.current_branch(repo) == "feature/c-1"
    assert (repo / "wip.txt").exists()


async def test_branch_in_another_user_worktree_fails_naming_it(repo: Path, tmp_path: Path) -> None:
    git(repo, "branch", "feature/c-1")
    user_wt = tmp_path / "user-wt"
    git(repo, "worktree", "add", "-q", str(user_wt), "feature/c-1")
    with pytest.raises(JobWorktreeError) as info:
        await worktrees(repo, tmp_path).ensure_card_worktree("c-1", "feature/c-1", "main", LogRecorder())
    assert str(user_wt.resolve()) in str(info.value)
    assert await git_tools.current_branch(user_wt) == "feature/c-1"


# ---------- delivery worktrees (T019) ----------


async def test_delivery_worktree_is_detached_on_origin_base(repo: Path, remote: Path, other: Path, tmp_path: Path) -> None:
    remote_head = commit(other, "remote.txt", "r\n", "remote work")
    git(other, "push", "-q", "origin", "main")
    log = LogRecorder()
    path = await worktrees(repo, tmp_path).ensure_delivery_worktree("d-1", "main", log)
    assert path == tmp_path / "data" / "worktrees" / "proj-1" / "deliveries" / "d-1"
    assert await git_tools.current_branch(path) is None
    assert sha(path) == remote_head
    assert str(path) in log.system()[0]
    assert await git_tools.current_branch(repo) == "main"


async def test_delivery_update_keeps_artifacts(repo: Path, remote: Path, other: Path, tmp_path: Path) -> None:
    commit(other, "README.md", "readme\n", "readme")
    git(other, "push", "-q", "origin", "main")
    wt = worktrees(repo, tmp_path)
    path = await wt.ensure_delivery_worktree("d-1", "main", LogRecorder())
    (path / "spec.md").write_text("phase 1 output\n")  # untracked artifact
    (path / "README.md").write_text("readme edited by phase 1\n")  # tracked change without conflict
    newer = commit(other, "other.txt", "o\n", "newer base")
    git(other, "push", "-q", "origin", "main")
    log = LogRecorder()
    assert await wt.ensure_delivery_worktree("d-1", "main", log) == path
    assert sha(path) == newer
    assert (path / "spec.md").read_text() == "phase 1 output\n"
    assert (path / "README.md").read_text() == "readme edited by phase 1\n"
    assert (path / "other.txt").exists()
    assert "⚠" not in log.text()


async def test_delivery_conflict_warns_and_keeps_the_current_version(
    repo: Path, remote: Path, other: Path, tmp_path: Path
) -> None:
    commit(other, "README.md", "readme\n", "readme")
    git(other, "push", "-q", "origin", "main")
    wt = worktrees(repo, tmp_path)
    path = await wt.ensure_delivery_worktree("d-1", "main", LogRecorder())
    before = sha(path)
    (path / "README.md").write_text("local edit\n")
    commit(other, "README.md", "remote edit\n", "conflicting")
    git(other, "push", "-q", "origin", "main")
    log = LogRecorder()
    await wt.ensure_delivery_worktree("d-1", "main", log)
    assert sha(path) == before
    assert (path / "README.md").read_text() == "local edit\n"
    assert any(line.startswith("⚠") for line in log.system())


async def test_delivery_fetch_failure_warns_and_keeps_the_current_version(
    repo: Path, remote: Path, tmp_path: Path
) -> None:
    wt = worktrees(repo, tmp_path)
    path = await wt.ensure_delivery_worktree("d-1", "main", LogRecorder())
    before = sha(path)
    git(repo, "remote", "set-url", "origin", str(tmp_path / "gone.git"))
    log = LogRecorder()
    assert await wt.ensure_delivery_worktree("d-1", "main", log) == path
    assert sha(path) == before
    assert any(line.startswith("⚠") and "fetch" in line for line in log.system())


async def test_delivery_worktree_deleted_by_hand_is_recreated(repo: Path, tmp_path: Path) -> None:
    wt = worktrees(repo, tmp_path)
    path = await wt.ensure_delivery_worktree("d-1", "main", LogRecorder())
    shutil.rmtree(path)
    assert await wt.ensure_delivery_worktree("d-1", "main", LogRecorder()) == path
    assert sha(path) == sha(repo)


async def test_delivery_without_the_base_branch_fails(repo: Path, tmp_path: Path) -> None:
    with pytest.raises(JobWorktreeError):
        await worktrees(repo, tmp_path).ensure_delivery_worktree("d-1", "missing", LogRecorder())


async def test_prune_forgets_deleted_worktrees(repo: Path, tmp_path: Path) -> None:
    wt = worktrees(repo, tmp_path)
    path = await wt.ensure_card_worktree("c-1", "feature/c-1", "main", LogRecorder())
    shutil.rmtree(path)
    await wt.prune()
    assert str(path) not in git(repo, "worktree", "list")


def process_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


# ---------- setup marker and command (T063) ----------


def marker(wt: JobWorktrees, path: Path) -> dict[str, object]:
    data: dict[str, object] = json.loads(wt.state_path(path).read_text())
    return data


async def test_marker_lives_next_to_the_worktree(repo: Path, tmp_path: Path) -> None:
    wt = worktrees(repo, tmp_path)
    path = await wt.ensure_card_worktree("c-1", "feature/c-1", "main", LogRecorder())
    await wt.prepare(path, "echo ok > setup.txt", LogRecorder())
    assert wt.state_path(path) == wt.root / "cards" / "c-1.state.json"
    assert wt.state_path(wt.delivery_path("d-1")) == wt.root / "deliveries" / "d-1.state.json"
    assert marker(wt, path) == {"prepared": True, "setup_hash": setup_hash("echo ok > setup.txt")}
    # Outside the worktree: only the setup's own output shows up in git status.
    assert git(path, "status", "--porcelain").split() == ["??", "setup.txt"]


async def test_without_command_the_worktree_is_prepared_without_running(repo: Path, tmp_path: Path) -> None:
    wt = worktrees(repo, tmp_path)
    path = wt.card_path("c-1")
    path.mkdir(parents=True)
    log = LogRecorder()
    for command in (None, "", "   "):
        await wt.prepare(path, command, log)
        assert marker(wt, path) == {"prepared": True, "setup_hash": None}
    assert log.lines == []


async def test_missing_marker_counts_as_not_prepared(repo: Path, tmp_path: Path) -> None:
    wt = worktrees(repo, tmp_path)
    assert wt.read_state(wt.card_path("c-1")) == {"prepared": False, "setup_hash": None}


async def test_successful_setup_streams_and_records_the_hash(repo: Path, tmp_path: Path) -> None:
    wt = worktrees(repo, tmp_path)
    path = wt.card_path("c-1")
    path.mkdir(parents=True)
    log = LogRecorder()
    await wt.prepare(path, "echo out; echo err >&2", log)
    assert log.lines[0][0] == "system" and "echo out; echo err >&2" in log.lines[0][1]
    assert ("stdout", "out\n") in log.lines and ("stderr", "err\n") in log.lines
    assert marker(wt, path) == {"prepared": True, "setup_hash": setup_hash("echo out; echo err >&2")}


async def test_same_command_does_not_run_again_and_a_new_one_does(repo: Path, tmp_path: Path) -> None:
    wt = worktrees(repo, tmp_path)
    path = wt.card_path("c-1")
    path.mkdir(parents=True)
    await wt.prepare(path, "echo x >> runs.txt", LogRecorder())
    await wt.prepare(path, "echo x >> runs.txt", LogRecorder())
    assert (path / "runs.txt").read_text() == "x\n"
    await wt.prepare(path, "echo y >> runs.txt", LogRecorder())
    assert (path / "runs.txt").read_text() == "x\ny\n"
    assert marker(wt, path)["setup_hash"] == setup_hash("echo y >> runs.txt")


async def test_failed_setup_marks_not_prepared_and_runs_again(repo: Path, tmp_path: Path) -> None:
    wt = worktrees(repo, tmp_path)
    path = wt.card_path("c-1")
    path.mkdir(parents=True)
    await wt.prepare(path, "echo ok", LogRecorder())
    with pytest.raises(JobWorktreeError) as info:
        await wt.prepare(path, "echo broken >> runs.txt; exit 3", LogRecorder())
    assert str(info.value) == "Setup da worktree falhou (código 3); veja o log"
    assert marker(wt, path) == {"prepared": False, "setup_hash": None}
    # Not prepared: the same command runs again on the next job (FR-034).
    with pytest.raises(JobWorktreeError):
        await wt.prepare(path, "echo broken >> runs.txt; exit 3", LogRecorder())
    assert (path / "runs.txt").read_text() == "broken\nbroken\n"


async def test_setup_timeout_kills_the_process(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("agentic_runner.job_worktrees.SETUP_TIMEOUT_SECONDS", 0.5)
    wt = worktrees(repo, tmp_path)
    path = wt.card_path("c-1")
    path.mkdir(parents=True)
    pid_file = tmp_path / "pid"
    with pytest.raises(JobWorktreeError) as info:
        await wt.prepare(path, f"echo $$ > {pid_file}; exec sleep 30", LogRecorder())
    assert str(info.value) == "Setup da worktree excedeu 30 minutos"
    assert not process_alive(int(pid_file.read_text()))
    assert marker(wt, path) == {"prepared": False, "setup_hash": None}


async def test_setup_sees_the_worktree_and_the_origin(repo: Path, tmp_path: Path) -> None:
    wt = worktrees(repo, tmp_path)
    path = wt.card_path("c-1")
    path.mkdir(parents=True)
    log = LogRecorder()
    await wt.prepare(path, 'echo "$AGENTIC_WORKTREE|$AGENTIC_ORIGIN_REPO|$(pwd)"', log)
    stdout = "".join(chunk for stream, chunk in log.lines if stream == "stdout").strip()
    worktree_env, origin_env, cwd = stdout.split("|")
    assert (worktree_env, origin_env) == (str(path), str(repo))
    assert Path(cwd).resolve() == path.resolve()


# ---------- release and sync (T070) ----------


async def test_release_removes_the_worktree_and_marker_but_keeps_the_branch(repo: Path, tmp_path: Path) -> None:
    wt = worktrees(repo, tmp_path)
    path = await wt.ensure_card_worktree("c-1", "feature/c-1", "main", LogRecorder())
    commit(path, "card.txt", "x\n", "card work")
    (path / "pending.txt").write_text("uncommitted\n")
    await wt.prepare(path, "echo ok", LogRecorder())
    await wt.release("card", "c-1")
    assert not path.exists()
    assert not wt.state_path(path).exists()
    assert str(path) not in git(repo, "worktree", "list")
    assert git(repo, "branch", "--list", "feature/c-1").strip() == "feature/c-1"


async def test_release_of_a_delivery(repo: Path, tmp_path: Path) -> None:
    wt = worktrees(repo, tmp_path)
    path = await wt.ensure_delivery_worktree("d-1", "main", LogRecorder())
    await wt.release("delivery", "d-1")
    assert not path.exists()


async def test_release_of_a_missing_worktree_does_nothing(repo: Path, tmp_path: Path) -> None:
    wt = worktrees(repo, tmp_path)
    await wt.release("card", "nope")
    assert not wt.card_path("nope").exists()


async def test_release_waits_for_the_running_job(repo: Path, tmp_path: Path) -> None:
    wt = worktrees(repo, tmp_path)
    path = await wt.ensure_card_worktree("c-1", "feature/c-1", "main", LogRecorder())
    lock = wt.lock(path)
    await lock.acquire()  # a job is running in the worktree
    release = asyncio.create_task(wt.release("card", "c-1"))
    await asyncio.sleep(0.2)
    assert not release.done() and path.exists()
    lock.release()
    await asyncio.wait_for(release, 10)
    assert not path.exists()


async def test_release_failure_is_only_logged(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    wt = worktrees(repo, tmp_path)
    path = await wt.ensure_card_worktree("c-1", "feature/c-1", "main", LogRecorder())

    async def broken(origin: Path, target: Path) -> None:
        raise git_tools.GitError("boom")

    monkeypatch.setattr("agentic_runner.job_worktrees.git.worktree_remove", broken)
    await wt.release("card", "c-1")
    assert path.exists()
    assert "Could not release worktree" in caplog.text


async def test_sync_removes_only_inactive_and_idle_worktrees(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    wt = worktrees(repo, tmp_path)
    log = LogRecorder()
    active = await wt.ensure_card_worktree("active", "feature/active", "main", log)
    archived = await wt.ensure_card_worktree("archived", "feature/archived", "main", log)
    running = await wt.ensure_card_worktree("running", "feature/running", "main", log)
    gone_delivery = await wt.ensure_delivery_worktree("d-old", "main", log)
    kept_delivery = await wt.ensure_delivery_worktree("d-new", "main", log)
    for path in (active, archived, running, gone_delivery):
        await wt.prepare(path, "true", log)
    orphan_marker = wt.state_path(wt.card_path("deleted-by-hand"))
    orphan_marker.write_text(json.dumps({"prepared": True, "setup_hash": None}))
    discover = wt.root / "discover"
    discover.mkdir()
    (discover / "keep.txt").write_text("x\n")
    pruned: list[Path] = []
    real_prune = git_tools.worktree_prune

    async def spy_prune(origin: Path) -> None:
        pruned.append(origin)
        await real_prune(origin)

    monkeypatch.setattr("agentic_runner.job_worktrees.git.worktree_prune", spy_prune)
    lock = wt.lock(running)
    await lock.acquire()
    try:
        await wt.sync(["active"], ["d-new"])
    finally:
        lock.release()
    assert active.exists() and wt.state_path(active).exists()
    assert running.exists() and wt.state_path(running).exists()
    assert kept_delivery.exists()
    assert not archived.exists() and not wt.state_path(archived).exists()
    assert not gone_delivery.exists() and not wt.state_path(gone_delivery).exists()
    assert not orphan_marker.exists()
    assert (discover / "keep.txt").exists()
    assert pruned == [repo]
    assert git(repo, "branch", "--list", "feature/archived").strip() == "feature/archived"


async def test_sync_without_worktrees_only_prunes(repo: Path, tmp_path: Path) -> None:
    wt = worktrees(repo, tmp_path)
    await wt.sync([], [])
    assert not wt.root.exists()
