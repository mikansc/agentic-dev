"""Unit and Executor integration tests for the harness registry and `agy` execution (feature 035, T027)."""

import json
import os
import shlex
import sys
from pathlib import Path
from typing import Any

import pytest

from agentic_runner.executor import Executor
from agentic_runner.harnesses.agy import AgyAdapter
from agentic_runner.harnesses.base import CLI_EFFORT_LEVELS, validate_effort
from agentic_runner.harnesses.claude import ClaudeAdapter
from agentic_runner.harnesses.codex import CODEX_EFFORT_LEVELS, CodexAdapter
from agentic_runner.harnesses.registry import (
    HARNESS_ADAPTERS,
    HARNESS_EFFORT_LEVELS,
    detect_available_harnesses,
    get_adapter,
)
from tests.conftest import PROJECT_ID, REPO_URL, Recorder, card_job, git

FAKE_AGY_SCRIPT = r'''
import json, os, sys

args = sys.argv[1:]
log_path = os.environ["FAKE_AGY_LOG"]
with open(log_path, "a") as f:
    f.write(json.dumps({
        "args": args,
        "cwd": os.getcwd(),
        "env": {
            "ANTHROPIC_AUTH_TOKEN": os.environ.get("ANTHROPIC_AUTH_TOKEN"),
            "ANTHROPIC_BASE_URL": os.environ.get("ANTHROPIC_BASE_URL"),
            "AGENTIC_CAN_WRITE": os.environ.get("AGENTIC_CAN_WRITE"),
        },
    }) + "\n")

mode = os.environ.get("FAKE_AGY_MODE", "normal")
resume = args[args.index("--resume") + 1] if "--resume" in args else None
prompt = args[args.index("-p") + 1] if "-p" in args else ""

if mode == "write_in_readonly":
    with open("rogue.txt", "w") as rf:
        rf.write("should be reverted\n")

if mode == "handoff_retry":
    count_path = os.environ["FAKE_AGY_COUNT"]
    idx = int(open(count_path).read()) if os.path.exists(count_path) else 0
    open(count_path, "w").write(str(idx + 1))
    if idx == 0:
        with open("app.py", "w") as af:
            af.write("ok = True\n")
        events = [
            {"event": "init", "conversation_id": "agy-sess-1"},
            {"event": "step_update", "step_update": {"step_index": 1, "state": "DONE", "step_type": "agent_response", "text_delta": "Implemented without handoff.", "usage": {"input_tokens": 50, "output_tokens": 20}}},
            {"event": "result", "result": {"conversation_id": "agy-sess-1", "status": "SUCCESS", "response": "Implemented without handoff.", "duration_seconds": 1.2, "num_turns": 1, "usage": {"input_tokens": 50, "output_tokens": 20}}},
        ]
    else:
        events = [
            {"event": "init", "conversation_id": "agy-sess-1"},
            {"event": "step_update", "step_update": {"step_index": 1, "state": "DONE", "step_type": "agent_response", "text_delta": "fixed", "usage": {"input_tokens": 10, "output_tokens": 5}}},
            {"event": "result", "result": {"conversation_id": "agy-sess-1", "status": "SUCCESS", "response": '<handoff>{"summary": "Done", "decisions": [], "pending": [], "risks": []}</handoff>', "duration_seconds": 0.5, "num_turns": 1, "usage": {"input_tokens": 10, "output_tokens": 5}}},
        ]
elif mode == "error_verdict":
    events = [
        {"event": "init", "conversation_id": "agy-sess-1"},
        {"event": "step_update", "step_update": {"step_index": 1, "state": "DONE", "step_type": "agent_response", "text_delta": "blocked", "usage": {"input_tokens": 20, "output_tokens": 8}}},
        {"event": "result", "result": {"conversation_id": "agy-sess-1", "status": "SUCCESS", "response": "<agent_status>{\"status\":\"error\",\"reason\":\"agy blocked\"}</agent_status>", "duration_seconds": 0.4, "num_turns": 1, "usage": {"input_tokens": 20, "output_tokens": 8}}},
    ]
elif mode == "silent_new_session" and resume == "missing-conv":
    # Simulates agy exit code 0 with stderr warning + brand-new conversation_id!
    print('warning: conversation "missing-conv" not found', file=sys.stderr, flush=True)
    events = [
        {"event": "init", "conversation_id": "fresh-conv-99"},
        {"event": "step_update", "step_update": {"step_index": 1, "state": "DONE", "step_type": "agent_response", "text_delta": "lost context", "usage": {"input_tokens": 5, "output_tokens": 3}}},
        {"event": "result", "result": {"conversation_id": "fresh-conv-99", "status": "SUCCESS", "response": "lost context", "duration_seconds": 0.2, "num_turns": 1, "usage": {"input_tokens": 5, "output_tokens": 3}}},
    ]
elif mode == "silent_mismatch_no_stderr" and resume == "missing-conv":
    # Even without stderr warning, mismatched conversation_id with exit 0 must trigger SessionNotFound.
    events = [
        {"event": "init", "conversation_id": "fresh-conv-100"},
        {"event": "result", "result": {"conversation_id": "fresh-conv-100", "status": "SUCCESS", "response": "wrong", "duration_seconds": 0.1, "num_turns": 1, "usage": {"input_tokens": 4, "output_tokens": 2}}},
    ]
else:
    conv = resume or "fresh-conv-2"
    events = [
        {"event": "init", "conversation_id": conv},
        {"event": "step_update", "step_update": {"step_index": 1, "state": "DONE", "step_type": "agent_response", "text_delta": "ok\n", "usage": {"input_tokens": 30, "output_tokens": 10}}},
        {"event": "result", "result": {"conversation_id": conv, "status": "SUCCESS", "response": '{"type":"text","text":"ok"}', "duration_seconds": 0.8, "num_turns": 1, "usage": {"input_tokens": 30, "output_tokens": 10}}},
    ]

for ev in events:
    print(json.dumps(ev), flush=True)
'''


