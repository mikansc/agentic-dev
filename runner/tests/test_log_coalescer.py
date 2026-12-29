"""Coalescing of LOG_STREAM frames (issue #203): ordering, flushing and the control-event barriers."""

import asyncio
from pathlib import Path
from typing import Any

import pytest

from agentic_runner.executor import Executor, LogCoalescer
from tests.conftest import Recorder, card_job


async def test_same_stream_chunks_share_one_frame() -> None:
    rec = Recorder()
    log = LogCoalescer(rec, {"task_id": "task-1", "job_id": "job-1"})
    for chunk in ("a", "b", "c"):
        await log("stdout", chunk)
    # Nothing is sent while the buffer is open: chunks accumulate for up to the flush interval.
    assert rec.of("LOG_STREAM") == []

    await log.flush()
    assert rec.of("LOG_STREAM") == [
        {"type": "LOG_STREAM", "task_id": "task-1", "job_id": "job-1", "stream": "stdout", "chunk": "abc"}
    ]


async def test_stream_switch_flushes_before_the_new_frame() -> None:
    rec = Recorder()
    log = LogCoalescer(rec, {"job_id": "job-1"})
    await log("stdout", "out")
    await log("stderr", "err")
    assert [(m["stream"], m["chunk"]) for m in rec.of("LOG_STREAM")] == [("stdout", "out")]

    await log.flush()
    assert [(m["stream"], m["chunk"]) for m in rec.of("LOG_STREAM")] == [("stdout", "out"), ("stderr", "err")]


async def test_size_limit_flushes_without_waiting() -> None:
    rec = Recorder()
    log = LogCoalescer(rec, {"job_id": "job-1"})
    log.max_chars = 5
    await log("stdout", "12345")
    assert rec.of("LOG_STREAM")[0]["chunk"] == "12345"


async def test_a_chunk_larger_than_the_limit_is_sent_whole() -> None:
    """One parser chunk over `max_chars` still goes out at once, with no text lost or split mid-frame."""
    rec = Recorder()
    log = LogCoalescer(rec, {"job_id": "job-1"})
    big = "x" * (log.max_chars + 1024)
    await log("stdout", big)
    assert [message["chunk"] for message in rec.of("LOG_STREAM")] == [big]


async def test_cancelled_job_flushes_its_buffered_logs_before_the_result(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The cancellation path still flushes the coalesced buffer before JOB_FINISHED(cancelled)."""
    rec = Recorder()

    async def cancelled_steps(
        self: Executor,
        job: dict[str, Any],
        build_prompt: Any,
        log: Any,
        finish: Any = None,
        *,
        cwd: Path,
        **_: Any,
    ) -> str:
        await log("stdout", "buffered before cancel\n")
        raise asyncio.CancelledError

    monkeypatch.setattr(Executor, "_run_steps", cancelled_steps)
    await Executor(repo.parent, rec).run_card_job(card_job([{"name": "A", "command": "true"}]))

    kinds = [message["type"] for message in rec.messages]
    buffered = [
        index
        for index, message in enumerate(rec.messages)
        if message["type"] == "LOG_STREAM" and "buffered before cancel\n" in message["chunk"]
    ]
    assert len(buffered) == 1, rec.messages
    finished = rec.of("JOB_FINISHED")[-1]
    assert finished["status"] == "cancelled"
    assert buffered[0] < kinds.index("JOB_FINISHED")


async def test_timer_flushes_without_an_explicit_call() -> None:
    rec = Recorder()
    log = LogCoalescer(rec, {"job_id": "job-1"})
    log.flush_interval = 0.01
    await log("stdout", "later")
    for _ in range(20):
        if rec.of("LOG_STREAM"):
            break
        await asyncio.sleep(0.01)
    assert rec.output() == "later"


async def test_coalesced_text_redacts_a_secret_split_across_chunks() -> None:
    """Redaction per chunk misses a secret split in two; the joined text is redacted again (D12)."""
    rec = Recorder()
    log = LogCoalescer(rec, {"job_id": "job-1"})
    log.set_secrets(["supersecret"])
    await log("stdout", "super")
    await log("stdout", "secret")
    await log.flush()
    assert rec.output() == "***"


async def test_final_control_events_wait_for_the_coalesced_logs(repo: Path) -> None:
    rec = Recorder()
    command = "for i in $(seq 1 50); do echo line$i; done"
    await Executor(repo.parent, rec).run_card_job(card_job([{"name": "A", "command": command}]))

    logs = rec.of("LOG_STREAM")
    # 50 stdout lines become a handful of frames instead of 50 frames.
    assert 0 < len(logs) <= 10, logs
    text = rec.output()
    positions = [text.index(f"line{i}\n") for i in range(1, 51)]
    assert positions == sorted(positions), "chunks must keep their order"
    # The run result and the job result come only after every log frame.
    kinds = [m["type"] for m in rec.messages]
    last_log = max(i for i, kind in enumerate(kinds) if kind == "LOG_STREAM")
    assert kinds.index("AGENT_RUN_FINISHED") > last_log
    assert kinds.index("JOB_FINISHED") > last_log
