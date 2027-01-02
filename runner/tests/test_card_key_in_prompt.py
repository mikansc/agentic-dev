"""Issue #664: every agent's prompt names the card (`Card: <KEY>`) and its linked issue, without `get_card`."""

from pathlib import Path

import pytest

from agentic_runner.client import PROTOCOL_VERSION
from agentic_runner.executor import Executor
from tests.conftest import Recorder, card_job
from tests.test_executor_handoff import FakeHandoffClaude, stream_turn


def prompt_sent(fake: FakeHandoffClaude, call: int) -> str:
    received = fake.calls()[call]
    return "\n\n".join(p for p in (received.get("system_prompt"), str(received["prompt"])) if p)


async def test_the_prompt_carries_the_card_key_and_the_linked_issue(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = FakeHandoffClaude(tmp_path, monkeypatch, plan=[{"events": stream_turn("done")}])
    job = card_job([{"name": "Dev"}], card_key="AD-500", github_issue_number=664)
    await Executor(repo.parent, Recorder(), agent_command=fake.command).run_card_job(job)

    assert "## Task: Setup\n\nCard: AD-500 · Issue: #664" in prompt_sent(fake, 0)


def test_runner_speaks_protocol_26() -> None:
    assert PROTOCOL_VERSION == 26


async def test_the_issue_is_left_out_when_the_card_has_none(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = FakeHandoffClaude(tmp_path, monkeypatch, plan=[{"events": stream_turn("done")}])
    job = card_job([{"name": "Dev"}], card_key="AD-500")
    await Executor(repo.parent, Recorder(), agent_command=fake.command).run_card_job(job)

    prompt = prompt_sent(fake, 0)
    assert "## Task: Setup\n\nCard: AD-500\n\nDo it" in prompt
    assert "Issue:" not in prompt


async def test_without_a_card_key_there_is_no_line_even_with_an_issue(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = FakeHandoffClaude(tmp_path, monkeypatch, plan=[{"events": stream_turn("done")}])
    job = card_job([{"name": "Dev"}], github_issue_number=664)
    await Executor(repo.parent, Recorder(), agent_command=fake.command).run_card_job(job)

    prompt = prompt_sent(fake, 0)
    assert "Card:" not in prompt
    assert "## Task: Setup\n\nDo it" in prompt


async def test_the_line_is_sent_even_when_the_manifest_turns_the_card_off(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = FakeHandoffClaude(tmp_path, monkeypatch, plan=[{"events": stream_turn("done")}])
    step = {"name": "Dev", "context_manifest": {"read": {"card": False}}}
    job = card_job([step], card_key="AD-500", github_issue_number=664)
    await Executor(repo.parent, Recorder(), agent_command=fake.command).run_card_job(job)

    assert "Card: AD-500 · Issue: #664" in prompt_sent(fake, 0)