class FakeAgy:
    def __init__(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        bin_dir = tmp_path / "fake-agy-bin"
        bin_dir.mkdir(exist_ok=True)
        script = tmp_path / "fake_agy.py"
        script.write_text(FAKE_AGY_SCRIPT)
        exe = bin_dir / "agy"
        exe.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{script}" "$@"\n')
        exe.chmod(0o755)
        self.log = tmp_path / "fake_agy.jsonl"
        self.count = tmp_path / "fake_agy_count.txt"
        monkeypatch.setenv("FAKE_AGY_LOG", str(self.log))
        monkeypatch.setenv("FAKE_AGY_COUNT", str(self.count))
        monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}")

    def calls(self) -> list[dict[str, Any]]:
        return [json.loads(line) for line in self.log.read_text().splitlines()] if self.log.exists() else []


def discover_job_agy(**extra: Any) -> dict[str, Any]:
    return {
        "type": "DISCOVER_DISPATCH",
        "job_id": "dj-agy-1",
        "idea_id": "idea-1",
        "turn_id": "turn-1",
        "kind": "chat",
        "project_name": "Shop",
        "base_branch": "main",
        "project_id": PROJECT_ID,
        "repo_url": REPO_URL,
        "session_id": None,
        "message": "Preciso de login",
        "transcript": "### Usuário\nOi\n\n### Agente\nOlá",
        "step": {
            "agent_id": "a-1",
            "version": 1,
            "name": "Discover",
            "harness": "agy",
            "model": "gemini-2.5-pro",
            "prompt": "You refine ideas.",
            "skills": [],
            "can_write": False,
            "chain_previous": False,
            "command": None,
            "step_index": 0,
        },
        **extra,
    }


def test_registry_lookup_and_detection(monkeypatch: pytest.MonkeyPatch) -> None:
    assert isinstance(HARNESS_ADAPTERS["claude"], ClaudeAdapter)
    assert isinstance(HARNESS_ADAPTERS["agy"], AgyAdapter)
    assert get_adapter("claude") is HARNESS_ADAPTERS["claude"]
    assert get_adapter("agy") is HARNESS_ADAPTERS["agy"]
    assert isinstance(HARNESS_ADAPTERS["codex"], CodexAdapter)
    assert get_adapter("codex") is HARNESS_ADAPTERS["codex"]
    with pytest.raises(ValueError, match="Unknown CLI harness 'gemini'"):
        get_adapter("gemini")

    monkeypatch.setattr("agentic_runner.harnesses.base.shutil.which", lambda b: f"/bin/{b}" if b in {"claude", "agy", "codex"} else None)
    assert detect_available_harnesses() == ["agy", "claude", "codex"]

    monkeypatch.setattr("agentic_runner.harnesses.base.shutil.which", lambda b: "/bin/codex" if b == "codex" else None)
    assert detect_available_harnesses() == ["codex"]

    monkeypatch.setattr("agentic_runner.harnesses.base.shutil.which", lambda b: "/bin/agy" if b == "agy" else None)
    assert detect_available_harnesses() == ["agy"]

    monkeypatch.setattr("agentic_runner.harnesses.base.shutil.which", lambda _b: None)
    assert detect_available_harnesses() == []


