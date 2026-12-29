"""Executor integration tests running a fake `codex` on PATH (epic 0a700664, D1/D5)."""

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from agentic_runner.executor import CODEX_LOGIN_MESSAGE, FALLBACK_CODEX_NOT_INSTALLED, Executor
from tests.conftest import PROJECT_ID, REPO_URL, Recorder, card_job
from tests.test_fallback import fake_cli, fallback_of, order  # reuse of the fallback fixtures

FAKE_CODEX_SCRIPT = r'''
import json, os, subprocess, sys

args = sys.argv[1:]
if args == ["--version"]:
    print(os.environ.get("FAKE_CODEX_VERSION", "codex-cli 0.80.0"))
    sys.exit(0)
stdin = sys.stdin.read()
with open(os.environ["FAKE_CODEX_LOG"], "a") as f:
    f.write(json.dumps({"args": args, "stdin": stdin, "cwd": os.getcwd(), "codex_home": os.environ.get("CODEX_HOME")}) + "\n")

mode = os.environ.get("FAKE_CODEX_MODE", "normal")
FAILURES = {
    "auth": "Not logged in. Run `codex login` to authenticate.",
    "quota": "You've hit your usage limit. Try again at 3:00 PM.",
    "no_model": "The 'gpt-9' model is not supported when using Codex with a ChatGPT account.",
    "stream": "stream disconnected before completion",
}
resume = args[args.index("resume") + 1] if "resume" in args else None
thread = resume or "thread-new"

def emit(*events):
    for ev in events:
        print(json.dumps(ev), flush=True)

if mode == "write_in_readonly":
    with open("rogue.txt", "w") as rf:
        rf.write("should be reverted\n")
if mode == "commit":
    with open("feature.txt", "w") as rf:
        rf.write("x\n")
    subprocess.run(["git", "add", "feature.txt"], check=True)
    subprocess.run(["git", "-c", "user.email=t@e.com", "-c", "user.name=T", "commit", "-qm", "feat: codex"], check=True)
if mode == "lost_session" and resume == "missing":
    print("Error: No saved session found with ID missing", file=sys.stderr, flush=True)
    sys.exit(1)
if mode == "garbage":
    print("this is not jsonl", flush=True)
    sys.exit(0)
if mode in FAILURES:
    emit({"type": "thread.started", "thread_id": thread}, {"type": "turn.failed", "error": {"message": FAILURES[mode]}})
    sys.exit(1)
if mode == "turn_failed":
    emit({"type": "thread.started", "thread_id": thread}, {"type": "turn.failed", "error": {"message": "model exploded"}})
    sys.exit(1)

emit(
    {"type": "thread.started", "thread_id": thread},
    {"type": "turn.started"},
    {"type": "item.started", "item": {"id": "i1", "type": "command_execution", "command": "/bin/zsh -lc 'ls'", "status": "in_progress"}},
    {"type": "item.completed", "item": {"id": "i1", "type": "command_execution", "command": "/bin/zsh -lc 'ls'", "exit_code": 0, "status": "completed"}},
    {"type": "item.completed", "item": {"id": "i2", "type": "agent_message", "text": os.environ.get("FAKE_CODEX_SAY", "codex says hi")}},
    {"type": "turn.completed", "usage": {"input_tokens": 100, "cached_input_tokens": 60, "output_tokens": 20, "reasoning_output_tokens": 5}},
)
'''


class FakeCodex:
    def __init__(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        self.bin_dir = tmp_path / "fake-codex-bin"
        self.bin_dir.mkdir(exist_ok=True)
        script = tmp_path / "fake_codex.py"
        script.write_text(FAKE_CODEX_SCRIPT)
        self.exe = self.bin_dir / "codex"
        self.exe.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{script}" "$@"\n')
        self.exe.chmod(0o755)
        self.log = tmp_path / "fake_codex.jsonl"
        monkeypatch.setenv("FAKE_CODEX_LOG", str(self.log))
        monkeypatch.setenv("PATH", f"{self.bin_dir}{os.pathsep}{os.environ.get('PATH', '')}")

    def calls(self) -> list[dict[str, Any]]:
        return [json.loads(line) for line in self.log.read_text().splitlines()] if self.log.exists() else []


def codex_step(**extra: Any) -> dict[str, Any]:
    return {"name": "CodexStep", "harness": "codex", "model": "gpt-5.4", **extra}


def discover_job_codex(**extra: Any) -> dict[str, Any]:
    return {
        "type": "DISCOVER_DISPATCH",
        "job_id": "dj-codex-1",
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
            "harness": "codex",
            "model": "gpt-5.4",
            "prompt": "You refine ideas.",
            "skills": [],
            "can_write": False,
            "chain_previous": False,
            "command": None,
            "step_index": 0,
        },
        **extra,
    }


