"""Size on disk measured in the background, coalesced, keeping the last value on failure (D13, RF-31..RF-33)."""

import asyncio
import subprocess
import threading
from pathlib import Path
from typing import Any

import pytest

from agentic_runner.repo_stats import SizeMeter, clone_checkout, directory_size
from tests.conftest import OTHER_PROJECT_ID, PROJECT_ID, Recorder


def test_directory_size_counts_files_on_disk(tmp_path: Path) -> None:
    (tmp_path / "a").mkdir()
    (tmp_path / "a" / "big.bin").write_bytes(b"x" * 100_000)
    (tmp_path / "small.txt").write_text("hi")
    assert directory_size(tmp_path) >= 100_000


def test_directory_size_of_a_missing_folder_raises(tmp_path: Path) -> None:
    try:
        directory_size(tmp_path / "missing")
    except OSError:
        return
    raise AssertionError("expected OSError")


async def test_sends_repo_stats(tmp_path: Path) -> None:
    (tmp_path / "f").write_bytes(b"x" * 10)
    sent = Recorder()
    meter = SizeMeter(sent, measure=lambda _: 4096)
    meter.request(PROJECT_ID, tmp_path)
    await meter.wait()
    [stats] = sent.of("REPO_STATS")
    assert (stats["repository_id"], stats["size_bytes"]) == (PROJECT_ID, 4096)
    assert stats["measured_at"].endswith("+00:00")
    # The clone's real folder goes with the measurement, for the renamed-folder case (#256).
    assert stats["path"] == str(tmp_path)
    # Without a data folder the meter measures the clone alone: the worktrees share is left out (v11).
    assert "worktrees_size_bytes" not in stats


async def test_size_includes_the_project_worktrees(tmp_path: Path) -> None:
    """v11 (epic 2866c246, D5): the total adds `<data_dir>/worktrees/<project_id>` to the clone."""
    clone = tmp_path / "repo"
    clone.mkdir()
    (clone / "big.bin").write_bytes(b"x" * 100_000)
    data = tmp_path / "data"
    worktrees = data / "worktrees" / PROJECT_ID / "card-1"
    worktrees.mkdir(parents=True)
    (worktrees / "work.bin").write_bytes(b"y" * 50_000)

    sent = Recorder()
    meter = SizeMeter(sent, data_dir=data)
    meter.request(PROJECT_ID, clone)
    await meter.wait()

    [stats] = sent.of("REPO_STATS")
    assert stats["worktrees_size_bytes"] >= 50_000
    assert stats["size_bytes"] == directory_size(clone) + stats["worktrees_size_bytes"]


async def test_an_alias_reports_the_canonical_project_and_its_worktrees(tmp_path: Path) -> None:
    """R3: the meter canonicalizes the id, so the payload and the measured folder are the canonical ones."""
    clone = tmp_path / "repo"
    clone.mkdir()
    data = tmp_path / "data"
    worktrees = data / "worktrees" / PROJECT_ID / "card-1"
    worktrees.mkdir(parents=True)
    (worktrees / "work.bin").write_bytes(b"y" * 50_000)

    sent = Recorder()
    meter = SizeMeter(sent, data_dir=data)
    meter.request(PROJECT_ID.upper(), clone)
    await meter.wait()

    [stats] = sent.of("REPO_STATS")
    assert stats["repository_id"] == PROJECT_ID
    assert stats["worktrees_size_bytes"] >= 50_000


def test_a_non_uuid_request_is_refused(tmp_path: Path) -> None:
    meter = SizeMeter(Recorder())
    with pytest.raises(ValueError, match="repository_id inválido"):
        meter.request("proj-1", tmp_path)


async def test_missing_worktrees_folder_counts_as_zero(tmp_path: Path) -> None:
    (tmp_path / "repo").mkdir()
    sent = Recorder()
    meter = SizeMeter(sent, data_dir=tmp_path / "data")
    meter.request(PROJECT_ID, tmp_path / "repo")
    await meter.wait()
    [stats] = sent.of("REPO_STATS")
    assert stats["worktrees_size_bytes"] == 0
    assert stats["size_bytes"] == directory_size(tmp_path / "repo")


async def test_failed_worktrees_measurement_sends_nothing(tmp_path: Path) -> None:
    """The reported size is a total: when the worktrees cannot be read, the last value stays (RF-33)."""

    def measure(path: Path) -> int:
        if path.name == PROJECT_ID:
            raise PermissionError(path)
        return 10

    (tmp_path / "data" / "worktrees" / PROJECT_ID).mkdir(parents=True)
    sent = Recorder()
    meter = SizeMeter(sent, measure=measure, data_dir=tmp_path / "data")
    meter.request(PROJECT_ID, tmp_path / "repo")
    await meter.wait()
    assert sent.of("REPO_STATS") == []