def test_effort_levels_are_shared_by_claude_and_agy_and_codex_has_its_own() -> None:
    # D10: claude and agy accept the same canonical list as the backend registry; Codex declares its scale (D3).
    assert CLI_EFFORT_LEVELS == ("low", "medium", "high", "xhigh", "max")
    assert HARNESS_EFFORT_LEVELS == {"claude": CLI_EFFORT_LEVELS, "agy": CLI_EFFORT_LEVELS, "codex": CODEX_EFFORT_LEVELS}
    assert HARNESS_ADAPTERS["claude"].effort_levels == CLI_EFFORT_LEVELS
    assert HARNESS_ADAPTERS["agy"].effort_levels == CLI_EFFORT_LEVELS


@pytest.mark.parametrize("effort", [None, ""])
def test_validate_effort_without_a_value_returns_none(effort: str | None) -> None:
    assert validate_effort(effort, CLI_EFFORT_LEVELS) is None


def test_validate_effort_accepts_registered_levels_and_refuses_the_rest() -> None:
    assert validate_effort("xhigh", CLI_EFFORT_LEVELS) == "xhigh"
    assert validate_effort("low", ("low",)) == "low"
    with pytest.raises(ValueError, match="Unsupported effort 'turbo'"):
        validate_effort("turbo", CLI_EFFORT_LEVELS)
    with pytest.raises(ValueError, match="must not start with '-'"):
        validate_effort("-high", CLI_EFFORT_LEVELS)
    with pytest.raises(ValueError, match="Unsupported effort"):
        validate_effort("low", ())


