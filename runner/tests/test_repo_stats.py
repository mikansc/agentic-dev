"""Size on disk measured in the background, coalesced, keeping the last value on failure (D13, RF-31..RF-33)."""

import asyncio
import threading
from pathlib import Path

from agentic_runner.repo_stats import SizeMeter, directory_size
from tests.conftest import Recorder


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
    meter.request("proj-1", tmp_path)
    await meter.wait()
    [stats] = sent.of("REPO_STATS")
    assert (stats["project_id"], stats["size_bytes"]) == ("proj-1", 4096)
    assert stats["measured_at"].endswith("+00:00")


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
    meter.request("proj-1", tmp_path)
    await asyncio.to_thread(started.wait, 5)
    # Two clones finished while the first measurement runs: one measurement follows, not two.
    meter.request("proj-1", tmp_path)
    meter.request("proj-1", tmp_path)
    release.set()
    await meter.wait()
    assert len(calls) == 2
    assert [m["size_bytes"] for m in sent.of("REPO_STATS")] == [1, 2]


async def test_failed_measurement_sends_nothing(tmp_path: Path) -> None:
    sent = Recorder()
    meter = SizeMeter(sent)
    meter.request("proj-1", tmp_path / "gone")
    await meter.wait()
    assert sent.of("REPO_STATS") == []


async def test_projects_are_measured_independently(tmp_path: Path) -> None:
    sent = Recorder()
    meter = SizeMeter(sent, measure=lambda _: 1)
    meter.request("proj-1", tmp_path)
    meter.request("proj-2", tmp_path)
    await meter.wait()
    assert sorted(m["project_id"] for m in sent.of("REPO_STATS")) == ["proj-1", "proj-2"]