async def test_requests_during_a_measurement_coalesce_into_one_more(tmp_path: Path) -> None:
    started, release = threading.Event(), threading.Event()
    calls: list[Path] = []

    def measure(path: Path) -> int:
        calls.append(path)
        if len(calls) == 1:
            started.set()
            release.wait(5)
        return len(calls)

    sent = Recorder()
    meter = SizeMeter(sent, measure=measure)
    meter.request(PROJECT_ID, tmp_path)
    await asyncio.to_thread(started.wait, 5)
    # Two clones finished while the first measurement runs: one measurement follows, not two.
    meter.request(PROJECT_ID, tmp_path)
    meter.request(PROJECT_ID, tmp_path)
    release.set()
    await meter.wait()
    assert len(calls) == 2
    assert [m["size_bytes"] for m in sent.of("REPO_STATS")] == [1, 2]


async def test_failed_measurement_sends_nothing(tmp_path: Path) -> None:
    sent = Recorder()
    meter = SizeMeter(sent)
    meter.request(PROJECT_ID, tmp_path / "gone")
    await meter.wait()
    assert sent.of("REPO_STATS") == []


async def test_cancel_drops_a_measurement_in_flight(tmp_path: Path) -> None:
    started, release = threading.Event(), threading.Event()

    def measure(_: Path) -> int:
        started.set()
        release.wait(5)
        return 1

    sent = Recorder()
    meter = SizeMeter(sent, measure=measure)
    meter.request(PROJECT_ID, tmp_path)
    await asyncio.to_thread(started.wait, 5)
    meter.cancel(PROJECT_ID)
    release.set()
    await asyncio.sleep(0.1)
    # The clone is being deleted: nothing of its measurement reaches the cloud.
    assert sent.of("REPO_STATS") == []


async def test_cancel_with_an_alias_stops_the_canonical_measurement(tmp_path: Path) -> None:
    """R3: CloneDeleter cancels with the canonical id; an alias in the measurement cannot survive it."""
    started, release = threading.Event(), threading.Event()

    def measure(_: Path) -> int:
        started.set()
        release.wait(5)
        return 1

    sent = Recorder()
    meter = SizeMeter(sent, measure=measure)
    meter.request(PROJECT_ID.upper(), tmp_path)
    await asyncio.to_thread(started.wait, 5)
    meter.cancel(PROJECT_ID)
    release.set()
    await asyncio.sleep(0.1)
    assert sent.of("REPO_STATS") == []


async def test_projects_are_measured_independently(tmp_path: Path) -> None:
    sent = Recorder()
    meter = SizeMeter(sent, measure=lambda _: 1)
    meter.request(PROJECT_ID, tmp_path)
    meter.request(OTHER_PROJECT_ID, tmp_path)
    await meter.wait()
    assert sorted(m["repository_id"] for m in sent.of("REPO_STATS")) == sorted([PROJECT_ID, OTHER_PROJECT_ID])


async def test_checkout_of_a_clean_clone_on_its_branch(repo: Path) -> None:
    assert await clone_checkout(repo) == {"dirty": False, "branch": "main"}


async def test_checkout_with_local_changes_or_detached(repo: Path) -> None:
    (repo / "notes.txt").write_text("wip")
    assert await clone_checkout(repo) == {"dirty": True, "branch": "main"}
    subprocess.run(["git", "checkout", "-q", "--detach"], cwd=repo, check=True)
    assert await clone_checkout(repo) == {"dirty": True, "branch": None}


async def test_checkout_of_a_folder_git_cannot_read_is_left_out(tmp_path: Path) -> None:
    assert await clone_checkout(tmp_path / "missing") == {}


async def test_repo_stats_carry_the_checkout(tmp_path: Path) -> None:
    async def inspect(_: Path) -> dict[str, Any]:
        return {"dirty": True, "branch": "feature/x"}

    sent = Recorder()
    meter = SizeMeter(sent, measure=lambda _: 1, inspect=inspect)
    meter.request(PROJECT_ID, tmp_path)
    await meter.wait()
    [stats] = sent.of("REPO_STATS")
    assert (stats["size_bytes"], stats["dirty"], stats["branch"]) == (1, True, "feature/x")