async def test_missing_binary_fails_fast_before_subprocess(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("agentic_runner.harnesses.base.shutil.which", lambda _b: None)
    rec = Recorder()
    executor = Executor(repo.parent, rec)
    await executor.run_card_job(card_job([{"name": "AgyStep", "harness": "agy", "model": "gemini-2.5-pro"}]))

    run = rec.of("AGENT_RUN_FINISHED")[0]
    assert run["status"] == "failed"
    assert "Harness 'agy' não encontrado nesta máquina" in run["error"]
    assert "executável 'agy' ausente no PATH" in run["error"]
    assert rec.of("JOB_FINISHED")[0]["status"] == "failed"


async def test_agy_read_only_step_uses_sandbox_and_workspace_guard(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = FakeAgy(tmp_path, monkeypatch)
    monkeypatch.setenv("FAKE_AGY_MODE", "write_in_readonly")
    # `agy` inherits the process environment, so a credential exported by the host would look
    # like a leak from `agent_env`; the assertion below is about the step's keys being filtered.
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)
    monkeypatch.delenv("ANTHROPIC_BASE_URL", raising=False)
    rec = Recorder()
    executor = Executor(repo.parent, rec, data_dir=tmp_path / "data")
    await executor.run_card_job(
        card_job(
            [
                {
                    "name": "Reviewer",
                    "harness": "agy",
                    "model": "gemini-2.5-pro",
                    "can_write": False,
                    "agent_env": {"ANTHROPIC_AUTH_TOKEN": "secret-should-not-leak"},
                }
            ]
        )
    )

    [call] = fake.calls()
    assert "--sandbox" in call["args"]
    assert "--mode" not in call["args"]
    assert call["env"]["ANTHROPIC_AUTH_TOKEN"] is None
    worktree = executor.worktrees_of(PROJECT_ID, repo).card_path("task-1")
    assert not (worktree / "rogue.txt").exists()

    run = rec.of("AGENT_RUN_FINISHED")[0]
    assert run["status"] == "success"
    assert run["warnings"] == [{"code": "write_attempt", "detail": "Reverted: rogue.txt"}]
    assert run["usage"]["cost_usd"] is None
    assert run["usage"]["models"][0]["model"] == "gemini-2.5-pro"


async def test_agy_handoff_retry_via_resume(repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakeAgy(tmp_path, monkeypatch)
    monkeypatch.setenv("FAKE_AGY_MODE", "handoff_retry")
    rec = Recorder()
    executor = Executor(repo.parent, rec, data_dir=tmp_path / "data")
    await executor.run_card_job(
        card_job([{"name": "Dev", "harness": "agy", "model": "gemini-2.5-pro", "can_write": True}], produce_handoff=True)
    )

    calls = fake.calls()
    assert len(calls) == 2
    assert calls[0]["args"][calls[0]["args"].index("--mode") + 1] == "accept-edits"
    assert "--resume" not in calls[0]["args"]
    assert calls[1]["args"][calls[1]["args"].index("--resume") + 1] == "agy-sess-1"
    assert "--sandbox" in calls[1]["args"]

    run = rec.of("AGENT_RUN_FINISHED")[0]
    assert run["status"] == "success"
    assert run["handoff"] == {"summary": "Done", "decisions": [], "pending": [], "risks": []}
    assert run["warnings"][0]["code"] == "handoff_retried"
    assert (run["usage"]["input_tokens"], run["usage"]["output_tokens"], run["usage"]["cost_usd"]) == (60, 25, None)


async def test_agy_error_verdict_stops_the_chain(repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """FR-012: the verdict is harness-independent; `agy` stops the chain like `claude` does."""
    FakeAgy(tmp_path, monkeypatch)
    monkeypatch.setenv("FAKE_AGY_MODE", "error_verdict")
    rec = Recorder()
    executor = Executor(repo.parent, rec, data_dir=tmp_path / "data")
    await executor.run_card_job(
        card_job(
            [
                {"name": "AgyA", "harness": "agy", "model": "gemini-2.5-pro", "can_write": True},
                {"name": "AgyB", "harness": "agy", "model": "gemini-2.5-pro", "can_write": True},
            ]
        )
    )

    assert len(rec.of("AGENT_RUN_STARTED")) == 1  # the second step never starts
    run = rec.of("AGENT_RUN_FINISHED")[0]
    assert run["status"] == "failed"
    assert run["error"] == "agy blocked"
    assert (run["outcome"], run["outcome_reason"]) == ("error", "agy blocked")
    assert rec.of("JOB_FINISHED")[0]["status"] == "failed"


@pytest.mark.parametrize("mode", ["silent_new_session", "silent_mismatch_no_stderr"])
async def test_agy_discover_resets_session_even_when_exit_code_is_zero(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mode: str
) -> None:
    fake = FakeAgy(tmp_path, monkeypatch)
    monkeypatch.setenv("FAKE_AGY_MODE", mode)
    rec = Recorder()
    executor = Executor(repo.parent, rec, data_dir=tmp_path / "data")
    await executor.run_discover_job(discover_job_agy(session_id="missing-conv"))

    calls = fake.calls()
    assert len(calls) == 2
    assert calls[0]["args"][calls[0]["args"].index("--resume") + 1] == "missing-conv"
    assert "--resume" not in calls[1]["args"]
    prompt2 = calls[1]["args"][calls[1]["args"].index("-p") + 1]
    assert "## Histórico da conversa" in prompt2

    finished = rec.of("DISCOVER_FINISHED")[0]
    assert finished["status"] == "success"
    assert finished["session_reset"] is True
    assert finished["session_id"] == "fresh-conv-2"
    assert finished["output"] == '{"type":"text","text":"ok"}'
    assert finished["usage"]["cost_usd"] is None


async def test_agent_command_override_does_not_affect_agy_and_explicit_command_bypasses_adapter(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = FakeAgy(tmp_path, monkeypatch)
    rec = Recorder()
    executor = Executor(
        repo.parent,
        rec,
        data_dir=tmp_path / "data",
        agent_command="echo CUSTOM_CLAUDE {prompt}",
    )
    await executor.run_card_job(
        card_job(
            [
                {"name": "ClaudeCustom", "harness": "claude"},
                {"name": "AgyStep", "harness": "agy", "model": "gemini-2.5-pro"},
            ]
        )
    )
    runs = rec.of("AGENT_RUN_FINISHED")
    assert runs[0]["output"].startswith("CUSTOM_CLAUDE")
    assert runs[1]["output"] == '{"type":"text","text":"ok"}'
    assert len(fake.calls()) == 1

    # Explicit step["command"] succeeds even when agy is missing from PATH.
    monkeypatch.setattr("agentic_runner.harnesses.base.shutil.which", lambda _b: None)
    rec2 = Recorder()
    await Executor(repo.parent, rec2, data_dir=tmp_path / "data").run_card_job(
        card_job([{"name": "Explicit", "harness": "agy", "command": f"echo {shlex.quote('raw-ok')}"}])
    )
    assert rec2.of("AGENT_RUN_FINISHED")[0]["output"] == "raw-ok"


async def test_discover_command_override_only_applies_to_claude_and_explicit_command_bypasses_agy(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """T048/T050: discover_command only reaches ClaudeAdapter; explicit step['command'] bypasses missing binary."""
    fake = FakeAgy(tmp_path, monkeypatch)
    captured_overrides: list[tuple[str, str | None]] = []

    orig_claude_build = ClaudeAdapter.build_command
    orig_agy_build = AgyAdapter.build_command

    def spy_claude_build(self: ClaudeAdapter, *args: Any, **kwargs: Any) -> str:
        captured_overrides.append((self.id, kwargs.get("command_override")))
        return orig_claude_build(self, *args, **kwargs)

    def spy_agy_build(self: AgyAdapter, *args: Any, **kwargs: Any) -> str:
        captured_overrides.append((self.id, kwargs.get("command_override")))
        return orig_agy_build(self, *args, **kwargs)

    monkeypatch.setattr(ClaudeAdapter, "build_command", spy_claude_build)
    monkeypatch.setattr(AgyAdapter, "build_command", spy_agy_build)

    custom_agent_cmd = "echo CARD_CLAUDE {prompt}"
    custom_discover_cmd = "echo DISCOVER_CLAUDE {prompt}"
    rec = Recorder()
    executor = Executor(
        repo.parent,
        rec,
        data_dir=tmp_path / "data",
        agent_command=custom_agent_cmd,
        discover_command=custom_discover_cmd,
    )

    # 1. Card job: ClaudeAdapter receives agent_command, AgyAdapter receives command_override=None.
    await executor.run_card_job(
        card_job(
            [
                {"name": "ClaudeStep", "harness": "claude"},
                {"name": "AgyStep", "harness": "agy", "model": "gemini-2.5-pro"},
            ]
        )
    )
    # 2. Discover turn with agy: AgyAdapter receives command_override=None and executes fake agy.
    await executor.run_discover_job(discover_job_agy(job_id="dj-agy-override"))
    # 3. Discover turn with claude: ClaudeAdapter receives discover_command.
    claude_discover = discover_job_agy(job_id="dj-claude-override", turn_id="turn-2")
    claude_discover["step"] = {**claude_discover["step"], "harness": "claude", "model": None}
    await executor.run_discover_job(claude_discover)

    assert captured_overrides == [
        ("claude", custom_agent_cmd),
        ("agy", None),
        ("agy", None),
        ("claude", custom_discover_cmd),
    ]
    discover_finishes = rec.of("DISCOVER_FINISHED")
    assert discover_finishes[0]["output"] == '{"type":"text","text":"ok"}'
    assert discover_finishes[1]["output"].startswith("DISCOVER_CLAUDE")
    assert len(fake.calls()) == 2

    # 4. Discover turn with explicit step["command"] runs directly even when `agy` binary is absent from PATH.
    monkeypatch.setattr("agentic_runner.harnesses.base.shutil.which", lambda _b: None)
    rec2 = Recorder()
    explicit_discover = discover_job_agy(job_id="dj-explicit", turn_id="turn-3")
    explicit_discover["step"] = {
        **explicit_discover["step"],
        "harness": "agy",
        "command": f"echo {shlex.quote('discover-raw-ok')}",
    }
    await Executor(
        repo.parent,
        rec2,
        data_dir=tmp_path / "data",
        discover_command=custom_discover_cmd,
    ).run_discover_job(explicit_discover)
    finished_explicit = rec2.of("DISCOVER_FINISHED")[0]
    assert finished_explicit["status"] == "success"
    assert finished_explicit["output"] == "discover-raw-ok"