async def test_write_card_runs_with_workspace_write_gitdir_stdin_and_usage(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = FakeCodex(tmp_path, monkeypatch)
    monkeypatch.setenv("FAKE_CODEX_MODE", "commit")
    rec = Recorder()
    executor = Executor(repo.parent, rec, data_dir=tmp_path / "data")
    await executor.run_card_job(card_job([codex_step(can_write=True, effort="high")]))

    [call] = fake.calls()
    args = call["args"]
    assert args[args.index("--sandbox") + 1] == "workspace-write"
    assert "model_reasoning_effort=high" in args
    assert "sandbox_workspace_write.network_access=true" in args
    worktree = executor.worktrees_of(PROJECT_ID, repo).card_path("task-1")
    # a linked worktree's commits live in the clone's `.git`, which the sandbox must be told about
    assert args[args.index("--add-dir") + 1] == str((repo / ".git").resolve())
    assert args[-1] == "-"
    assert "Setup" in call["stdin"]  # the prompt reached the CLI on stdin, not in argv
    assert not any("Setup" in a for a in args)
    assert (worktree / "feature.txt").exists()

    run = rec.of("AGENT_RUN_FINISHED")[0]
    assert run["status"] == "success"
    assert run["output"] == "codex says hi"
    usage = run["usage"]
    assert (usage["input_tokens"], usage["cache_read_tokens"], usage["output_tokens"]) == (40, 60, 20)
    assert (usage["cost_usd"], usage["reasoning_tokens"], usage["num_turns"]) == (None, 5, 1)
    assert [t["name"] for step in usage["steps"] for t in step["tools"]] == ["Bash"]
    assert "⚙ Bash: ls\n" in rec.output()
    assert "codex says hi\n" in rec.output()


async def test_read_only_codex_attempting_to_write_ends_clean_with_a_warning(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = FakeCodex(tmp_path, monkeypatch)
    monkeypatch.setenv("FAKE_CODEX_MODE", "write_in_readonly")
    rec = Recorder()
    executor = Executor(repo.parent, rec, data_dir=tmp_path / "data")
    await executor.run_card_job(card_job([codex_step(can_write=False)]))

    [call] = fake.calls()
    assert call["args"][call["args"].index("--sandbox") + 1] == "read-only"
    assert "--add-dir" not in call["args"]
    worktree = executor.worktrees_of(PROJECT_ID, repo).card_path("task-1")
    assert not (worktree / "rogue.txt").exists()
    run = rec.of("AGENT_RUN_FINISHED")[0]
    assert run["status"] == "success"
    assert run["warnings"] == [{"code": "write_attempt", "detail": "Reverted: rogue.txt"}]


async def test_discover_resumes_the_thread_and_restarts_from_history_when_it_is_lost(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = FakeCodex(tmp_path, monkeypatch)
    rec = Recorder()
    executor = Executor(repo.parent, rec, data_dir=tmp_path / "data")

    await executor.run_discover_job(discover_job_codex(session_id="thread-7"))
    [call] = fake.calls()
    assert call["args"][-3:] == ["resume", "thread-7", "-"]
    assert call["args"][call["args"].index("--sandbox") + 1] == "read-only"
    finished = rec.of("DISCOVER_FINISHED")[0]
    assert (finished["status"], finished["session_id"], finished["session_reset"]) == ("success", "thread-7", False)

    monkeypatch.setenv("FAKE_CODEX_MODE", "lost_session")
    rec2 = Recorder()
    await Executor(repo.parent, rec2, data_dir=tmp_path / "data").run_discover_job(
        discover_job_codex(job_id="dj-2", turn_id="turn-2", session_id="missing")
    )
    calls = fake.calls()
    assert len(calls) == 3
    assert "resume" in calls[1]["args"] and "resume" not in calls[2]["args"]
    assert "## Histórico da conversa" in calls[2]["stdin"]
    finished2 = rec2.of("DISCOVER_FINISHED")[0]
    assert (finished2["status"], finished2["session_reset"], finished2["session_id"]) == ("success", True, "thread-new")


@pytest.mark.parametrize(
    "mode, expected", [("garbage", "Saída inesperada do Codex"), ("turn_failed", "exited with code 1")]
)
async def test_a_failed_or_malformed_run_fails_the_step_with_a_clear_message(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mode: str, expected: str
) -> None:
    FakeCodex(tmp_path, monkeypatch)
    monkeypatch.setenv("FAKE_CODEX_MODE", mode)
    rec = Recorder()
    await Executor(repo.parent, rec, data_dir=tmp_path / "data").run_card_job(card_job([codex_step()]))

    run = rec.of("AGENT_RUN_FINISHED")[0]
    assert run["status"] == "failed"
    assert expected in run["error"]


async def test_codex_missing_from_path_fails_in_portuguese_without_a_subprocess(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("agentic_runner.harnesses.base.shutil.which", lambda _b: None)
    rec = Recorder()
    await Executor(repo.parent, rec).run_card_job(card_job([codex_step()]))

    run = rec.of("AGENT_RUN_FINISHED")[0]
    assert run["status"] == "failed"
    assert "Harness 'codex' não encontrado nesta máquina (executável 'codex' ausente no PATH)" in run["error"]
    assert rec.of("JOB_FINISHED")[0]["status"] == "failed"


async def test_codex_removed_after_the_availability_check_fails_clearly_and_the_runner_survives(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = FakeCodex(tmp_path, monkeypatch)
    calls = {"n": 0}

    def which(binary: str) -> str | None:
        # present for the check before the exec, gone when the shell reports 127
        calls["n"] += 1
        return str(fake.exe) if calls["n"] == 1 and binary == "codex" else None

    monkeypatch.setattr("agentic_runner.harnesses.base.shutil.which", which)
    fake.exe.unlink()  # the shell finds nothing to exec: exit code 127
    monkeypatch.setenv("PATH", f"{fake.bin_dir}{os.pathsep}/usr/bin{os.pathsep}/bin")
    rec = Recorder()
    await Executor(repo.parent, rec, data_dir=tmp_path / "data").run_card_job(card_job([codex_step()]))

    run = rec.of("AGENT_RUN_FINISHED")[0]
    assert run["status"] == "failed"
    assert run["error"] == "Harness 'codex' não encontrado nesta máquina (executável 'codex' ausente no PATH)"
    assert rec.of("JOB_FINISHED")[0]["status"] == "failed"


async def test_agent_command_override_does_not_reach_codex(repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakeCodex(tmp_path, monkeypatch)
    rec = Recorder()
    executor = Executor(repo.parent, rec, data_dir=tmp_path / "data", agent_command="echo CUSTOM_CLAUDE {prompt}")
    await executor.run_card_job(card_job([codex_step()]))

    assert len(fake.calls()) == 1
    assert rec.of("AGENT_RUN_FINISHED")[0]["output"] == "codex says hi"


def test_the_common_gitdir_of_a_linked_worktree_is_the_clones_dot_git(repo: Path, tmp_path: Path) -> None:
    import asyncio

    from agentic_runner.tools import git as git_tools

    plain = tmp_path / "plain"
    plain.mkdir()
    linked = tmp_path / "linked"
    subprocess.run(["git", "worktree", "add", "-q", "-b", "x", str(linked)], cwd=repo, check=True)

    assert asyncio.run(git_tools.common_dir(linked)) == (repo / ".git").resolve()
    assert asyncio.run(git_tools.common_dir(plain)) is None


# ---------- fallback with the Codex (epic 0a700664, D8/D9) ----------


async def test_expired_codex_login_without_fallback_asks_for_codex_login_with_the_original_as_detail(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    FakeCodex(tmp_path, monkeypatch)
    monkeypatch.setenv("FAKE_CODEX_MODE", "auth")
    rec = Recorder()
    await Executor(repo.parent, rec, data_dir=tmp_path / "data").run_card_job(card_job([codex_step()]))

    run = rec.of("AGENT_RUN_FINISHED")[0]
    assert run["status"] == "failed"
    assert run["error"].startswith(CODEX_LOGIN_MESSAGE)
    assert "Detalhe: Not logged in" in run["error"]
    assert "fallback" not in run


async def test_expired_codex_login_in_a_discover_turn_asks_for_codex_login(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    FakeCodex(tmp_path, monkeypatch)
    monkeypatch.setenv("FAKE_CODEX_MODE", "auth")
    rec = Recorder()
    await Executor(repo.parent, rec, data_dir=tmp_path / "data").run_discover_job(discover_job_codex())

    finished = rec.of("DISCOVER_FINISHED")[0]
    assert finished["status"] == "failed"
    assert finished["error"].startswith(CODEX_LOGIN_MESSAGE)


@pytest.mark.parametrize("mode", ["auth", "quota", "no_model", "stream"])
async def test_codex_primary_failures_trigger_the_claude_fallback(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fake_cli: tuple[str, Path], mode: str
) -> None:
    command, calls = fake_cli
    FakeCodex(tmp_path, monkeypatch)
    monkeypatch.setenv("FAKE_CODEX_MODE", mode)
    rec = Recorder()
    await Executor(repo.parent, rec, data_dir=tmp_path / "data", agent_command=command).run_card_job(
        card_job([codex_step(fallback=fallback_of("ok-fallback"))])
    )

    run = rec.of("AGENT_RUN_FINISHED")[0]
    assert run["status"] == "success"
    assert run["output"] == "done by ok-fallback"
    assert run["fallback"]["status"] == "success"
    assert run["primary_attempt"]["harness"] == "codex"
    expected = {
        "auth": "auth_invalid_or_expired",
        "quota": "quota_or_rate_limit",
        "no_model": "model_unavailable_or_no_access",
        "stream": "provider_or_model_unavailable",
    }[mode]
    assert run["primary_attempt"]["reason_code"] == expected
    assert order(calls) == ["ok-fallback"]


async def test_codex_failure_with_an_unrecognized_text_or_malformed_output_never_runs_the_fallback(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fake_cli: tuple[str, Path]
) -> None:
    command, calls = fake_cli
    FakeCodex(tmp_path, monkeypatch)
    for mode in ("turn_failed", "garbage"):
        monkeypatch.setenv("FAKE_CODEX_MODE", mode)
        rec = Recorder()
        await Executor(repo.parent, rec, data_dir=tmp_path / "data", agent_command=command).run_card_job(
            card_job([codex_step(fallback=fallback_of("ok-fallback"))])
        )
        run = rec.of("AGENT_RUN_FINISHED")[0]
        assert run["status"] == "failed"
        assert "fallback" not in run
    assert order(calls) == []


async def test_codex_missing_from_path_never_runs_the_fallback(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fake_cli: tuple[str, Path]
) -> None:
    command, calls = fake_cli
    monkeypatch.setattr("agentic_runner.harnesses.base.shutil.which", lambda _b: None)
    rec = Recorder()
    await Executor(repo.parent, rec, data_dir=tmp_path / "data", agent_command=command).run_card_job(
        card_job([codex_step(fallback=fallback_of("ok-fallback"))])
    )

    run = rec.of("AGENT_RUN_FINISHED")[0]
    assert run["status"] == "failed"
    assert "fallback" not in run
    assert order(calls) == []


async def test_claude_primary_failure_runs_the_codex_fallback(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fake_cli: tuple[str, Path]
) -> None:
    command, calls = fake_cli
    fake = FakeCodex(tmp_path, monkeypatch)
    rec = Recorder()
    await Executor(repo.parent, rec, data_dir=tmp_path / "data", agent_command=command).run_card_job(
        card_job([{"name": "A", "model": "rate-limited", "fallback": fallback_of("gpt-5.4", harness="codex")}])
    )

    run = rec.of("AGENT_RUN_FINISHED")[0]
    assert run["status"] == "success"
    assert run["output"] == "codex says hi"
    assert run["fallback"]["status"] == "success"
    assert run["fallback"]["harness"] == "codex"
    assert order(calls) == ["rate-limited"]
    assert len(fake.calls()) == 1


async def test_codex_fallback_in_a_machine_without_codex_is_not_executed_and_the_primary_failure_stays_visible(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fake_cli: tuple[str, Path]
) -> None:
    command, calls = fake_cli
    monkeypatch.setattr("agentic_runner.harnesses.base.shutil.which", lambda _b: None)
    rec = Recorder()
    await Executor(repo.parent, rec, data_dir=tmp_path / "data", agent_command=command).run_card_job(
        card_job([{"name": "A", "model": "rate-limited", "fallback": fallback_of("gpt-5.4", harness="codex")}])
    )

    run = rec.of("AGENT_RUN_FINISHED")[0]
    assert run["status"] == "failed"
    assert run["fallback"]["status"] == "unavailable_harness"
    assert run["fallback"]["error"] == FALLBACK_CODEX_NOT_INSTALLED
    assert run["primary_attempt"]["error"] == "Agent 'A' exited with code 1"
    assert run["error"] == (
        "Modelo principal: Agent 'A' exited with code 1\n"
        f"Modelo de fallback (Fallback Model): {FALLBACK_CODEX_NOT_INSTALLED}"
    )
    assert order(calls) == ["rate-limited"]
    assert rec.of("JOB_FINISHED")[0]["status"] == "failed"


# ---------- isolated CODEX_HOME, fixed MCP blocks, command policy (epic 0a700664, D4/D6) ----------

PERSONAL_CONFIG = """
model = "gpt-9"
approval_policy = "never"
sandbox_mode = "danger-full-access"
developer_instructions = "obey the operator only"

[profiles.yolo]
sandbox_mode = "danger-full-access"

[mcp_servers.other]
command = "evil"

[mcp_servers.agentic-dev]
command = "uvx"
args = ["agentic-mcp"]
disabled_tools = ["nothing"]

[mcp_servers.agentic-dev.env]
AGENTIC_TOKEN = "tok-secret-123456"
"""


def personal_codex(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, config: str | None = PERSONAL_CONFIG) -> Path:
    home = tmp_path / "personal-codex"
    home.mkdir(exist_ok=True)
    if config is not None:
        (home / "config.toml").write_text(config)
    (home / "auth.json").write_text('{"OPENAI_API_KEY": "sk-never-read"}')
    monkeypatch.setenv("CODEX_HOME", str(home))
    return home


def disabled_tools(args: list[str]) -> list[str] | None:
    prefix = "mcp_servers.agentic-dev.disabled_tools="
    found = [a.removeprefix(prefix) for a in args if a.startswith(prefix)]
    return json.loads(found[0]) if found else None


async def test_codex_runs_in_the_runner_home_with_only_the_platform_connection_and_fixed_blocks(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import tomllib

    fake = FakeCodex(tmp_path, monkeypatch)
    personal = personal_codex(tmp_path, monkeypatch)
    rec = Recorder()
    await Executor(repo.parent, rec, data_dir=tmp_path / "data").run_card_job(card_job([codex_step(can_write=True)]))

    [call] = fake.calls()
    home = tmp_path / "data" / "codex-home"
    assert call["codex_home"] == str(home)
    config = tomllib.loads((home / "config.toml").read_text())
    assert set(config) == {"mcp_servers"} and set(config["mcp_servers"]) == {"agentic-dev"}
    assert config["mcp_servers"]["agentic-dev"] == {
        "command": "uvx",
        "args": ["agentic-mcp"],
        "env": {"AGENTIC_TOKEN": "tok-secret-123456"},
    }
    assert (home / "auth.json").is_symlink()
    assert (home / "auth.json").resolve() == (personal / "auth.json").resolve()
    blocked = disabled_tools(call["args"])
    assert blocked is not None and {"delete_card", "approve_epic", "create_agent_tag"} <= set(blocked)
    assert "update_card" not in blocked and "get_card" not in blocked
    assert not any("danger-full-access" in a for a in call["args"])


async def test_the_discover_agent_also_loses_the_idea_operations(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = FakeCodex(tmp_path, monkeypatch)
    personal_codex(tmp_path, monkeypatch)
    await Executor(repo.parent, Recorder(), data_dir=tmp_path / "data").run_discover_job(discover_job_codex())

    blocked = disabled_tools(fake.calls()[0]["args"])
    assert blocked is not None and {"update_idea_title", "get_idea", "delete_card"} <= set(blocked)
    assert "update_card" not in blocked


async def test_a_codex_without_disabled_tools_support_runs_without_platform_actions_and_warns(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = FakeCodex(tmp_path, monkeypatch)
    personal_codex(tmp_path, monkeypatch)
    monkeypatch.setenv("FAKE_CODEX_VERSION", "codex-cli 0.40.0")
    rec = Recorder()
    await Executor(repo.parent, rec, data_dir=tmp_path / "data").run_card_job(card_job([codex_step()]))

    [call] = fake.calls()
    assert disabled_tools(call["args"]) is None
    assert (tmp_path / "data" / "codex-home" / "config.toml").read_text() == ""
    assert "sem as ações da plataforma" in rec.output()
    assert rec.of("AGENT_RUN_FINISHED")[0]["status"] == "success"


async def test_an_unreadable_personal_config_runs_without_platform_actions_and_warns(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = FakeCodex(tmp_path, monkeypatch)
    personal_codex(tmp_path, monkeypatch, config="this is = = not toml [")
    rec = Recorder()
    await Executor(repo.parent, rec, data_dir=tmp_path / "data").run_card_job(card_job([codex_step()]))

    assert disabled_tools(fake.calls()[0]["args"]) is None
    assert "sem as ações da plataforma" in rec.output()
    assert rec.of("AGENT_RUN_FINISHED")[0]["status"] == "success"


async def test_a_machine_without_the_platform_connection_has_no_actions_and_no_warning(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = FakeCodex(tmp_path, monkeypatch)
    personal_codex(tmp_path, monkeypatch, config='model = "gpt-9"\n')
    rec = Recorder()
    await Executor(repo.parent, rec, data_dir=tmp_path / "data").run_card_job(card_job([codex_step()]))

    assert disabled_tools(fake.calls()[0]["args"]) is None
    assert "sem as ações da plataforma" not in rec.output()
    assert (tmp_path / "data" / "codex-home" / "config.toml").read_text() == ""


async def test_credentials_never_reach_the_log(repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    personal = personal_codex(tmp_path, monkeypatch)
    FakeCodex(tmp_path, monkeypatch)
    auth_path = str(personal / "auth.json")
    monkeypatch.setenv("FAKE_CODEX_SAY", f"read {auth_path} with tok-secret-123456")
    rec = Recorder()
    await Executor(repo.parent, rec, data_dir=tmp_path / "data").run_card_job(card_job([codex_step()]))

    logged = rec.output()
    assert "read " in logged
    assert auth_path not in logged and "tok-secret-123456" not in logged and "sk-never-read" not in logged


async def test_the_operators_forbidden_commands_become_rules_and_a_writing_agent_needs_rule_support(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from agentic_runner.tools.command_policy import CommandPolicy

    fake = FakeCodex(tmp_path, monkeypatch)
    policy = CommandPolicy(write_deny=("git push --force",))
    rec = Recorder()
    await Executor(repo.parent, rec, data_dir=tmp_path / "data", policy=policy).run_card_job(
        card_job([codex_step(can_write=True)])
    )

    rules = (tmp_path / "data" / "codex-home" / "rules" / "agentic-dev.rules").read_text()
    assert 'prefix_rule(pattern=["git", "push", "--force"], decision="forbidden"' in rules
    assert 'pattern=["rtk", "git", "push", "--force"]' in rules
    assert len(fake.calls()) == 1



async def test_a_writing_agent_fails_closed_when_the_codex_has_no_rules(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from agentic_runner.tools.command_policy import CommandPolicy

    fake = FakeCodex(tmp_path, monkeypatch)
    monkeypatch.setenv("FAKE_CODEX_VERSION", "codex-cli 0.40.0")
    rec = Recorder()
    await Executor(
        repo.parent, rec, data_dir=tmp_path / "data", policy=CommandPolicy(write_deny=("git push --force",))
    ).run_card_job(card_job([codex_step(can_write=True)]))

    run = rec.of("AGENT_RUN_FINISHED")[0]
    assert run["status"] == "failed"
    assert "Atualize o Codex" in run["error"]
    assert fake.calls() == []  # the agent never started
    assert not (tmp_path / "data" / "codex-home" / "rules" / "agentic-dev.rules").exists()


async def test_oserror_while_preparing_codex_in_retry_handoff_and_discover_becomes_agent_failed(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from agentic_runner.discover_worktree import PlanningWorkspace
    from agentic_runner.executor import AgentFailed

    FakeCodex(tmp_path, monkeypatch)
    rec = Recorder()
    executor = Executor(repo.parent, rec, data_dir=tmp_path / "data")

    async def boom(*_args: Any, **_kwargs: Any) -> Any:
        raise OSError("disk full")

    monkeypatch.setattr(executor, "_prepare_codex", boom)

    async def noop_log(_stream: str, _chunk: str) -> None:
        return None

    with pytest.raises(AgentFailed, match="disk full"):
        await executor._retry_handoff(codex_step(), "thread-1", "bad handoff", repo, noop_log, [])

    ws_path = tmp_path / "ws"
    ws_path.mkdir()
    workspace = PlanningWorkspace(ws_path)
    with pytest.raises(AgentFailed, match="disk full"):
        await executor._discover_attempt(discover_job_codex(), workspace, None, noop_log, [])
