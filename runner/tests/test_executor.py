import asyncio
import json
import os
import shlex
import subprocess
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from agentic_runner.executor import (
    AgentFailed,
    SessionNotFound,
    build_fallback_step,
    redact,
    AGENTIC_MCP_DENIED,
    LEGACY_MCP_DENIED,
    DEFAULT_AGENT_COMMAND,
    DISCOVER_AGENT_COMMAND,
    DISCOVER_MCP_DENIED,
    READ_ONLY_TOOL_FLAGS,
    WRITE_AGENT_INSTRUCTION,
    Executor,
    build_card_prompt as build_card_parts,
    build_discover_prompt,
    build_pr_body,
    discover_repositories,
    render_command,
    render_discover_command,
)
from agentic_runner.handoff import DEFAULT_PRODUCE, build_handoff_instruction

from agentic_runner.job_worktrees import JobWorktrees
from agentic_runner.tools.command_policy import DEFAULT_POLICY, READ_COMMANDS, CommandPolicy
from agentic_runner.verdict import VERDICT_INSTRUCTION
from tests.conftest import OTHER_PROJECT_ID, PROJECT_ID, REPO_URL, Recorder, card_job, epic_job, git

HANDOFF_INSTRUCTION = build_handoff_instruction(DEFAULT_PRODUCE)


async def test_runs_agents_in_order_on_branch_and_streams_logs(repo: Path) -> None:
    rec = Recorder()
    executor = Executor(repo.parent, rec)
    await executor.run_card_job(
        card_job([{"name": "A", "command": "echo first"}, {"name": "B", "command": "echo second >&2"}])
    )
    out = rec.output()
    assert out.index("first") < out.index("second")
    assert any(m["stream"] == "stderr" and m["chunk"] == "second\n" for m in rec.of("LOG_STREAM"))
    finished = rec.of("JOB_FINISHED")[0]
    assert finished["status"] == "success" and finished["task_id"] == "task-1"
    assert finished["commit_hash"]
    # The agents ran on the card's branch in its worktree; the clone stays where it was (SC-001).
    assert git(executor.worktrees_of(PROJECT_ID, repo).card_path("task-1"), "branch", "--show-current").strip() == "feature/abc-setup"
    branch = subprocess.run(["git", "branch", "--show-current"], cwd=repo, capture_output=True, text=True).stdout
    assert branch.strip() == "main"


async def test_reports_each_step_with_its_answer(repo: Path) -> None:
    rec = Recorder()
    await Executor(repo.parent, rec).run_card_job(
        card_job([{"name": "A", "command": "echo first"}, {"name": "B", "command": "echo second"}])
    )
    kinds = [m["type"] for m in rec.messages if m["type"].startswith("AGENT_RUN")]
    assert kinds == ["AGENT_RUN_STARTED", "AGENT_RUN_FINISHED"] * 2
    finished = rec.of("AGENT_RUN_FINISHED")
    assert [(m["step_index"], m["status"], m["output"]) for m in finished] == [(0, "success", "first"), (1, "success", "second")]
    assert all(m["job_id"] == "job-1" and m["warnings"] == [] and m["finished_at"] for m in finished)


async def test_second_agent_does_not_run_after_failure(repo: Path) -> None:
    rec = Recorder()
    await Executor(repo.parent, rec).run_card_job(
        card_job([{"name": "A", "command": "echo boom; exit 3"}, {"name": "B", "command": "echo never"}])
    )
    finished = rec.of("JOB_FINISHED")[0]
    assert finished["status"] == "failed"
    assert "exited with code 3" in finished["error"]
    assert "never" not in rec.output()
    # Step 0 reports its failure; step 1 never starts.
    assert [(m["step_index"], m["status"]) for m in rec.of("AGENT_RUN_FINISHED")] == [(0, "failed")]
    assert [m["step_index"] for m in rec.of("AGENT_RUN_STARTED")] == [0]


async def test_cancel_terminates_process(repo: Path) -> None:
    rec = Recorder()
    executor = Executor(repo.parent, rec)
    executor.submit(card_job([{"name": "Slow", "command": "echo start; touch partial.txt; sleep 30"}]))
    for _ in range(100):
        if "start" in rec.output():
            break
        await asyncio.sleep(0.05)
    assert executor.cancel("job-1")
    for _ in range(100):
        if rec.of("JOB_FINISHED"):
            break
        await asyncio.sleep(0.05)
    assert rec.of("JOB_FINISHED")[0]["status"] == "cancelled"
    assert rec.of("AGENT_RUN_FINISHED")[0]["status"] == "cancelled"
    assert executor.active_jobs == []
    # A cancelled read-only agent leaves nothing behind either.
    assert not (executor.worktrees_of(PROJECT_ID, repo).card_path("task-1") / "partial.txt").exists()


async def wait_for(predicate: Callable[[], object]) -> None:
    for _ in range(200):
        if predicate():
            return
        await asyncio.sleep(0.05)
    raise AssertionError("timed out")

def build_card_prompt(*args: Any, **kwargs: Any) -> str:
    """The card prompt as the agent reads it outside Claude: the fixed part, then the variable one."""
    return build_card_parts(*args, **kwargs).joined()


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


async def test_shutdown_with_cancel_kills_the_agents_and_reports_cancelled(repo: Path, tmp_path: Path) -> None:
    rec = Recorder()
    executor = Executor(repo.parent, rec)
    pid_file = tmp_path / "agent.pid"
    # The agent starts a child of its own: the whole process group must go (tools/process.py).
    executor.submit(card_job([{"name": "Slow", "command": f"sleep 60 & echo $! > {pid_file}; echo start; wait"}]))

    def pid_written() -> bool:
        # `start` alone also matches the runner's own "Agent 'Slow' started", logged before the command runs.
        try:
            return bool(pid_file.read_text().strip())
        except FileNotFoundError:
            return False

    await wait_for(pid_written)
    child = int(pid_file.read_text())
    await asyncio.wait_for(executor.shutdown(cancel=True), 15)
    assert [m["status"] for m in rec.of("JOB_FINISHED")] == ["cancelled"]
    assert executor.active_jobs == [] and executor.described_jobs == []
    await wait_for(lambda: not alive(child))


async def test_shutdown_without_cancel_waits_for_the_jobs(repo: Path) -> None:
    rec = Recorder()
    executor = Executor(repo.parent, rec)
    changes: list[list[str]] = []
    executor.on_jobs_change = lambda: changes.append(executor.active_jobs)
    executor.submit(card_job([{"name": "Short", "command": "echo start; sleep 1; echo done"}]))
    assert [job["kind"] for job in executor.described_jobs] == ["card"]
    assert executor.described_jobs[0]["label"] == "card Setup (coluna doing)"
    await wait_for(lambda: "start" in rec.output())
    await asyncio.wait_for(executor.shutdown(cancel=False), 15)
    assert [m["status"] for m in rec.of("JOB_FINISHED")] == ["success"]
    assert "done" in rec.output()
    # state.json is rewritten when the job starts and when it ends.
    assert changes == [["job-1"], []]


async def test_shutdown_without_cancel_also_waits_for_a_job_submitted_meanwhile(repo: Path) -> None:
    rec = Recorder()
    executor = Executor(repo.parent, rec)
    executor.submit(card_job([{"name": "First", "command": "sleep 0.5"}]))
    waiting = asyncio.create_task(executor.shutdown(cancel=False))
    await asyncio.sleep(0.1)
    # Dispatched before the cloud saw RUNNER_DRAINING: it still runs before the daemon exits.
    executor.submit(card_job([{"name": "Late", "command": "sleep 1"}], task_id="task-2", job_id="job-2", branch_name="feature/late"))
    await asyncio.wait_for(waiting, 15)
    assert sorted(m["job_id"] for m in rec.of("JOB_FINISHED")) == ["job-1", "job-2"]
    assert all(m["status"] == "success" for m in rec.of("JOB_FINISHED"))


async def test_cancelled_job_frees_its_slot_even_if_sending_its_result_blocks(
    repo: Path, caplog: pytest.LogCaptureFixture
) -> None:
    rec = Recorder()

    async def emit(message: dict[str, Any]) -> None:
        await rec(message)
        if message.get("status") == "cancelled":
            await asyncio.Event().wait()  # a half-open WebSocket: the send never completes (AD-160)

    executor = Executor(repo.parent, emit)
    executor.cancel_emit_timeout = 0.2
    executor.submit(card_job([{"name": "Slow", "command": "echo start; sleep 30"}]))
    await wait_for(lambda: "start" in rec.output())
    assert executor.slots.active == 1
    assert executor.cancel("job-1")
    await wait_for(lambda: executor.active_jobs == [])
    assert executor.slots.active == 0
    assert [m["status"] for m in rec.of("AGENT_RUN_FINISHED")] == ["cancelled"]
    assert [m["status"] for m in rec.of("JOB_FINISHED")] == ["cancelled"]
    assert "Dropped AGENT_RUN_FINISHED of cancelled job job-1" in caplog.text
    # The freed slot takes the next job right away.
    executor.submit(card_job([{"name": "Next", "command": "echo next"}], task_id="task-2", job_id="job-2", branch_name="feature/next"))
    await wait_for(lambda: executor.active_jobs == [])
    assert [m["status"] for m in rec.of("JOB_FINISHED") if m["job_id"] == "job-2"] == ["success"]


@pytest.mark.parametrize("cancelled_by_backend", [True, False])
async def test_new_job_of_a_card_supersedes_the_running_one(repo: Path, cancelled_by_backend: bool) -> None:
    rec = Recorder()
    executor = Executor(repo.parent, rec)
    await executor.slots.set_limit(2)  # a free slot: only the superseding keeps the two jobs apart
    executor.submit(card_job([{"name": "Old", "command": "echo start; sleep 30"}]))
    await wait_for(lambda: "start" in rec.output())
    if cancelled_by_backend:  # the backend sends JOB_CANCEL of the old job before the new JOB_DISPATCH
        executor.cancel("job-1")
    executor.submit(card_job([{"name": "New", "command": "echo new"}], job_id="job-2"))
    await wait_for(lambda: executor.active_jobs == [])
    finished = {m["job_id"]: m["status"] for m in rec.of("JOB_FINISHED")}
    assert finished == {"job-1": "cancelled", "job-2": "success"}
    assert [m["status"] for m in rec.of("AGENT_RUN_FINISHED") if m["job_id"] == "job-1"] == ["cancelled"]
    # The new job only started once the old one had ended.
    order = [(m["type"], m["job_id"]) for m in rec.messages if m["type"] in ("JOB_STARTED", "JOB_FINISHED")]
    assert order.index(("JOB_FINISHED", "job-1")) < order.index(("JOB_STARTED", "job-2"))
    assert executor.slots.active == 0


async def test_jobs_of_other_cards_are_not_superseded(repo: Path) -> None:
    rec = Recorder()
    executor = Executor(repo.parent, rec)
    await executor.slots.set_limit(2)
    executor.submit(card_job([{"name": "One", "command": "sleep 0.5"}]))
    executor.submit(card_job([{"name": "Two", "command": "sleep 0.5"}], task_id="task-2", job_id="job-2", branch_name="feature/two"))
    await wait_for(lambda: executor.active_jobs == [])
    assert [m["status"] for m in rec.of("JOB_FINISHED")] == ["success", "success"]


async def test_new_job_goes_on_when_the_old_one_does_not_end_in_time(
    repo: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level("INFO", logger="agentic_runner.executor")
    rec = Recorder()
    executor = Executor(repo.parent, rec)
    executor.supersede_timeout = 0.1
    stuck = asyncio.create_task(asyncio.Event().wait(), name="job-stuck")
    executor._tasks["job-stuck"], executor._cards["job-stuck"] = stuck, (PROJECT_ID, "task-1")
    executor.submit(card_job([{"name": "New", "command": "echo new"}], job_id="job-2"))
    await wait_for(lambda: rec.of("JOB_FINISHED"))
    assert rec.of("JOB_FINISHED")[0]["status"] == "success"
    assert stuck.cancelled()
    assert "Job job-2 supersedes job-stuck of the same card" in caplog.text


async def test_leaked_slot_is_reported(repo: Path, caplog: pytest.LogCaptureFixture) -> None:
    executor = Executor(repo.parent, Recorder())
    await executor.slots.set_limit(2)
    await executor.slots.acquire()  # a slot no job holds
    executor.submit(card_job([{"name": "Quick", "command": "true"}]))
    await wait_for(lambda: executor.active_jobs == [])
    assert "Slot count diverges: 1 slot(s) taken but 0 card/epic job(s) running" in caplog.text


async def test_runner_log_shows_each_job_lifecycle(repo: Path, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level("INFO", logger="agentic_runner.executor")
    rec = Recorder()
    executor = Executor(repo.parent, rec)
    executor.submit(card_job([{"name": "Slow", "command": "echo start; sleep 30"}]))
    await wait_for(lambda: "start" in rec.output())
    assert executor.cancel("job-1")
    await wait_for(lambda: executor.active_jobs == [])
    assert not executor.cancel("job-1")
    lines = [r.getMessage() for r in caplog.records if r.name == "agentic_runner.executor"]
    assert lines == [
        "Job job-1 received: task task-1",
        "Cancelling job job-1: task task-1",
        "Job job-1 finished as cancelled: task task-1",
        "Job job-1 left the runner: task task-1 (slots 0/1)",
        "Cancel of job job-1 ignored: not running here",
    ]


def test_running_jobs_are_described_for_stop() -> None:
    from agentic_runner.executor import describe_job

    assert describe_job(epic_job("generate_cards"))["label"] == "generate_cards do épico e-1"
    assert describe_job(epic_job("prepare", repository_label="web"))["label"] == "prepare do épico e-1 em web"
    discover = describe_job({"type": "DISCOVER_DISPATCH", "job_id": "d-1", "idea_id": "i-1"})
    assert discover["kind"] == "discover" and discover["label"] == "turno de discover da ideia i-1"


async def test_agent_command_template_quotes_prompt(repo: Path) -> None:
    rec = Recorder()
    executor = Executor(repo.parent, rec, agent_command="printf '%s|%s' {name} {prompt}")
    await executor.run_card_job(card_job([{"name": "Dev", "prompt": "it's $HOME `x`"}]))
    assert rec.of("JOB_FINISHED")[0]["status"] == "success", rec.messages
    assert "Dev|it's $HOME `x`" in rec.output()


def test_render_prefers_explicit_command() -> None:
    assert render_command("x {prompt}", {"name": "a", "command": "make test"}, "p") == "make test"
    assert render_command(DEFAULT_AGENT_COMMAND, {"name": "a", "command": "make test", "can_write": True}, "p") == "make test"
    # A custom template without {tool_flags} gets no permission flags at all.
    assert render_command("mytool {prompt}", {"name": "a", "can_write": True}, "p") == "mytool p"
    # R1 (PR 500): a prompt too large for argv stays out of the command; `claude -p` reads it from stdin.
    big = "€" * 40_000
    assert render_command(DEFAULT_AGENT_COMMAND, {"name": "a"}, big).rstrip().endswith(" --")
    assert render_command(DEFAULT_AGENT_COMMAND, {"name": "a"}, big[:30_000]).endswith(f"-- {shlex.quote(big[:30_000])}")


def test_model_flags_in_default_commands() -> None:
    assert (
        DEFAULT_AGENT_COMMAND
        == "claude -p --output-format stream-json --verbose {model_flags} {tool_flags} {session_flags} "
        "{system_prompt_flags} -- {prompt}"
    )
    for can_write in (False, True):
        args = shlex.split(render_command(DEFAULT_AGENT_COMMAND, {"name": "a", "model": "opus", "can_write": can_write}, "p"))
        assert args[args.index("--model") + 1] == "opus"
        assert args.index("--model") < args.index("--")
    discover = shlex.split(render_discover_command(DISCOVER_AGENT_COMMAND, {"name": "a", "model": "opus"}, "p", "s1"))
    assert discover[discover.index("--model") + 1] == "opus" and discover.index("--model") < discover.index("--")


def test_effort_flag_follows_the_model_in_default_and_discover_commands() -> None:
    # D12: `--effort` rides inside {model_flags}, so templates without a new placeholder get it.
    step = {"name": "a", "model": "opus", "effort": "xhigh"}
    for args in (
        shlex.split(render_command(DEFAULT_AGENT_COMMAND, step, "p")),
        shlex.split(render_discover_command(DISCOVER_AGENT_COMMAND, step, "p", "s1")),
    ):
        assert args[args.index("--effort") + 1] == "xhigh"
        assert args.index("--effort") == args.index("--model") + 2
        assert args.index("--effort") < args.index("--")

    without = shlex.split(render_command(DEFAULT_AGENT_COMMAND, {"name": "a", "model": "opus"}, "p"))
    assert "--effort" not in without


def test_effort_outside_the_registry_or_starting_with_dash_is_refused() -> None:
    with pytest.raises(ValueError, match="Unsupported effort 'turbo'"):
        render_command(DEFAULT_AGENT_COMMAND, {"name": "a", "model": "opus", "effort": "turbo"}, "p")
    with pytest.raises(ValueError, match="must not start with '-'"):
        render_discover_command(DISCOVER_AGENT_COMMAND, {"name": "a", "model": "opus", "effort": "-x"}, "p", None)


@pytest.mark.parametrize("model", [None, ""])
def test_no_model_means_no_model_flag(model: str | None) -> None:
    step = {"name": "a", "model": model}
    assert "--model" not in shlex.split(render_command(DEFAULT_AGENT_COMMAND, step, "p"))
    assert "--model" not in shlex.split(render_discover_command(DISCOVER_AGENT_COMMAND, step, "p", None))


def test_model_with_special_characters_is_one_argument() -> None:
    model = "m; touch /tmp/x $(id) `y` 'z'"
    args = shlex.split(render_command(DEFAULT_AGENT_COMMAND, {"name": "a", "model": model}, "p"))
    assert args[args.index("--model") + 1] == model


def test_model_flags_ignored_by_explicit_command_and_custom_templates() -> None:
    step = {"name": "a", "model": "opus", "command": "make test"}
    assert render_command(DEFAULT_AGENT_COMMAND, step, "p") == "make test"
    assert render_discover_command(DISCOVER_AGENT_COMMAND, step, "p", None) == "make test"
    assert render_command("mytool {prompt}", {"name": "a", "model": "opus"}, "p") == "mytool p"


def test_model_starting_with_dash_is_refused() -> None:
    with pytest.raises(ValueError):
        render_command(DEFAULT_AGENT_COMMAND, {"name": "a", "model": "--dangerous"}, "p")
    with pytest.raises(ValueError):
        render_discover_command(DISCOVER_AGENT_COMMAND, {"name": "a", "model": "-x"}, "p", None)


async def test_model_starting_with_dash_fails_the_step(repo: Path) -> None:
    rec = Recorder()
    executor = Executor(repo.parent, rec)
    await executor.run_card_job(card_job([{"name": "Dev", "model": "--bad"}]))
    assert rec.of("JOB_FINISHED")[0]["status"] == "failed", rec.messages
    assert "must not start with '-'" in rec.output()


def test_read_only_agents_get_no_write_permissions() -> None:
    assert shlex.split(READ_ONLY_TOOL_FLAGS) == [
        "--setting-sources", "project,local",
        "--allowedTools", "mcp__agentic-dev", *DEFAULT_POLICY.read_only_allowed(),
        "--disallowedTools", "Edit,Write,NotebookEdit", *LEGACY_MCP_DENIED, *DEFAULT_POLICY.read_only_denied(),
    ]
    for step in ({"name": "a", "can_write": False}, {"name": "a"}):
        args = shlex.split(render_command(DEFAULT_AGENT_COMMAND, step, "p"))
        assert "Bash" not in args
        assert "--permission-mode" not in args


def test_read_only_agents_skip_user_settings() -> None:
    """Issue #106: user hooks (`git` -> `rtk git`) and `~/.claude` must not reach read-only agents."""
    for command in (
        render_command(DEFAULT_AGENT_COMMAND, {"name": "a"}, "p"),
        render_discover_command(DISCOVER_AGENT_COMMAND, {"name": "a"}, "p", None),
    ):
        args = shlex.split(command)
        assert args[args.index("--setting-sources") + 1] == "project,local"


def test_agents_get_no_extra_dirs_nor_monitor() -> None:
    """Issue #106: temporary files stay in the worktree and nobody waits in the background."""
    for step in ({"name": "a"}, {"name": "a", "can_write": True}):
        args = shlex.split(render_command(DEFAULT_AGENT_COMMAND, step, "p"))
        assert "--add-dir" not in args
        assert not any("Monitor" in arg for arg in args[: args.index("--disallowedTools")])


def test_read_only_agents_get_read_commands_and_deny_external_effects() -> None:
    args = shlex.split(render_command(DEFAULT_AGENT_COMMAND, {"name": "a"}, "p"))
    allowed = args[args.index("--allowedTools") + 1 : args.index("--disallowedTools")]
    denied = args[args.index("--disallowedTools") + 1 : args.index("--")]
    assert {"Bash(gh pr view:*)", "Bash(rtk git status:*)", "Bash(rtk gain:*)"} <= set(allowed)
    assert {"Bash(git push:*)", "Bash(rtk git push:*)", "Bash(gh pr create:*)", "Bash(gh api:*)"} <= set(denied)


def test_read_only_agents_get_edit_tools_disabled() -> None:
    template = "claude {tool_flags} {prompt}"
    assert render_command(template, {"name": "a", "can_write": False}, "p") == f"claude {READ_ONLY_TOOL_FLAGS} p"


def test_writable_agents_get_accept_edits_and_any_shell_command() -> None:
    args = shlex.split(render_command("claude {tool_flags} -- {prompt}", {"name": "a", "can_write": True}, "p"))
    assert args == [
        "claude", "--setting-sources", "project,local", "--permission-mode", "acceptEdits",
        "--allowedTools", "Bash", "mcp__agentic-dev", "--disallowedTools", *LEGACY_MCP_DENIED, "--", "p",
    ]


def test_permissions_file_rules_reach_each_mode() -> None:
    policy = CommandPolicy(read_allow=(*READ_COMMANDS, "uv run pytest"), write_deny=("git push --force",))
    read = shlex.split(render_command(DEFAULT_AGENT_COMMAND, {"name": "a"}, "p", policy))
    assert "Bash(rtk uv run pytest:*)" in read[read.index("--allowedTools") : read.index("--disallowedTools")]
    write = shlex.split(render_command("claude {tool_flags} -- {prompt}", {"name": "a", "can_write": True}, "p", policy))
    assert write[write.index("--disallowedTools") + 1 : write.index("--")] == [
        *LEGACY_MCP_DENIED, "Bash(git push --force:*)", "Bash(rtk git push --force:*)"
    ]


async def test_executor_runs_agents_with_its_policy(repo: Path) -> None:
    rec = Recorder()
    policy = CommandPolicy(read_allow=(*READ_COMMANDS, "make lint"))
    executor = Executor(repo.parent, rec, agent_command="echo {tool_flags}", policy=policy)
    await executor.run_card_job(card_job([{"name": "A"}]))
    assert rec.of("JOB_FINISHED")[0]["status"] == "success", rec.messages
    assert "Bash(make lint:*)" in rec.output()


def test_agents_never_get_irreversible_mcp_tools() -> None:
    assert set(LEGACY_MCP_DENIED) == {
        "mcp__agentic-dev__delete_card", "mcp__agentic-dev__delete_agent", "mcp__agentic-dev__archive_epic"
    }


def test_default_command_keeps_prompt_out_of_variadic_tool_flags() -> None:
    command = render_command(DEFAULT_AGENT_COMMAND, {"name": "a", "can_write": False}, "p")
    assert shlex.split(command)[-len(shlex.split(READ_ONLY_TOOL_FLAGS)) - 2 :] == [
        *shlex.split(READ_ONLY_TOOL_FLAGS),
        "--",
        "p",
    ]
    args = shlex.split(render_command(DEFAULT_AGENT_COMMAND, {"name": "a", "can_write": True}, "--help me"))
    assert args[-2:] == ["--", "--help me"]


def assert_failed_before_agents(rec: Recorder) -> dict[str, Any]:
    finished = rec.of("JOB_FINISHED")[0]
    assert finished["status"] == "failed" and finished["error"]
    assert not rec.of("AGENT_RUN_STARTED") and not rec.of("JOB_STARTED")
    assert "ok" not in rec.output()
    assert any(m["stream"] == "stderr" and finished["error"] in m["chunk"] for m in rec.of("LOG_STREAM"))
    return finished


async def test_worktree_failure_fails_the_job_without_agents(repo: Path) -> None:
    """FR-009: a clone whose base branch has no commit can't give the card a worktree."""
    git(repo, "update-ref", "-d", "HEAD")
    git(repo, "update-ref", "-d", "refs/heads/main")
    rec = Recorder()
    await Executor(repo.parent, rec).run_card_job(card_job([{"name": "A", "command": "echo ok", "can_write": True}]))
    assert_failed_before_agents(rec)


# ---------- clone at <root>/<repo> (protocol v8, D10) ----------


async def test_missing_clone_fails_with_the_clone_command(tmp_path: Path) -> None:
    rec = Recorder()
    await Executor(tmp_path / "code", rec).run_card_job(card_job([{"name": "A", "command": "echo ok"}]))
    path = tmp_path / "code" / "repo"
    finished = assert_failed_before_agents(rec)
    assert finished["error"] == (
        f"Repositório não encontrado em {path}. Clone o projeto nesse caminho: git clone {REPO_URL} {path}"
    )


async def test_clone_of_another_repository_fails(repo: Path) -> None:
    git(repo, "remote", "set-url", "origin", "git@github.com:acme/other.git")
    rec = Recorder()
    await Executor(repo.parent, rec).run_card_job(card_job([{"name": "A", "command": "echo ok"}]))
    finished = assert_failed_before_agents(rec)
    assert finished["error"] == f"O clone em {repo} aponta para git@github.com:acme/other.git, esperado acme/repo"


async def test_clone_without_origin_fails(repo: Path) -> None:
    git(repo, "remote", "remove", "origin")
    rec = Recorder()
    await Executor(repo.parent, rec).run_card_job(card_job([{"name": "A", "command": "echo ok"}]))
    assert "aponta para nenhum origin, esperado acme/repo" in assert_failed_before_agents(rec)["error"]


async def test_job_runs_in_a_clone_renamed_outside_the_platform(repo: Path) -> None:
    """#256: without `<root>/<repo>`, the clone found by its `origin` is used."""
    renamed = repo.rename(repo.parent / "design-system")
    rec = Recorder()
    await Executor(repo.parent, rec).run_card_job(card_job([{"name": "A", "command": "echo ok", "can_write": True}]))
    assert rec.of("JOB_FINISHED")[0]["status"] == "success"
    assert renamed.is_dir() and not (repo.parent / "repo").exists()


@pytest.mark.parametrize("origin", ["git@github.com:Acme/Repo.git", "ssh://git@github.com/acme/repo", "https://github.com/ACME/repo/"])
async def test_ssh_or_differently_cased_origin_matches_the_project(repo: Path, origin: str) -> None:
    git(repo, "remote", "set-url", "origin", origin)
    rec = Recorder()
    await Executor(repo.parent, rec).run_card_job(card_job([{"name": "A", "command": "echo ok"}]))
    assert rec.of("JOB_FINISHED")[0]["status"] == "success"


@pytest.mark.parametrize(
    ("field", "value", "error"),
    [
        ("repo_url", "not a url", "URL de repositório inválida"),
        ("project_id", None, "Job sem repository_id"),
        ("project_id", "proj-1", "repository_id inválido"),
    ],
)
async def test_job_without_a_usable_project_fails(repo: Path, field: str, value: object, error: str) -> None:
    rec = Recorder()
    await Executor(repo.parent, rec).run_card_job(card_job([{"name": "A", "command": "echo ok"}], **{field: value}))
    assert error in assert_failed_before_agents(rec)["error"]


async def test_epic_job_with_a_missing_clone_fails_before_any_git_call(tmp_path: Path) -> None:
    rec = Recorder()
    await Executor(tmp_path / "code", rec).run_epic_job(epic_job("prepare"))
    [finished] = rec.of("EPIC_FINISHED")
    assert finished["status"] == "failed" and finished["error"].startswith("Repositório não encontrado em")


# ---------- external removal of the clone (v11, D1, D6) ----------


class CloneMisses:
    """Records `Executor.on_clone_missing` calls: (project_id, repo_url, reason, path)."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str, str, Path | None]] = []

    async def __call__(self, project_id: str, repo_url: str, reason: str, path: Path | None) -> None:
        self.calls.append((project_id, repo_url, reason, path))


def _reporting_executor(root: Path, rec: Recorder) -> tuple[Executor, CloneMisses]:
    misses = CloneMisses()
    executor = Executor(root, rec)
    executor.on_clone_missing = misses
    return executor, misses


async def test_a_missing_clone_is_reported_and_ends_the_job_with_clone_missing(tmp_path: Path) -> None:
    rec = Recorder()
    executor, misses = _reporting_executor(tmp_path / "code", rec)
    await executor.run_card_job(card_job([{"name": "A", "command": "echo ok"}]))
    finished = rec.of("JOB_FINISHED")[0]
    assert (finished["status"], finished["error_code"]) == ("failed", "clone_missing")
    assert misses.calls == [(PROJECT_ID, REPO_URL, "missing", tmp_path / "code" / "repo")]


async def test_a_missing_clone_of_an_uppercase_job_is_reported_under_the_canonical_id(tmp_path: Path) -> None:
    rec = Recorder()
    executor, misses = _reporting_executor(tmp_path / "code", rec)
    await executor.run_card_job(card_job([{"name": "A", "command": "echo ok"}], project_id=PROJECT_ID.upper()))
    assert rec.of("JOB_FINISHED")[0]["error_code"] == "clone_missing"
    assert misses.calls == [(PROJECT_ID, REPO_URL, "missing", tmp_path / "code" / "repo")]


async def test_a_folder_without_a_usable_git_is_reported_as_invalid_git(tmp_path: Path) -> None:
    path = tmp_path / "code" / "repo"
    path.mkdir(parents=True)
    rec = Recorder()
    executor, misses = _reporting_executor(tmp_path / "code", rec)
    await executor.run_card_job(card_job([{"name": "A", "command": "echo ok"}]))
    assert rec.of("JOB_FINISHED")[0]["error_code"] == "clone_missing"
    assert [call[2] for call in misses.calls] == ["invalid_git"]


async def test_a_clone_pointing_elsewhere_is_reported_as_origin_mismatch(repo: Path) -> None:
    git(repo, "remote", "set-url", "origin", "git@github.com:acme/other.git")
    rec = Recorder()
    executor, misses = _reporting_executor(repo.parent, rec)
    await executor.run_card_job(card_job([{"name": "A", "command": "echo ok"}]))
    assert rec.of("JOB_FINISHED")[0]["error_code"] == "clone_missing"
    assert misses.calls == [(PROJECT_ID, REPO_URL, "origin_mismatch", repo)]


async def test_a_clone_without_origin_is_reported_as_invalid_git(repo: Path) -> None:
    git(repo, "remote", "remove", "origin")
    rec = Recorder()
    executor, misses = _reporting_executor(repo.parent, rec)
    await executor.run_card_job(card_job([{"name": "A", "command": "echo ok"}]))
    assert [call[2] for call in misses.calls] == ["invalid_git"]


@pytest.mark.parametrize("field,value", [("repo_url", "not a url"), ("project_id", None)])
async def test_a_job_without_usable_project_data_is_not_a_clone_removal(
    repo: Path, field: str, value: object
) -> None:
    rec = Recorder()
    executor, misses = _reporting_executor(repo.parent, rec)
    await executor.run_card_job(card_job([{"name": "A", "command": "echo ok"}], **{field: value}))
    finished = rec.of("JOB_FINISHED")[0]
    assert finished["status"] == "failed" and finished.get("error_code") is None
    assert misses.calls == []


async def test_an_epic_job_with_the_clone_gone_is_reported_too(tmp_path: Path) -> None:
    rec = Recorder()
    executor, misses = _reporting_executor(tmp_path / "code", rec)
    await executor.run_epic_job(epic_job("prepare"))
    assert rec.of("EPIC_FINISHED")[0]["error_code"] == "clone_missing"
    assert [call[2] for call in misses.calls] == ["missing"]


async def test_a_discover_turn_with_the_clone_gone_is_reported_too(tmp_path: Path) -> None:
    rec = Recorder()
    executor, misses = _reporting_executor(tmp_path / "code", rec)
    await executor.run_discover_job(discover_job())
    assert rec.of("DISCOVER_FINISHED")[0]["error_code"] == "clone_missing"
    assert misses.calls == [(PROJECT_ID, REPO_URL, "missing", tmp_path / "code" / "repo")]



async def test_one_executor_serves_two_projects_from_their_own_clones(repo: Path, tmp_path: Path) -> None:
    """D5: jobs of two projects, each in a worktree of its own clone under the root."""
    api = tmp_path / "api"
    subprocess.run(["git", "clone", "-q", str(repo), str(api)], check=True)
    git(api, "remote", "set-url", "origin", "git@github.com:acme/api.git")
    rec = Recorder()
    executor = Executor(tmp_path, rec, data_dir=tmp_path / "data")
    await executor.run_card_job(card_job([{"name": "A", "command": "git config --get remote.origin.url"}]))
    await executor.run_card_job(
        card_job([{"name": "A", "command": "git config --get remote.origin.url"}], job_id="job-2", project_id=OTHER_PROJECT_ID,
                 repo_url="https://github.com/acme/api.git")
    )
    assert [m["status"] for m in rec.of("JOB_FINISHED")] == ["success", "success"]
    assert [m["output"] for m in rec.of("AGENT_RUN_FINISHED")] == [f"{REPO_URL}.git", "git@github.com:acme/api.git"]
    first, second = executor.worktrees_of(PROJECT_ID, repo), executor.worktrees_of(OTHER_PROJECT_ID, api)
    assert first.card_path("task-1") == tmp_path / "data" / "worktrees" / PROJECT_ID / "cards" / "task-1"
    assert second.card_path("task-1") == tmp_path / "data" / "worktrees" / OTHER_PROJECT_ID / "cards" / "task-1"
    assert first.card_path("task-1").is_dir() and second.card_path("task-1").is_dir()


async def test_each_clone_is_pruned_once(repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """FR-040: worktrees deleted by hand are forgotten when the clone is first resolved, not on every job."""
    pruned: list[Path] = []
    real_prune = JobWorktrees.prune

    async def spy(self: JobWorktrees) -> None:
        pruned.append(self.origin)
        await real_prune(self)

    monkeypatch.setattr(JobWorktrees, "prune", spy)
    executor = Executor(repo.parent, Recorder())
    await executor.run_card_job(card_job([{"name": "A", "command": "echo ok"}]))
    await executor.run_card_job(card_job([{"name": "A", "command": "echo ok"}], job_id="job-2"))
    assert pruned == [repo]


async def test_release_and_sync_find_the_clone_of_a_project_without_jobs(repo: Path, tmp_path: Path) -> None:
    """WORKTREE_RELEASE/SYNC carry no repo_url: a new executor finds the clone from the worktrees on disk."""
    first = Executor(repo.parent, Recorder(), data_dir=tmp_path / "data")
    await first.run_card_job(card_job([{"name": "A", "command": "echo ok"}]))
    await first.run_card_job(
        card_job([{"name": "A", "command": "echo ok"}], task_id="task-2", job_id="job-2", branch_name="feature/two")
    )
    one, two = (first.worktrees_of(PROJECT_ID, repo).card_path(t) for t in ("task-1", "task-2"))
    restarted = Executor(repo.parent, Recorder(), data_dir=tmp_path / "data")
    task = restarted.release_worktree(PROJECT_ID, "card", "task-1")
    assert task is not None
    await task
    assert not one.exists() and two.exists()
    await restarted.sync_worktrees(PROJECT_ID.upper(), [], [])
    assert not two.exists()
    assert "task-1" not in git(repo, "worktree", "list") and "task-2" not in git(repo, "worktree", "list")
    # A project with nothing on disk has nothing to clean.
    await restarted.sync_worktrees(OTHER_PROJECT_ID, [], [])
    assert restarted.release_worktree("", "card", "task-1") is None


async def test_dirty_clone_on_the_card_branch_fails_with_instructions(repo: Path) -> None:
    git(repo, "checkout", "-q", "-b", "feature/abc-setup")
    (repo / "wip.txt").write_text("wip\n")
    rec = Recorder()
    await Executor(repo.parent, rec).run_card_job(card_job([{"name": "A", "command": "echo never"}]))
    finished = rec.of("JOB_FINISHED")[0]
    assert finished["status"] == "failed"
    assert "com mudanças pendentes" in finished["error"] and "git switch main" in finished["error"]
    assert not rec.of("AGENT_RUN_STARTED")
    assert git(repo, "branch", "--show-current").strip() == "feature/abc-setup"


async def test_read_only_agent_changes_are_reverted(repo: Path) -> None:
    (repo / "keep.txt").write_text("v1\n")
    git(repo, "add", "keep.txt")
    git(repo, "commit", "-q", "-m", "keep")
    rec = Recorder()
    executor = Executor(repo.parent, rec)
    await executor.run_card_job(
        card_job([{"name": "Reviewer", "command": "echo hacked > keep.txt; echo notes > NOTES.md; echo done"}])
    )
    assert rec.of("JOB_FINISHED")[0]["status"] == "success"
    run = rec.of("AGENT_RUN_FINISHED")[0]
    assert run["output"] == "done"
    assert run["warnings"] == [{"code": "write_attempt", "detail": "Reverted: NOTES.md, keep.txt"}]
    worktree = executor.worktrees_of(PROJECT_ID, repo).card_path("task-1")
    assert git(worktree, "status", "--porcelain") == ""
    assert (worktree / "keep.txt").read_text() == "v1\n"
    assert git(repo, "status", "--porcelain") == ""


async def test_writable_agent_keeps_changes_and_later_reader_sees_them(repo: Path) -> None:
    rec = Recorder()
    executor = Executor(repo.parent, rec)
    await executor.run_card_job(
        card_job(
            [
                {"name": "Dev", "command": "echo code > app.py", "can_write": True},
                # Read-only reviewer: its own write is reverted, the developer agent's file stays.
                {"name": "Reviewer", "command": "cat app.py; echo junk >> app.py"},
            ]
        )
    )
    assert rec.of("JOB_FINISHED")[0]["status"] == "success"
    assert (executor.worktrees_of(PROJECT_ID, repo).card_path("task-1") / "app.py").read_text() == "code\n"
    assert not (repo / "app.py").exists()
    runs = rec.of("AGENT_RUN_FINISHED")
    assert runs[0]["warnings"] == []
    assert runs[1]["output"] == "code"
    assert runs[1]["warnings"][0]["code"] == "write_attempt"


CONTEXT = "## Handoff da coluna Doing\n\n### Resumo\nplanned-X"


async def test_the_dispatch_context_reaches_only_the_first_step(repo: Path, step_contexts: dict[int, str]) -> None:
    rec = Recorder()
    step_contexts[1] = "## Handoff da coluna Doing\n\n### Resumo\nsecond-only"
    grep = 'echo "$AGENTIC_PROMPT" | grep -c "{}" || true'
    await Executor(repo.parent, rec).run_card_job(
        card_job(
            [
                {"name": "A", "command": grep.format("planned-X")},
                {"name": "B", "command": grep.format("second-only")},
                {"name": "C", "command": grep.format("planned-X")},
            ],
            context_text=CONTEXT,
        )
    )
    assert [r["output"] for r in rec.of("AGENT_RUN_FINISHED")] == ["1", "1", "0"]


def test_a_long_context_is_injected_without_a_cut() -> None:
    big = "## Handoff da coluna Doing\n\n" + "x" * 150_000  # composed under the backend's own cap: the runner never cuts (D11)
    job = card_job([{"name": "A"}])
    warnings: list[dict[str, str]] = []
    parts = build_card_parts(job, job["steps"][0], big, warnings)
    assert big in parts.variable and warnings == []


async def test_a_step_reports_its_run_and_no_longer_the_chained_input(repo: Path) -> None:
    rec = Recorder()
    await Executor(repo.parent, rec).run_card_job(
        card_job([{"name": "A", "command": "echo ok", "agent_run_id": "run-1"}, {"name": "B", "command": "echo ok"}])
    )
    first, second = rec.of("AGENT_RUN_FINISHED")
    assert first["agent_run_id"] == "run-1" and "agent_run_id" not in second
    assert not {"chained_input", "handoff_chars"} & (first.keys() | second.keys())


def restarted_job(step_specs: list[dict[str, object]], first_index: int, **extra: object) -> dict[str, object]:
    """A restart from `first_index`: steps keep their original chain index (feature 016)."""
    job = card_job(step_specs, **extra)
    for offset, step in enumerate(job["steps"]):
        step["step_index"] = first_index + offset
    return job


async def test_a_restart_gets_its_context_in_the_dispatch(repo: Path) -> None:
    rec = Recorder()
    await Executor(repo.parent, rec).run_card_job(
        restarted_job(
            [{"name": "B", "command": 'echo "$AGENTIC_PROMPT" | grep -c "planned-X" || true'}, {"name": "C", "command": "echo done"}],
            1,
            context_text=CONTEXT,
        )
    )
    runs = rec.of("AGENT_RUN_FINISHED")
    assert [(r["step_index"], r["status"], r["output"]) for r in runs] == [(1, "success", "1"), (2, "success", "done")]
    assert [m["step_index"] for m in rec.of("AGENT_RUN_STARTED")] == [1, 2]


async def test_without_context_the_first_step_gets_none(repo: Path) -> None:
    rec = Recorder()
    await Executor(repo.parent, rec).run_card_job(
        restarted_job([{"name": "B", "command": 'echo "$AGENTIC_PROMPT" | grep -c "Handoff" || true'}], 1)
    )
    assert [r["output"] for r in rec.of("AGENT_RUN_FINISHED")] == ["0"]


# ---------- the round trip of protocol 23 (epic 04edd5a0, D5, D10) ----------


class _Wire(Recorder):
    """A recorder that plays the cloud: it answers each step's AGENT_RUN_FINISHED with a STEP_CONTEXT."""

    def __init__(self, executor_ref: list[Executor], answers: dict[int, str | None] | None = None) -> None:
        super().__init__()
        self.executor_ref = executor_ref
        self.answers = answers or {}
        self.pending_step: dict[str, object] | None = None
        self.answer = True
        self.notices: dict[int, list[dict[str, str]]] = {}

    async def __call__(self, message: dict[str, object]) -> None:
        await super().__call__(message)
        if message["type"] == "AGENT_RUN_FINISHED" and message["status"] == "success" and self.answer:
            index = int(message["step_index"]) + 1  # type: ignore[call-overload]
            self.executor_ref[0].deliver_step_context(
                {
                    "type": "STEP_CONTEXT",
                    "job_id": message["job_id"],
                    "step_index": index,
                    "agent_run_id": f"run-{index}",
                    "context_text": self.answers.get(index),
                    "platform_notices": self.notices.get(index, []),
                }
            )


def _wired(repo: Path, answers: dict[int, str | None] | None = None) -> tuple[Executor, _Wire]:
    holder: list[Executor] = []
    wire = _Wire(holder, answers)
    executor = Executor(repo.parent, wire)
    holder.append(executor)
    return executor, wire


async def test_a_step_waits_for_the_context_of_the_next_one(repo: Path, real_step_context: None) -> None:
    executor, wire = _wired(repo, {1: "## Handoff da coluna Doing\nfrom-step-0", 2: None})
    grep = 'echo "$AGENTIC_PROMPT" | grep -c "from-step-0" || true'
    await executor.run_card_job(
        card_job(
            [
                {"name": "A", "command": "echo a", "agent_run_id": "run-0"},
                {"name": "B", "command": grep, "agent_run_id": "run-1"},
                {"name": "C", "command": grep, "agent_run_id": "run-2"},
            ]
        )
    )
    assert [r["output"] for r in wire.of("AGENT_RUN_FINISHED")] == ["a", "1", "0"]
    assert wire.of("JOB_FINISHED")[0]["status"] == "success"
    assert executor.active_jobs == []


async def test_the_platform_notices_reach_only_the_step_they_were_sent_for(repo: Path, real_step_context: None) -> None:
    executor, wire = _wired(repo)
    notice = {"kind": "merge_conflict", "text": "conflito-na-feature"}
    wire.notices = {2: [notice]}
    grep = 'echo "$AGENTIC_PROMPT" | grep -c "conflito-na-feature" || true'
    steps = [
        {"name": "A", "command": grep, "agent_run_id": "run-0"},
        {"name": "B", "command": grep, "agent_run_id": "run-1"},
        {"name": "C", "command": grep, "agent_run_id": "run-2"},
    ]
    # The dispatch carries the notices of the first step (A); STEP_CONTEXT carries the ones of the third (C).
    await executor.run_card_job(card_job(steps, platform_notices=[notice]))
    assert [r["output"] for r in wire.of("AGENT_RUN_FINISHED")] == ["1", "0", "1"]
    assert wire.of("JOB_FINISHED")[0]["status"] == "success"


async def test_a_stale_or_repeated_context_is_not_taken_for_the_next_step(repo: Path, real_step_context: None) -> None:
    executor, wire = _wired(repo, {1: "first-answer"})
    wire.answer = False

    async def reply_twice(message: dict[str, object]) -> None:
        await Recorder.__call__(wire, message)
        if message["type"] == "AGENT_RUN_FINISHED" and message["step_index"] == 0:
            for _ in range(2):  # the cloud answered, then answered again after a resend
                executor.deliver_step_context(
                    {"type": "STEP_CONTEXT", "job_id": message["job_id"], "step_index": 1, "agent_run_id": "run-1",
                     "context_text": "first-answer"}
                )
            # A late answer for a step that is not the next one is ignored.
            executor.deliver_step_context(
                {"type": "STEP_CONTEXT", "job_id": message["job_id"], "step_index": 9, "agent_run_id": "run-9",
                 "context_text": "wrong"}
            )

    executor.emit = reply_twice  # type: ignore[assignment]
    await executor.run_card_job(
        card_job(
            [
                {"name": "A", "command": "echo a", "agent_run_id": "run-0"},
                {"name": "B", "command": 'echo "$AGENTIC_PROMPT" | grep -c "first-answer" || true', "agent_run_id": "run-1"},
            ]
        )
    )
    assert [r["output"] for r in wire.of("AGENT_RUN_FINISHED")] == ["a", "1"]


async def test_the_job_fails_when_the_context_does_not_arrive_in_time(repo: Path, real_step_context: None) -> None:
    executor, wire = _wired(repo)
    wire.answer = False
    executor.step_context_timeout = 0.2
    await executor.run_card_job(
        card_job([{"name": "A", "command": "echo a"}, {"name": "B", "command": "echo b"}])
    )
    finished = wire.of("JOB_FINISHED")[0]
    assert finished["status"] == "failed" and "did not arrive" in finished["error"]
    assert [m["step_index"] for m in wire.of("AGENT_RUN_STARTED")] == [0]  # the next step never started


async def test_the_default_wait_is_ten_minutes(repo: Path) -> None:
    assert Executor(repo.parent, Recorder()).step_context_timeout == 600.0


async def test_a_cancel_while_waiting_ends_the_job_as_cancelled(repo: Path, real_step_context: None) -> None:
    executor, wire = _wired(repo)
    wire.answer = False
    task = asyncio.create_task(
        executor.run_card_job(card_job([{"name": "A", "command": "echo a"}, {"name": "B", "command": "echo b"}]))
    )
    executor._tasks["job-1"] = task  # what `submit` does
    for _ in range(200):
        if wire.of("AGENT_RUN_FINISHED"):
            break
        await asyncio.sleep(0.05)
    assert executor.cancel("job-1", "HANDOFF_INVALID")
    await task
    assert wire.of("JOB_FINISHED")[0]["status"] == "cancelled"
    assert [m["step_index"] for m in wire.of("AGENT_RUN_STARTED")] == [0]


async def test_the_pending_step_is_sent_again_after_a_reconnection(repo: Path, real_step_context: None) -> None:
    executor, wire = _wired(repo)
    wire.answer = False
    task = asyncio.create_task(
        executor.run_card_job(
            card_job([{"name": "A", "command": "echo a", "agent_run_id": "run-0"}, {"name": "B", "command": "echo b"}])
        )
    )
    for _ in range(200):
        if wire.of("AGENT_RUN_FINISHED"):
            break
        await asyncio.sleep(0.05)
    assert len(wire.of("AGENT_RUN_FINISHED")) == 1
    await executor.resend_awaiting_steps()  # the client does this once the new session is registered
    resent = wire.of("AGENT_RUN_FINISHED")
    assert len(resent) == 2 and resent[0] == resent[1] and resent[1]["agent_run_id"] == "run-0"
    executor.deliver_step_context(
        {"type": "STEP_CONTEXT", "job_id": "job-1", "step_index": 1, "agent_run_id": None, "context_text": None}
    )
    await task
    assert wire.of("JOB_FINISHED")[0]["status"] == "success"
    await executor.resend_awaiting_steps()
    assert [m["step_index"] for m in wire.of("AGENT_RUN_FINISHED")] == [0, 0, 1]  # nothing is pending any more


async def test_a_context_for_a_job_that_is_not_here_is_ignored(repo: Path) -> None:
    assert Executor(repo.parent, Recorder()).deliver_step_context({"job_id": "nope", "step_index": 1}) is False


async def test_stream_json_answer_and_skills_are_collected(repo: Path, tmp_path: Path) -> None:
    events = [
        {"type": "system", "subtype": "init"},
        {"type": "assistant", "message": {"content": [{"type": "text", "text": "Let me review."}]}},
        {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Skill", "input": {"skill": "review"}}]}},
        {"type": "result", "subtype": "success", "is_error": False, "result": "LGTM"},
    ]
    script = tmp_path / "events.jsonl"
    script.write_text("".join(json.dumps(e) + "\n" for e in events))
    rec = Recorder()
    await Executor(repo.parent, rec).run_card_job(card_job([{"name": "Reviewer", "command": f"cat {script}"}]))
    run = rec.of("AGENT_RUN_FINISHED")[0]
    assert (run["status"], run["output"], run["skills_called"]) == ("success", "LGTM", ["review"])
    assert "Let me review." in rec.output() and "⚙ Skill: review" in rec.output()
    assert '"type"' not in rec.output()


def events_command(tmp_path: Path, *events: dict[str, object]) -> str:
    """A custom command that prints the given stream-json events (stands in for `claude -p`)."""
    script = tmp_path / "events.jsonl"
    script.write_text("".join(json.dumps(e) + "\n" for e in events))
    return f"cat {script}"


async def test_failed_step_keeps_the_agent_answer_and_skills(repo: Path, tmp_path: Path) -> None:
    command = events_command(
        tmp_path,
        {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Skill", "input": {"skill": "review"}}]}},
        {"type": "result", "subtype": "error_during_execution", "is_error": True, "result": "partial answer"},
    )
    rec = Recorder()
    await Executor(repo.parent, rec).run_card_job(card_job([{"name": "A", "command": command}]))
    run = rec.of("AGENT_RUN_FINISHED")[0]
    assert (run["status"], run["output"], run["skills_called"]) == ("failed", "partial answer", ["review"])


def push_denied(tmp_path: Path) -> str:
    return events_command(
        tmp_path,
        {
            "type": "result", "subtype": "success", "is_error": False, "result": "could not push",
            "permission_denials": [{"tool_name": "Bash", "tool_use_id": "t", "tool_input": {"command": "git push origin main"}}],
        },
    )


PUSH_DENIED_WARNING = {"code": "permission_denied", "detail": "Denied 1 action(s): Bash git push origin main"}


async def test_writable_agent_with_denied_actions_fails(repo: Path, tmp_path: Path) -> None:
    rec = Recorder()
    await Executor(repo.parent, rec).run_card_job(
        card_job([{"name": "Dev", "command": push_denied(tmp_path), "can_write": True}, {"name": "B", "command": "echo never"}])
    )
    run = rec.of("AGENT_RUN_FINISHED")[0]
    assert (run["status"], run["output"], run["warnings"]) == ("failed", "could not push", [PUSH_DENIED_WARNING])
    assert run["error"] == "Agent 'Dev' was denied 1 action(s); see the permission_denied warning"
    assert len(rec.of("AGENT_RUN_FINISHED")) == 1 and "never" not in rec.output()
    assert rec.of("JOB_FINISHED")[0]["status"] == "failed"


async def test_read_only_agent_with_denied_actions_only_warns(repo: Path, tmp_path: Path) -> None:
    rec = Recorder()
    await Executor(repo.parent, rec).run_card_job(card_job([{"name": "Analyst", "command": push_denied(tmp_path)}]))
    run = rec.of("AGENT_RUN_FINISHED")[0]
    # The command needs an agent with write access: the warning says so (only for agents without it).
    warning = {**PUSH_DENIED_WARNING, "detail": PUSH_DENIED_WARNING["detail"] + " (exige agente com escrita)"}
    assert (run["status"], run["output"], run["warnings"]) == ("success", "could not push", [warning])
    assert rec.of("JOB_FINISHED")[0]["status"] == "success"


# ---------- discover turns ----------

FAKE_CLAUDE = r'''
import json, os, sys
args = sys.argv[1:]
# Like `claude -p`: without a prompt argument after `--`, the prompt comes on stdin.
prompt = args[args.index("--") + 1] if len(args) > args.index("--") + 1 else sys.stdin.read()
with open(os.environ["FAKE_CLAUDE_LOG"], "a") as log:
    log.write(json.dumps({"args": args, "cwd": os.getcwd(), "prompt": prompt,
                          "env_prompt": os.environ.get("AGENTIC_PROMPT")}) + "\n")
resume = args[args.index("--resume") + 1] if "--resume" in args else None
usage = {"input_tokens": 10, "output_tokens": 20}


def shell(message_id, tool_id, command):
    """A Bash call of the main agent and its successful result, like Claude Code's stream."""
    print(json.dumps({"type": "assistant", "parent_tool_use_id": None, "message": {
        "id": message_id, "model": "m", "usage": usage,
        "content": [{"type": "tool_use", "id": tool_id, "name": "Bash", "input": {"command": command}}]}}), flush=True)
    print(json.dumps({"type": "user", "parent_tool_use_id": None, "message": {"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": tool_id, "content": "ok"}]}}), flush=True)


if resume == "gone":
    if os.environ.get("FAKE_CLAUDE_SHELL"):
        shell("m0", "t0", "cd backend")
    if os.environ.get("FAKE_CLAUDE_USAGE"):
        print(json.dumps({"type": "assistant", "message": {"id": "m0", "model": "m", "content": [], "usage": usage}}), flush=True)
    print("No conversation found with session ID: gone", file=sys.stderr)
    sys.exit(1)
if "WRITE" in prompt:
    open("scribble.txt", "w").write("x")
    # Each repository of the workspace too: a new file and a changed tracked one (D4).
    for child in sorted(os.listdir(".")):
        if os.path.isdir(os.path.join(child, ".git")) or os.path.isfile(os.path.join(child, ".git")):
            open(os.path.join(child, "scribble.txt"), "w").write("x")
            open(os.path.join(child, "README.md"), "w").write("hacked")
session = resume or "new-session"
if os.environ.get("FAKE_CLAUDE_SHELL"):
    shell("m1", "t1", "cat a.py")
for event in (
    {"type": "system", "subtype": "init", "session_id": session},
    {"type": "assistant", "message": {"content": [{"type": "text", "text": "thinking"}],
                                      **({"id": "m1", "model": "m", "usage": usage} if os.environ.get("FAKE_CLAUDE_USAGE") else {})}},
    {"type": "result", "subtype": "success", "is_error": False, "result": '{"type":"text","text":"ok"}', "session_id": session,
     **({"usage": usage, "total_cost_usd": 0.5, "modelUsage": {"m": {"inputTokens": 10, "outputTokens": 20, "costUSD": 0.5}}}
        if os.environ.get("FAKE_CLAUDE_USAGE") else {})},
):
    print(json.dumps(event), flush=True)
'''


def discover_job(**extra: object) -> dict[str, Any]:
    return {
        "type": "DISCOVER_DISPATCH",
        "job_id": "dj-1",
        "idea_id": "idea-1",
        "turn_id": "turn-1",
        "kind": "chat",
        "project_name": "Shop",
        "base_branch": "main",
        "project_id": PROJECT_ID,
        "repo_url": REPO_URL,
        "session_id": None,
        "message": "Quero um carrinho",
        "transcript": "### Usuário\nOi\n\n### Agente\nOlá",
        "step": {"agent_id": "a-1", "version": 1, "name": "Discover", "prompt": "You refine ideas.", "skills": ["grill"],
                 "can_write": False, "chain_previous": False, "command": None, "step_index": 0},
        **extra,
    }


class FakeClaude:
    def __init__(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        script = tmp_path / "fake_claude.py"
        script.write_text(FAKE_CLAUDE)
        self.log = tmp_path / "fake_claude.jsonl"
        monkeypatch.setenv("FAKE_CLAUDE_LOG", str(self.log))
        self.command = DISCOVER_AGENT_COMMAND.replace("claude -p --output-format stream-json --verbose", f"python3 {script}")

    def calls(self) -> list[dict[str, Any]]:
        return [json.loads(line) for line in self.log.read_text().splitlines()] if self.log.exists() else []


def workspace_path(tmp_path: Path) -> Path:
    """The project's planning workspace (D4): the cwd of its discover turns."""
    return tmp_path / "data" / "workspaces" / PROJECT_ID / "discover"


def discover_executor(repo: Path, tmp_path: Path, rec: Recorder, fake: FakeClaude) -> Executor:
    executor = Executor(repo.parent, rec, data_dir=tmp_path / "data", discover_command=fake.command)
    return executor


async def wait_for(predicate: Callable[[], object], timeout: float = 10.0) -> None:
    for _ in range(int(timeout / 0.05)):
        if predicate():
            return
        await asyncio.sleep(0.05)
    raise AssertionError("timed out")


def test_discover_command_template() -> None:
    assert DISCOVER_AGENT_COMMAND == "claude -p --output-format stream-json --verbose {model_flags} {tool_flags} {session_flags} -- {prompt}"


def test_discover_prompt_with_and_without_context() -> None:
    job = discover_job()
    full = build_discover_prompt(job, with_context=True)
    assert full.startswith("You refine ideas.")
    assert "Allowed skills: grill" in full and "Shop" in full and "main" in full
    assert full.rstrip().endswith("## Mensagem do usuário\nQuero um carrinho")
    # A new session gets the history before the message (D3).
    assert "## Histórico da conversa\n### Usuário\nOi\n\n### Agente\nOlá" in full
    assert full.index("### Agente") < full.index("## Mensagem do usuário")
    assert build_discover_prompt(job, with_context=False) == "Quero um carrinho"


def test_card_prompt_puts_what_is_equal_between_runs_first() -> None:
    """Epic 1cc2aba3, D10: the fixed part (agent prompt, rules, instructions) comes before everything that varies."""
    job = card_job(
        [{"name": "Dev", "prompt": "Be Dev.", "can_write": True, "skills": ["x"]}],
        produce_handoff=True,
        epic={"id": "e-1", "title": "Auth", "feature_branch": "epic/e-1-auth", "decisions": []},
    )
    parts = build_card_parts(job, job["steps"][0], "## Handoff da coluna Doing\n\n### Resumo\nBuilt the login")
    assert parts.fixed.startswith("Be Dev.")
    for fixed in ("Be Dev.", WRITE_AGENT_INSTRUCTION, HANDOFF_INSTRUCTION, VERDICT_INSTRUCTION):
        assert fixed in parts.fixed and fixed not in parts.variable
    for variable in ("## Task: Setup", "## Épico: Auth", "## Handoff da coluna", "Built the login", "Allowed skills: x"):
        assert variable in parts.variable and variable not in parts.fixed
    assert parts.joined() == f"{parts.fixed}\n\n{parts.variable}"


def test_card_prompt_fixed_part_does_not_depend_on_the_card() -> None:
    first = card_job([{"name": "Dev", "prompt": "Be Dev.", "can_write": True}])
    other = {**first, "title": "Another", "description": "x", "branch_name": "feature/other"}
    assert build_card_parts(first, first["steps"][0]).fixed == build_card_parts(other, other["steps"][0], "chained").fixed


def test_card_prompt_cites_the_epic_and_its_decisions() -> None:
    job = card_job(
        [{"name": "Dev"}],
        base_branch="epic/e-1-auth",
        epic={"id": "e-1", "title": "Auth", "feature_branch": "epic/e-1-auth", "decisions": [{"key": "D2", "title": "OAuth"}]},
    )
    prompt = build_card_prompt(job, job["steps"][0])
    assert "## Épico: Auth" in prompt
    assert "feature branch `epic/e-1-auth`" in prompt
    assert "- D2: OAuth" in prompt
    # Standalone cards have no epic section.
    assert "## Épico" not in build_card_prompt(card_job([{"name": "Dev"}]), card_job([{"name": "Dev"}])["steps"][0])


def test_card_prompt_of_a_repository_without_the_feature_branch_targets_its_base_branch() -> None:
    """Epic 1e9a218d, D13: only the repositories the epic prepared have its feature branch."""
    job = card_job(
        [{"name": "Dev"}],
        base_branch="develop",
        epic={"id": "e-1", "title": "Auth", "feature_branch": None, "decisions": []},
    )
    prompt = build_card_prompt(job, job["steps"][0])
    assert "não tem a feature branch do épico: seu PR aponta para a branch base `develop`" in prompt
    assert "Seu PR aponta para a feature branch" not in prompt


def test_write_agents_prompt_keeps_temporary_files_in_the_worktree() -> None:
    """Issue #106: no `/tmp`, no files outside the worktree and no background waits for write agents."""
    job = card_job([{"name": "Dev", "can_write": True}, {"name": "Reviewer"}])
    prompt = build_card_prompt(job, job["steps"][0])
    assert WRITE_AGENT_INSTRUCTION in prompt
    assert "`.agentic-tmp/`" in prompt and "Never write to `/tmp`" in prompt
    assert "Do not use `Monitor`" in prompt and "foreground" in prompt
    assert WRITE_AGENT_INSTRUCTION not in build_card_prompt(job, job["steps"][1])


def test_technical_prompt_carries_the_epic_context() -> None:
    job = {
        **discover_job(),
        "conversation_kind": "technical",
        "context": {
            "prd": "# PRD\n- RF-01 Login",
            "technical_summary": "Resumo",
            "decisions": [
                {"key": "D1", "version": 2, "title": "OAuth", "description": "Usa OAuth", "requirement_refs": ["RF-01"],
                 "cross_cutting": False, "tradeoffs": "t", "impacts": "i"},
                {"key": "D2", "title": "Logs", "description": "JSON", "requirement_refs": [], "cross_cutting": True,
                 "tradeoffs": "t", "impacts": "i"},
            ],
            "review_scope": [{"key": "D1", "comment": "E o refresh token?"}],
        },
    }
    full = build_discover_prompt(job, with_context=True)
    assert "## PRD do épico\n# PRD\n- RF-01 Login" in full
    assert "## Resumo técnico atual\nResumo" in full
    assert "### D1 — OAuth (v2; RF-01)" in full and "### D2 — Logs (v1; transversal)" in full
    assert "## Escopo desta rodada de revisão\n- D1: E o refresh token?" in full
    assert "Repositórios:" not in full
    assert "## Repositórios disponíveis" not in full
    assert full.index("## PRD do épico") < full.index("## Mensagem do usuário")
    # A product idea has no epic context.
    assert "## PRD do épico" not in build_discover_prompt(discover_job(), with_context=True)


def test_technical_prompt_renders_available_and_decision_repositories() -> None:
    job = {
        **discover_job(),
        "conversation_kind": "technical",
        "context": {
            "prd": "# PRD",
            "repositories": [
                {"label": "Backend", "slug": "acme/api", "folder": "api", "base_branch": "main"},
                {"label": "acme/web", "slug": "acme/web", "folder": "web", "base_branch": "develop"},
            ],
            "technical_summary": "Resumo",
            "decisions": [
                {
                    "key": "D1",
                    "version": 1,
                    "title": "API Auth",
                    "description": "d",
                    "requirement_refs": ["RF-01"],
                    "repositories": [
                        {"id": "1", "label": "Backend", "unlinked": False},
                        {"id": "2", "label": "acme/old", "unlinked": True},
                    ],
                    "cross_cutting": False,
                    "tradeoffs": "t",
                    "impacts": "i",
                },
                {
                    "key": "D2",
                    "version": 1,
                    "title": "Padrão de logs",
                    "description": "d",
                    "requirement_refs": [],
                    "repositories": [],
                    "cross_cutting": True,
                    "tradeoffs": "t",
                    "impacts": "i",
                },
            ],
        },
    }
    full = build_discover_prompt(job, with_context=True)
    assert "## Repositórios disponíveis" in full
    assert "- Backend (`acme/api`; pasta: `api/`; branch base: `main`)" in full
    assert "- acme/web (`acme/web`; pasta: `web/`; branch base: `develop`)" in full
    assert "Repositórios: Backend, acme/old (desvinculado)" in full
    assert "Repositórios: Projeto (nível do projeto)" in full


async def test_submit_routes_discover_dispatch(repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    rec, fake = Recorder(), FakeClaude(tmp_path, monkeypatch)
    executor = discover_executor(repo, tmp_path, rec, fake)
    executor.submit(discover_job())
    await wait_for(lambda: rec.of("DISCOVER_FINISHED"))
    assert not rec.of("EPIC_FINISHED") and not rec.of("JOB_FINISHED")


async def test_first_turn_has_full_prompt_without_resume(repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    rec, fake = Recorder(), FakeClaude(tmp_path, monkeypatch)
    await discover_executor(repo, tmp_path, rec, fake).run_discover_job(discover_job())
    [call] = fake.calls()
    args = call["args"]
    assert "--resume" not in args
    prompt = args[args.index("--") + 1]
    assert "You refine ideas." in prompt and "Quero um carrinho" in prompt
    assert Path(str(call["cwd"])).resolve() == workspace_path(tmp_path).resolve()
    [finished] = rec.of("DISCOVER_FINISHED")
    assert finished == {
        "type": "DISCOVER_FINISHED", "job_id": "dj-1", "idea_id": "idea-1", "turn_id": "turn-1", "status": "success",
        "output": '{"type":"text","text":"ok"}', "error": None, "session_id": "new-session", "session_reset": False,
    }
    logs = rec.of("LOG_STREAM")
    assert logs and all(m["job_id"] == "dj-1" and m["idea_id"] == "idea-1" and "task_id" not in m for m in logs)
    assert "thinking" in rec.output()


async def test_known_session_resumes_with_only_the_message(repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    rec, fake = Recorder(), FakeClaude(tmp_path, monkeypatch)
    await discover_executor(repo, tmp_path, rec, fake).run_discover_job(discover_job(session_id="sess-9"))
    [call] = fake.calls()
    args = call["args"]
    assert args[args.index("--resume") + 1] == "sess-9"
    assert args[args.index("--") + 1] == "Quero um carrinho"
    finished = rec.of("DISCOVER_FINISHED")[0]
    assert (finished["status"], finished["session_id"], finished["session_reset"]) == ("success", "sess-9", False)


async def test_missing_session_retries_once_with_transcript(repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    rec, fake = Recorder(), FakeClaude(tmp_path, monkeypatch)
    await discover_executor(repo, tmp_path, rec, fake).run_discover_job(discover_job(session_id="gone"))
    first, second = fake.calls()
    assert "--resume" in first["args"] and "--resume" not in second["args"]
    prompt = second["args"][second["args"].index("--") + 1]
    assert "You refine ideas." in prompt and "### Agente\nOlá" in prompt and "Quero um carrinho" in prompt
    finished = rec.of("DISCOVER_FINISHED")[0]
    assert (finished["status"], finished["session_id"], finished["session_reset"]) == ("success", "new-session", True)
    assert any(m["stream"] == "system" and "sess" in m["chunk"].lower() for m in rec.of("LOG_STREAM"))


def sent_prompt(call: dict[str, Any]) -> str:
    return str(call["prompt"])


async def test_new_session_with_history_sends_the_transcript(repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A restarted conversation has no session but keeps its history: the new session gets it (D3, CA-05)."""
    rec, fake = Recorder(), FakeClaude(tmp_path, monkeypatch)
    await discover_executor(repo, tmp_path, rec, fake).run_discover_job(discover_job())
    [call] = fake.calls()
    assert "--resume" not in call["args"]
    prompt = sent_prompt(call)
    assert prompt.count("## Histórico da conversa") == 1
    assert "## Histórico da conversa\n### Usuário\nOi\n\n### Agente\nOlá" in prompt
    assert prompt.index("## Histórico da conversa") < prompt.index("## Mensagem do usuário\nQuero um carrinho")


IDEA_CONTEXT = (
    "## Contexto da ideia\n\nMaterial de referência.\n\n### Arquivos (1)\n\n"
    "===== INÍCIO DO ARQUIVO 1 de 1: regras.md =====\nSó admins.\n===== FIM DO ARQUIVO 1 de 1: regras.md ====="
)


def test_idea_context_goes_between_the_project_and_the_history_of_a_new_session() -> None:
    prompt = build_discover_prompt(discover_job(idea_context=IDEA_CONTEXT), with_context=True)

    assert prompt.count(IDEA_CONTEXT) == 1
    assert prompt.index("## Projeto") < prompt.index(IDEA_CONTEXT) < prompt.index("## Histórico da conversa")
    assert prompt.rstrip().endswith("## Mensagem do usuário\nQuero um carrinho")


def test_a_resumed_session_never_gets_the_idea_context() -> None:
    assert build_discover_prompt(discover_job(idea_context=IDEA_CONTEXT), with_context=False) == "Quero um carrinho"


@pytest.mark.parametrize("idea_context", [None, ""])
def test_without_idea_context_the_prompt_is_the_one_of_before(idea_context: str | None) -> None:
    assert build_discover_prompt(discover_job(idea_context=idea_context), with_context=True) == build_discover_prompt(
        discover_job(), with_context=True
    )
    assert "Contexto da ideia" not in build_discover_prompt(discover_job(idea_context=idea_context), with_context=True)


async def test_the_agent_of_a_new_session_receives_the_idea_context(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rec, fake = Recorder(), FakeClaude(tmp_path, monkeypatch)
    await discover_executor(repo, tmp_path, rec, fake).run_discover_job(discover_job(idea_context=IDEA_CONTEXT))
    [call] = fake.calls()
    assert "--resume" not in call["args"] and IDEA_CONTEXT in sent_prompt(call)


async def test_the_agent_of_a_resumed_session_does_not_receive_the_idea_context(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rec, fake = Recorder(), FakeClaude(tmp_path, monkeypatch)
    await discover_executor(repo, tmp_path, rec, fake).run_discover_job(
        discover_job(session_id="sess-9", idea_context=IDEA_CONTEXT)
    )
    [call] = fake.calls()
    assert sent_prompt(call) == "Quero um carrinho"


async def test_a_lost_session_gives_the_idea_context_again_to_the_new_one(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rec, fake = Recorder(), FakeClaude(tmp_path, monkeypatch)
    await discover_executor(repo, tmp_path, rec, fake).run_discover_job(
        discover_job(session_id="gone", idea_context=IDEA_CONTEXT)
    )
    first, second = fake.calls()
    assert IDEA_CONTEXT not in sent_prompt(first) and IDEA_CONTEXT in sent_prompt(second)


async def test_a_new_session_with_an_idea_context_at_the_product_limit_still_starts_the_agent(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R1 (PR 500): 200,000 characters of files (`IDEA_CONTEXT_CHARS_MAX`), here 3 bytes each in UTF-8, exceed the
    exec limits (128 KiB per argument on Linux, 1 MiB of argv + env on macOS): the prompt goes on stdin instead."""
    idea_context = "## Contexto da ideia\n\n" + "€" * 200_000
    rec, fake = Recorder(), FakeClaude(tmp_path, monkeypatch)
    await discover_executor(repo, tmp_path, rec, fake).run_discover_job(discover_job(idea_context=idea_context))

    finished = rec.of("DISCOVER_FINISHED")[-1]
    assert finished["status"] == "success", finished["error"]
    [call] = fake.calls()
    assert idea_context in sent_prompt(call)
    assert sum(len(arg.encode()) for arg in call["args"]) < 128 * 1024
    assert call["env_prompt"] == ""


async def test_known_session_does_not_resend_the_history(repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    rec, fake = Recorder(), FakeClaude(tmp_path, monkeypatch)
    await discover_executor(repo, tmp_path, rec, fake).run_discover_job(discover_job(session_id="sess-9"))
    [call] = fake.calls()
    assert "## Histórico da conversa" not in sent_prompt(call) and "### Agente" not in sent_prompt(call)


async def test_first_turn_of_an_idea_has_no_history(repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    rec, fake = Recorder(), FakeClaude(tmp_path, monkeypatch)
    await discover_executor(repo, tmp_path, rec, fake).run_discover_job(discover_job(transcript=""))
    [call] = fake.calls()
    prompt = sent_prompt(call)
    assert "## Histórico da conversa" not in prompt
    assert "You refine ideas." in prompt and prompt.rstrip().endswith("## Mensagem do usuário\nQuero um carrinho")


async def test_missing_session_fallback_sends_the_history_once(repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    rec, fake = Recorder(), FakeClaude(tmp_path, monkeypatch)
    await discover_executor(repo, tmp_path, rec, fake).run_discover_job(discover_job(session_id="gone"))
    first, second = fake.calls()
    assert "## Histórico da conversa" not in sent_prompt(first)
    assert sent_prompt(second).count("## Histórico da conversa") == 1
    assert rec.of("DISCOVER_FINISHED")[0]["session_reset"] is True


def test_history_cut_by_the_backend_is_sent_as_is() -> None:
    """The backend cuts the transcript at TRANSCRIPT_LIMIT and marks the cut; the runner neither cuts nor drops it."""
    transcript = "[… histórico anterior omitido …]\n\n" + "### Agente\n" + "x" * 199_000
    prompt = build_discover_prompt(discover_job(transcript=transcript), with_context=True)
    assert f"## Histórico da conversa\n{transcript}\n\n## Mensagem do usuário" in prompt


async def test_other_failures_are_not_retried(repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    rec = Recorder()
    executor = Executor(repo.parent, rec, data_dir=tmp_path / "data", discover_command=": {tool_flags} {session_flags} {prompt}; echo boom >&2; exit 2")
    await executor.run_discover_job(discover_job(session_id="sess-9"))
    finished = rec.of("DISCOVER_FINISHED")[0]
    assert finished["status"] == "failed" and "code 2" in finished["error"]
    assert finished["session_reset"] is False and finished["session_id"] is None


async def test_discover_does_not_wait_for_the_repo_lock(repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    rec, fake = Recorder(), FakeClaude(tmp_path, monkeypatch)
    executor = discover_executor(repo, tmp_path, rec, fake)
    executor.submit(card_job([{"name": "Slow", "command": "echo start; sleep 30"}]))
    await wait_for(lambda: "start" in rec.output())
    await asyncio.wait_for(executor.run_discover_job(discover_job()), 10)
    assert rec.of("DISCOVER_FINISHED")[0]["status"] == "success"
    assert not rec.of("JOB_FINISHED")
    executor.cancel("job-1")
    await wait_for(lambda: rec.of("JOB_FINISHED"))


async def test_cancel_reports_cancelled(repo: Path, tmp_path: Path) -> None:
    rec = Recorder()
    executor = Executor(repo.parent, rec, data_dir=tmp_path / "data", discover_command=": {tool_flags} {session_flags} {prompt}; echo go; sleep 30")
    executor.submit(discover_job())
    await wait_for(lambda: "go" in rec.output())
    assert executor.cancel("dj-1")
    await wait_for(lambda: rec.of("DISCOVER_FINISHED"))
    finished = rec.of("DISCOVER_FINISHED")[0]
    assert (finished["status"], finished["turn_id"], finished["idea_id"]) == ("cancelled", "turn-1", "idea-1")
    await wait_for(lambda: executor.active_jobs == [])


async def test_discover_disallows_idea_tools(repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert "mcp__agentic-dev__*idea*" in DISCOVER_MCP_DENIED
    rec, fake = Recorder(), FakeClaude(tmp_path, monkeypatch)
    await discover_executor(repo, tmp_path, rec, fake).run_discover_job(discover_job())
    args = fake.calls()[0]["args"]
    denied = args[args.index("--disallowedTools") + 1 : args.index("--")]
    assert "mcp__agentic-dev__*idea*" in denied
    assert "Edit,Write,NotebookEdit" in denied and set(LEGACY_MCP_DENIED) <= set(denied)
    # Discover keeps today's three denials: the fixed blocks are for card jobs only (D6).
    assert "mcp__agentic-dev__approve_epic" not in denied and "mcp__*__approve_epic" not in denied
    assert set(DEFAULT_POLICY.read_only_denied()) <= set(denied)
    assert "Bash(gh pr view:*)" in args[args.index("--allowedTools") + 1 : args.index("--disallowedTools")]
    assert "--permission-mode" not in args


async def test_discover_writes_are_reverted(repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (repo / "README.md").write_text("demo\n")
    git(repo, "add", "README.md")
    git(repo, "commit", "-q", "-m", "readme")
    rec, fake = Recorder(), FakeClaude(tmp_path, monkeypatch)
    await discover_executor(repo, tmp_path, rec, fake).run_discover_job(discover_job(message="WRITE please"))
    assert rec.of("DISCOVER_FINISHED")[0]["status"] == "success"
    workspace = workspace_path(tmp_path)
    # The file created in the common folder is removed and the repository's worktree is restored (D4).
    assert sorted(p.name for p in workspace.iterdir()) == ["repo"]
    assert not (workspace / "repo" / "scribble.txt").exists()
    assert (workspace / "repo" / "README.md").read_text() == "demo\n"
    assert git(workspace / "repo", "status", "--porcelain") == ""
    assert "repo/README.md, repo/scribble.txt, scribble.txt" in rec.output()


API_REPOSITORY_ID = "1a2b3c4d-5e6f-4a7b-8c9d-0e1f2a3b4c5d"
API_URL = "https://github.com/acme/api"


def api_clone(repo: Path, tmp_path: Path) -> Path:
    """A second repository of the project, cloned at `<root>/api`, one commit ahead of `repo`."""
    api = tmp_path / "api"
    subprocess.run(["git", "clone", "-q", str(repo), str(api)], check=True)
    git(api, "remote", "set-url", "origin", f"{API_URL}.git")
    git(api, "config", "user.email", "t@example.com")
    git(api, "config", "user.name", "Test")
    (api / "API.md").write_text("api\n")
    git(api, "add", "API.md")
    git(api, "commit", "-q", "-m", "api")
    # As if pushed: the workspace reads `origin/main`, not the developer's branch.
    git(api, "update-ref", "refs/remotes/origin/main", "HEAD")
    return api


def multi_repo_job(**extra: object) -> dict[str, Any]:
    """A discover turn of a project with two repositories (v16, D4)."""
    return discover_job(
        repositories=[
            {"repository_id": PROJECT_ID, "repo_url": REPO_URL, "base_branch": "main", "label": "Web", "folder": "repo"},
            {"repository_id": API_REPOSITORY_ID, "repo_url": API_URL, "base_branch": "main", "label": "Backend",
             "folder": "api"},
        ],
        **extra,
    )


def test_discover_prompt_lists_the_workspace_repositories() -> None:
    prompt = build_discover_prompt(multi_repo_job(), with_context=True)
    assert "## Repositórios do projeto" in prompt
    assert "- `repo/`: Web (branch base: `main`)" in prompt
    assert "- `api/`: Backend (branch base: `main`)" in prompt
    assert prompt.index("## Repositórios do projeto") < prompt.index("## Mensagem do usuário")
    # A backend without `repositories` still gets its single repository listed, in the same layout.
    assert "- `repo/`: repo (branch base: `main`)" in build_discover_prompt(discover_job(), with_context=True)
    # A resumed session already has the list.
    assert build_discover_prompt(multi_repo_job(), with_context=False) == "Quero um carrinho"


async def test_a_multi_repository_turn_reads_every_repository_from_the_common_folder(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    api = api_clone(repo, tmp_path)
    rec, fake = Recorder(), FakeClaude(tmp_path, monkeypatch)
    executor = discover_executor(repo, tmp_path, rec, fake)
    measured: list[tuple[str, Path]] = []
    executor.on_clone_used = lambda repository_id, clone: measured.append((repository_id, clone))

    await executor.run_discover_job(multi_repo_job(message="WRITE please"))

    assert rec.of("DISCOVER_FINISHED")[0]["status"] == "success"
    [call] = fake.calls()
    workspace = workspace_path(tmp_path)
    assert Path(str(call["cwd"])).resolve() == workspace.resolve()
    assert "- `api/`: Backend" in sent_prompt(call)
    assert sorted(p.name for p in workspace.iterdir()) == ["api", "repo"]
    assert git(workspace / "api", "rev-parse", "HEAD") == git(api, "rev-parse", "HEAD")
    assert (workspace / "api" / "API.md").read_text() == "api\n"
    for child in ("api", "repo"):
        assert git(workspace / child, "branch", "--show-current").strip() == ""  # detached
        assert git(workspace / child, "status", "--porcelain") == ""  # the agent's writes were reverted
    assert sorted(measured) == sorted([(PROJECT_ID, repo), (API_REPOSITORY_ID, api)])


async def test_a_turn_without_a_repository_left_removes_its_worktree(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    api_clone(repo, tmp_path)
    rec, fake = Recorder(), FakeClaude(tmp_path, monkeypatch)
    executor = discover_executor(repo, tmp_path, rec, fake)
    await executor.run_discover_job(multi_repo_job())
    await executor.run_discover_job(discover_job(job_id="dj-2"))
    assert [m["status"] for m in rec.of("DISCOVER_FINISHED")] == ["success", "success"]
    assert [p.name for p in workspace_path(tmp_path).iterdir()] == ["repo"]


async def test_a_turn_with_a_clone_missing_fails_naming_the_repository(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D4/D6: the turn starts only with every clone ready; the missing one is named and reported by itself."""
    rec, fake = Recorder(), FakeClaude(tmp_path, monkeypatch)
    executor = discover_executor(repo, tmp_path, rec, fake)
    misses: list[tuple[str, str, str, Path | None]] = []

    async def on_clone_missing(repository_id: str, repo_url: str, reason: str, path: Path | None) -> None:
        misses.append((repository_id, repo_url, reason, path))

    executor.on_clone_missing = on_clone_missing
    await executor.run_discover_job(multi_repo_job())

    finished = rec.of("DISCOVER_FINISHED")[0]
    assert (finished["status"], finished["error_code"]) == ("failed", "clone_missing")
    assert "Clone de Backend indisponível" in finished["error"] and "Web" not in finished["error"]
    assert misses == [(API_REPOSITORY_ID, API_URL, "missing", tmp_path / "api")]
    assert fake.calls() == [] and not workspace_path(tmp_path).exists()


@pytest.mark.parametrize("folder", ["../escape", ".git", "Repo"])
async def test_an_unsafe_or_repeated_folder_fails_the_turn(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, folder: str
) -> None:
    rec, fake = Recorder(), FakeClaude(tmp_path, monkeypatch)
    job = multi_repo_job()
    job["repositories"][1]["folder"] = folder
    await discover_executor(repo, tmp_path, rec, fake).run_discover_job(job)
    finished = rec.of("DISCOVER_FINISHED")[0]
    assert finished["status"] == "failed" and "Pasta inválida ou repetida" in finished["error"]
    assert "error_code" not in finished and fake.calls() == []


async def test_the_first_mount_removes_the_legacy_worktree_and_the_session_restarts(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D4: the session of the legacy worktree is not found from the workspace; the turn restarts once from the
    history (`session_reset`) and the legacy worktree is gone."""
    legacy = tmp_path / "data" / "worktrees" / PROJECT_ID / "discover"
    legacy.parent.mkdir(parents=True)
    git(repo, "worktree", "add", "-q", "--detach", str(legacy), "main")
    rec, fake = Recorder(), FakeClaude(tmp_path, monkeypatch)

    await discover_executor(repo, tmp_path, rec, fake).run_discover_job(discover_job(session_id="gone"))

    finished = rec.of("DISCOVER_FINISHED")[0]
    assert (finished["status"], finished["session_reset"], finished["session_id"]) == ("success", True, "new-session")
    assert not legacy.exists()
    assert len(git(repo, "worktree", "list").splitlines()) == 2  # the clone and the workspace's worktree


async def test_unknown_dispatch_type_is_ignored(repo: Path, tmp_path: Path) -> None:
    executor = Executor(repo.parent, Recorder(), data_dir=tmp_path / "data")
    executor.submit({"type": "SOMETHING_ELSE", "job_id": "x"})
    assert executor.active_jobs == []


# ---------- usage (feature 020) ----------

USAGE_EVENTS: tuple[dict[str, object], ...] = (
    {"type": "assistant", "message": {"id": "m1", "model": "m", "content": [], "usage": {"input_tokens": 10, "output_tokens": 20}}},
    {"type": "result", "subtype": "success", "is_error": False, "result": "done",
     "usage": {"input_tokens": 10, "output_tokens": 20}, "total_cost_usd": 0.25, "duration_ms": 900, "num_turns": 2,
     "modelUsage": {"m": {"inputTokens": 10, "outputTokens": 20, "costUSD": 0.25}}},
)


async def test_finished_step_reports_complete_usage(repo: Path, tmp_path: Path) -> None:
    rec = Recorder()
    await Executor(repo.parent, rec).run_card_job(card_job([{"name": "A", "command": events_command(tmp_path, *USAGE_EVENTS)}]))
    usage = rec.of("AGENT_RUN_FINISHED")[0]["usage"]
    assert (usage["state"], usage["input_tokens"], usage["output_tokens"], usage["cost_usd"]) == ("complete", 10, 20, 0.25)
    assert (usage["duration_ms"], usage["num_turns"], [m["model"] for m in usage["models"]]) == (900, 2, ["m"])
    assert [(s["position"], s["model"], s["input_tokens"], s["output_tokens"]) for s in usage["steps"]] == [(1, "m", 10, 20)]
    assert (usage["output_chars"], usage["output_kind"], usage["truncated"]) == (4, "text", False)


async def test_custom_command_reports_no_usage(repo: Path) -> None:
    rec = Recorder()
    await Executor(repo.parent, rec).run_card_job(card_job([{"name": "A", "command": "echo hi"}]))
    assert "usage" not in rec.of("AGENT_RUN_FINISHED")[0]


async def test_cancelled_step_reports_partial_usage(repo: Path, tmp_path: Path) -> None:
    script = tmp_path / "events.jsonl"
    event = {"type": "assistant", "parent_tool_use_id": None,
             "message": {"id": "m1", "model": "m", "usage": {"input_tokens": 10, "output_tokens": 20},
                                              "content": [{"type": "text", "text": "working"},
                                                          {"type": "tool_use", "id": "t1", "name": "Bash",
                                                           "input": {"command": 'git commit -m "texto"'}}]}}
    script.write_text(json.dumps(event) + "\n")
    rec = Recorder()
    executor = Executor(repo.parent, rec)
    executor.submit(card_job([{"name": "Slow", "command": f"cat {script}; sleep 30"}]))
    # The text is logged only once the parser has read the event.
    await wait_for(lambda: "working" in rec.output())
    assert executor.cancel("job-1")
    await wait_for(lambda: rec.of("AGENT_RUN_FINISHED"))
    run = rec.of("AGENT_RUN_FINISHED")[0]
    assert run["status"] == "cancelled"
    assert (run["usage"]["state"], run["usage"]["input_tokens"], run["usage"]["cost_usd"]) == ("partial", 10, None)
    # CA-05: the steps collected before the cut are sent too.
    assert run["usage"]["steps"] == [
        {"position": 1, "model": "m", "input_tokens": 10, "output_tokens": 20, "cache_read_tokens": 0,
         "cache_write_tokens": 0, "text_chars": 7, "origin": "main", "tools": [{"name": "Bash", "target": "git commit"}]}
    ]


async def test_discover_turn_reports_usage(repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FAKE_CLAUDE_USAGE", "1")
    rec, fake = Recorder(), FakeClaude(tmp_path, monkeypatch)
    await discover_executor(repo, tmp_path, rec, fake).run_discover_job(discover_job())
    usage = rec.of("DISCOVER_FINISHED")[0]["usage"]
    assert (usage["state"], usage["input_tokens"], usage["cost_usd"]) == ("complete", 10, 0.5)


async def test_discover_retry_sums_both_attempts(repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FAKE_CLAUDE_USAGE", "1")
    rec, fake = Recorder(), FakeClaude(tmp_path, monkeypatch)
    await discover_executor(repo, tmp_path, rec, fake).run_discover_job(discover_job(session_id="gone"))
    finished = rec.of("DISCOVER_FINISHED")[0]
    assert finished["session_reset"] is True
    # The failed attempt never reached its result: the turn's cost is unknown, its tokens add up.
    assert (finished["usage"]["state"], finished["usage"]["input_tokens"], finished["usage"]["cost_usd"]) == ("partial", 20, None)
    # The steps of both attempts are concatenated and renumbered.
    assert [step["position"] for step in finished["usage"]["steps"]] == [1, 2]


async def test_a_replayed_discover_turn_starts_again_at_the_root(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The lost session's `cd backend` must not leak into the replayed turn's own parser (ADR D2)."""
    monkeypatch.setenv("FAKE_CLAUDE_SHELL", "1")
    rec, fake = Recorder(), FakeClaude(tmp_path, monkeypatch)
    await discover_executor(repo, tmp_path, rec, fake).run_discover_job(discover_job(session_id="gone"))
    finished = rec.of("DISCOVER_FINISHED")[0]
    assert finished["session_reset"] is True
    targets = [tool["target"] for step in finished["usage"]["steps"] for tool in step["tools"]]
    assert targets == ["cd", "cat a.py"]


def test_card_prompt_uses_the_column_and_board_names_when_sent() -> None:
    """Feature 026: custom columns have keys like c_1a2b3c4d; the name reads better to the agent."""
    step = {"name": "Dev", "prompt": "Implement it", "skills": []}
    named = card_job([], column="c_1a2b3c4d", column_name="Spec review", board_name="Speckit")
    assert "(Kanban column: Spec review, board: Speckit)" in build_card_prompt(named, step)
    # Older servers only send the key.
    assert "(Kanban column: doing)" in build_card_prompt(card_job([]), step)



# ---------- job worktrees (feature 028) ----------


def clone_state(repo: Path) -> tuple[str, str, str]:
    return git(repo, "branch", "--show-current"), git(repo, "rev-parse", "HEAD"), git(repo, "status", "--porcelain")


async def test_card_job_runs_in_its_worktree_and_reports_its_head(repo: Path, tmp_path: Path) -> None:
    before = clone_state(repo)
    rec = Recorder()
    executor = Executor(repo.parent, rec, data_dir=tmp_path / "data")
    commit = "echo code > app.py && git add app.py && git commit -q -m work && pwd"
    await executor.run_card_job(card_job([{"name": "Dev", "command": commit, "can_write": True}]))
    worktree = tmp_path / "data" / "worktrees" / PROJECT_ID / "cards" / "task-1"
    finished = rec.of("JOB_FINISHED")[0]
    assert finished["status"] == "success", rec.messages
    assert Path(rec.of("AGENT_RUN_FINISHED")[0]["output"]).resolve() == worktree.resolve()
    assert finished["commit_hash"] == git(worktree, "rev-parse", "--short=12", "HEAD").strip()
    assert git(worktree, "log", "-1", "--format=%s").strip() == "work"
    assert clone_state(repo) == before


async def test_first_system_line_names_the_worktree(repo: Path) -> None:
    rec = Recorder()
    executor = Executor(repo.parent, rec)
    await executor.run_card_job(card_job([{"name": "A", "command": "echo ok"}]))
    first = next(m for m in rec.of("LOG_STREAM") if m["stream"] == "system")
    assert str(executor.worktrees_of(PROJECT_ID, repo).card_path("task-1")) in first["chunk"]
    # JOB_STARTED only once the worktree is ready (R25).
    kinds = [m["type"] for m in rec.messages if m["type"] != "LOG_STREAM"]
    assert kinds[0] == "JOB_STARTED"


async def test_card_worktree_is_reused_across_columns(repo: Path) -> None:
    executor = Executor(repo.parent, Recorder())
    await executor.run_card_job(card_job([{"name": "Dev", "command": "echo code > app.py", "can_write": True}]))
    rec = Recorder()
    executor.emit = rec
    await executor.run_card_job(card_job([{"name": "Reviewer", "command": "cat app.py"}], column="review", job_id="job-2"))
    assert rec.of("AGENT_RUN_FINISHED")[0]["output"] == "code"


async def test_pull_request_is_ensured_from_the_worktree(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[Path] = []

    async def fake_ensure(path: Path, branch: str, base: str, title: str, body: str) -> str:
        calls.append(path)
        return "https://example.com/pr/1"

    monkeypatch.setattr("agentic_runner.executor.github.ensure_pull_request", fake_ensure)
    rec = Recorder()
    executor = Executor(repo.parent, rec)
    await executor.run_card_job(card_job([{"name": "A", "command": "echo ok"}], actions=["ensure_pull_request"]))
    assert rec.of("JOB_FINISHED")[0]["status"] == "success"
    assert calls == [executor.worktrees_of(PROJECT_ID, repo).card_path("task-1")]
    assert "Pull request: https://example.com/pr/1" in rec.output()


async def test_parallel_jobs_only_revert_their_own_worktree(repo: Path) -> None:
    before = clone_state(repo)
    rec = Recorder()
    executor = Executor(repo.parent, rec)
    await executor.slots.set_limit(2)
    writer = card_job([{"name": "Dev", "command": "sleep 0.3; echo code > app.py", "can_write": True}])
    reader = card_job(
        [{"name": "Reviewer", "command": "echo junk > junk.txt; sleep 1; echo done"}],
        task_id="task-2", job_id="job-2", branch_name="feature/other",
    )
    await asyncio.gather(executor.run_card_job(writer), executor.run_card_job(reader))
    assert [m["status"] for m in rec.of("JOB_FINISHED")] == ["success", "success"]
    mine, other = executor.worktrees_of(PROJECT_ID, repo).card_path("task-1"), executor.worktrees_of(PROJECT_ID, repo).card_path("task-2")
    assert (mine / "app.py").read_text() == "code\n"
    assert not (other / "junk.txt").exists() and not (other / "app.py").exists()
    reader_run = next(r for r in rec.of("AGENT_RUN_FINISHED") if r["job_id"] == "job-2")
    assert reader_run["warnings"] == [{"code": "write_attempt", "detail": "Reverted: junk.txt"}]
    assert clone_state(repo) == before


async def test_job_waiting_for_a_slot_can_be_cancelled(repo: Path) -> None:
    rec = Recorder()
    executor = Executor(repo.parent, rec)
    await executor.slots.acquire()  # the only slot is taken
    executor.submit(card_job([{"name": "A", "command": "echo never"}]))
    await asyncio.sleep(0.1)
    assert not rec.of("JOB_STARTED")
    assert executor.cancel("job-1")
    await wait_for(lambda: rec.of("JOB_FINISHED"))
    assert rec.of("JOB_FINISHED")[0]["status"] == "cancelled"
    assert executor.slots.active == 1
    await executor.slots.release()


async def test_discover_does_not_take_a_slot(repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """FR-011: a discover turn runs even with every slot taken."""
    rec, fake = Recorder(), FakeClaude(tmp_path, monkeypatch)
    executor = discover_executor(repo, tmp_path, rec, fake)
    await executor.slots.acquire()
    await asyncio.wait_for(executor.run_discover_job(discover_job()), 10)
    assert rec.of("DISCOVER_FINISHED")[0]["status"] == "success"
    assert executor.slots.active == 1


async def test_slot_limit_runs_two_jobs_at_once_and_the_third_waits(repo: Path) -> None:
    """T034: with max_parallel 2, two card jobs in different worktrees overlap; the third waits for a slot."""
    rec = Recorder()
    executor = Executor(repo.parent, rec)
    await executor.slots.set_limit(2)
    jobs = [
        card_job([{"name": "A", "command": "sleep 0.5; echo a"}]),
        card_job([{"name": "B", "command": "sleep 1.5; echo b"}], task_id="task-2", job_id="job-2", branch_name="feature/b"),
        card_job([{"name": "C", "command": "echo c"}], task_id="task-3", job_id="job-3", branch_name="feature/c"),
    ]
    for job in jobs:
        executor.submit(job)
    await wait_for(lambda: len(rec.of("AGENT_RUN_STARTED")) == 2)
    assert executor.slots.active == 2
    assert {m["job_id"] for m in rec.of("JOB_STARTED")} == {"job-1", "job-2"}
    await wait_for(lambda: len(rec.of("JOB_FINISHED")) == 3)
    assert [m["status"] for m in rec.of("JOB_FINISHED")] == ["success"] * 3

    def index(kind: str, job_id: str) -> int:
        return next(i for i, m in enumerate(rec.messages) if m["type"] == kind and m["job_id"] == job_id)

    assert index("JOB_STARTED", "job-2") < index("JOB_FINISHED", "job-1")  # A and B overlapped
    assert index("JOB_STARTED", "job-3") > index("JOB_FINISHED", "job-1")  # C waited for A's slot
    assert len({executor.worktrees_of(PROJECT_ID, repo).card_path(t) for t in ("task-1", "task-2", "task-3")}) == 3


# ---------- worktree setup (T064) ----------


async def test_failed_setup_fails_the_job_before_any_agent(repo: Path) -> None:
    rec = Recorder()
    executor = Executor(repo.parent, rec)
    await executor.run_card_job(
        card_job([{"name": "A", "command": "echo never"}], setup_command="echo installing; echo oops >&2; exit 1")
    )
    finished = rec.of("JOB_FINISHED")[0]
    assert finished["status"] == "failed"
    assert finished["error"] == "Setup da worktree falhou (código 1); veja o log"
    assert not rec.of("AGENT_RUN_STARTED") and not rec.of("JOB_STARTED")
    assert "never" not in rec.output()
    logs = [(m["stream"], m["chunk"]) for m in rec.of("LOG_STREAM")]
    header = next(i for i, (stream, chunk) in enumerate(logs) if stream == "system" and "Setup da worktree" in chunk)
    assert logs.index(("stdout", "installing\n")) > header
    # Consecutive stderr chunks share one LOG_STREAM frame (issue #203): the setup error follows the output.
    stderr = next(chunk for stream, chunk in logs if stream == "stderr")
    assert stderr.startswith("oops\n") and "Setup da worktree falhou" in stderr
    path = executor.worktrees_of(PROJECT_ID, repo).card_path("task-1")
    assert executor.worktrees_of(PROJECT_ID, repo).read_state(path) == {"prepared": False, "setup_hash": None}


async def test_setup_runs_before_agents_in_card_jobs(repo: Path) -> None:
    rec = Recorder()
    executor = Executor(repo.parent, rec)
    await executor.run_card_job(card_job([{"name": "A", "command": "cat ready.txt"}], setup_command="echo card > ready.txt"))
    assert rec.of("JOB_FINISHED")[0]["status"] == "success", rec.messages
    assert rec.of("AGENT_RUN_FINISHED")[0]["output"] == "card"
    # JOB_STARTED only after the setup (R25).
    started = rec.messages.index(rec.of("JOB_STARTED")[0])
    setup_done = next(i for i, m in enumerate(rec.messages) if m["type"] == "LOG_STREAM" and "concluído" in m["chunk"])
    assert setup_done < started


async def test_failed_setup_fails_the_job(repo: Path) -> None:
    rec = Recorder()
    await Executor(repo.parent, rec).run_card_job(card_job([{"name": "S", "command": "echo never"}], setup_command="exit 2"))
    finished = rec.of("JOB_FINISHED")[0]
    assert (finished["status"], finished["error"]) == ("failed", "Setup da worktree falhou (código 2); veja o log")
    assert not rec.of("AGENT_RUN_STARTED")


async def test_cancel_during_setup_kills_it_and_keeps_the_worktree(repo: Path, tmp_path: Path) -> None:
    """FR-035; and a cancelled job releases nothing (R4)."""
    rec = Recorder()
    executor = Executor(repo.parent, rec)
    pid_file = tmp_path / "setup.pid"
    executor.submit(card_job([{"name": "A", "command": "echo never"}], setup_command=f"echo $$ > {pid_file}; exec sleep 30"))
    await wait_for(lambda: pid_file.exists() and pid_file.read_text().strip())
    assert executor.cancel("job-1")
    await wait_for(lambda: rec.of("JOB_FINISHED"))
    assert rec.of("JOB_FINISHED")[0]["status"] == "cancelled"
    assert not rec.of("AGENT_RUN_STARTED")
    pid = int(pid_file.read_text())
    with pytest.raises(ProcessLookupError):
        os.kill(pid, 0)
    path = executor.worktrees_of(PROJECT_ID, repo).card_path("task-1")
    assert (path / ".git").exists()
    assert executor.worktrees_of(PROJECT_ID, repo).read_state(path)["prepared"] is False


# ---------- worktree release and sync (T074) ----------


async def test_release_and_sync_run_in_the_background(repo: Path) -> None:
    executor = Executor(repo.parent, Recorder())
    await executor.run_card_job(card_job([{"name": "A", "command": "echo ok"}]))
    path = executor.worktrees_of(PROJECT_ID, repo).card_path("task-1")
    task = executor.release_worktree(PROJECT_ID, "card", "task-1")
    assert task is not None and executor.maintenance_tasks == [task]
    assert executor.active_jobs == []
    await asyncio.wait_for(task, 10)
    assert not path.exists()
    assert executor.maintenance_tasks == []
    assert executor.release_worktree(PROJECT_ID, "board", "x") is None
    await asyncio.wait_for(executor.sync_worktrees(PROJECT_ID, [], []), 10)


async def test_shutdown_cancels_pending_releases(repo: Path) -> None:
    executor = Executor(repo.parent, Recorder())
    lock = executor.worktrees_of(PROJECT_ID, repo).lock(executor.worktrees_of(PROJECT_ID, repo).card_path("task-1"))
    await lock.acquire()  # a job holds the worktree: the release waits
    task = executor.release_worktree(PROJECT_ID, "card", "task-1")
    assert task is not None
    await asyncio.sleep(0.05)
    await asyncio.wait_for(executor.shutdown(), 5)
    assert task.cancelled()
    assert executor.maintenance_tasks == []


# ---------- agent_env (provider profiles, D5) ----------

ENV_PROBE = "printf '%s|%s|%s|%s|%s' \"$ANTHROPIC_BASE_URL\" \"${{ANTHROPIC_AUTH_TOKEN:+token-set}}\" \"$OTHER_KEY\" \"$AGENTIC_AGENT_NAME\" \"{model_flags}\""


async def test_agent_env_reaches_the_agent_process_with_the_model_flag(repo: Path) -> None:
    rec = Recorder()
    executor = Executor(repo.parent, rec, agent_command=ENV_PROBE)
    env = {"ANTHROPIC_BASE_URL": "https://provider.test", "ANTHROPIC_AUTH_TOKEN": "tok-1"}
    await executor.run_card_job(card_job([{"name": "Dev", "model": "glm-4.6", "agent_env": env}]))
    assert rec.of("JOB_FINISHED")[0]["status"] == "success", rec.messages
    assert "https://provider.test|token-set||Dev|--model glm-4.6" in rec.output()


async def test_agent_env_ignores_keys_outside_the_allowlist(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("OTHER_KEY", raising=False)
    # The runner inherits the process environment, so a token exported by the host (e.g. the
    # agent's own credentials) would reach the probe and hide the allowlist being tested.
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)
    rec = Recorder()
    executor = Executor(repo.parent, rec, agent_command=ENV_PROBE)
    env = {"ANTHROPIC_BASE_URL": "https://p.test", "OTHER_KEY": "leaked", "PATH": "/nowhere"}
    await executor.run_card_job(card_job([{"name": "Dev", "agent_env": env}]))
    assert rec.of("JOB_FINISHED")[0]["status"] == "success", rec.messages
    assert "https://p.test|||Dev|" in rec.output() and "leaked" not in rec.output()


async def test_agentic_agent_effort_reaches_custom_commands(repo: Path) -> None:
    # D9/D15: every agent process sees AGENTIC_AGENT_EFFORT, empty when the step has no effort.
    rec = Recorder()
    executor = Executor(repo.parent, rec, agent_command="printf '[%s|%s]' \"$AGENTIC_AGENT_EFFORT\" \"$AGENTIC_AGENT_MODEL\"")
    await executor.run_card_job(
        card_job([{"name": "High", "model": "opus", "effort": "high"}, {"name": "Plain", "model": "opus"}])
    )
    assert rec.of("JOB_FINISHED")[0]["status"] == "success", rec.messages
    assert "[high|opus]" in rec.output()
    assert "[|opus]" in rec.output()


async def test_agentic_variables_win_over_agent_env(repo: Path) -> None:
    rec = Recorder()
    probe = "printf '%s|%s' \"$AGENTIC_AGENT_NAME\" \"$AGENTIC_AGENT_EFFORT\""
    executor = Executor(repo.parent, rec, agent_command=probe)
    env = {"AGENTIC_AGENT_NAME": "evil", "AGENTIC_AGENT_EFFORT": "evil"}
    await executor.run_card_job(card_job([{"name": "Dev", "effort": "max", "agent_env": env}]))
    assert "Dev|max" in rec.output() and "evil" not in rec.output()


async def test_step_without_agent_env_keeps_the_inherited_environment(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "https://inherited.test")
    rec = Recorder()
    await Executor(repo.parent, rec, agent_command=ENV_PROBE).run_card_job(card_job([{"name": "Dev"}]))
    assert "https://inherited.test|" in rec.output()


async def test_runner_settings_do_not_reach_the_agent(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # The runner's token and home stay out of the agents' environment (D16).
    monkeypatch.setenv("AGENTIC_RUNNER_TOKEN", "agd_pat_secret-runner-token")
    monkeypatch.setenv("AGENTIC_RUNNER_HOME", "/runner/home")
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "https://inherited.test")
    probe = "printf '[%s|%s|%s]' \"$AGENTIC_RUNNER_TOKEN\" \"$AGENTIC_RUNNER_HOME\" \"$ANTHROPIC_BASE_URL\""
    rec = Recorder()
    await Executor(repo.parent, rec, agent_command=probe).run_card_job(card_job([{"name": "Dev"}]))
    assert "[||https://inherited.test]" in rec.output()


SENTINEL = "sk-sentinel-7f3a9c"


def test_redact_replaces_every_occurrence() -> None:
    assert redact(f"a {SENTINEL} b {SENTINEL}", SENTINEL) == "a *** b ***"
    assert redact("nothing", SENTINEL) == "nothing" and redact("text", None) == "text"


async def test_token_never_appears_in_logs_or_reports_when_the_agent_echoes_it(repo: Path) -> None:
    rec = Recorder()
    command = "echo out $ANTHROPIC_AUTH_TOKEN; echo err $ANTHROPIC_AUTH_TOKEN >&2"
    await Executor(repo.parent, rec).run_card_job(
        card_job([{"name": "Dev", "command": command, "agent_env": {"ANTHROPIC_AUTH_TOKEN": SENTINEL}}])
    )
    assert rec.of("JOB_FINISHED")[0]["status"] == "success", rec.messages
    assert "out ***" in rec.output() and "err ***" in rec.output()
    assert SENTINEL not in json.dumps(rec.messages)


async def test_token_is_redacted_from_the_failure_message(repo: Path, tmp_path: Path) -> None:
    command = events_command(
        tmp_path, {"type": "result", "subtype": "error", "is_error": True, "result": f"401 bad key {SENTINEL}"}
    )
    rec = Recorder()
    await Executor(repo.parent, rec).run_card_job(
        card_job([{"name": "Dev", "command": command, "agent_env": {"ANTHROPIC_AUTH_TOKEN": SENTINEL}}])
    )
    run = rec.of("AGENT_RUN_FINISHED")[0]
    assert run["status"] == "failed" and "401 bad key ***" in run["error"]
    assert SENTINEL not in json.dumps(rec.messages)


# ---------- size of the clone after each job (epic 3a00a718, D13) ----------


def measured_after_finish(rec: Recorder, executor: Executor) -> list[tuple[str, Path]]:
    """Records `on_clone_used` calls in `rec`, so a test sees them in order with the *_FINISHED messages."""
    calls: list[tuple[str, Path]] = []

    def used(project_id: str, clone: Path) -> None:
        calls.append((project_id, clone))
        rec.messages.append({"type": "MEASURE", "project_id": project_id})

    executor.on_clone_used = used
    return calls


async def test_card_job_asks_for_the_size_after_job_finished(repo: Path) -> None:
    rec = Recorder()
    executor = Executor(repo.parent, rec)
    calls = measured_after_finish(rec, executor)
    await executor.run_card_job(card_job([{"name": "A", "command": "exit 1"}]))
    assert rec.of("JOB_FINISHED")[0]["status"] == "failed"
    # Failed or not, the job used the clone: its status goes first, then the measurement (RNF-04).
    assert calls == [(PROJECT_ID, repo)]
    assert [m["type"] for m in rec.messages][-2:] == ["JOB_FINISHED", "MEASURE"]


async def test_job_without_its_clone_asks_for_no_size(tmp_path: Path) -> None:
    rec = Recorder()
    executor = Executor(tmp_path / "code", rec)
    calls = measured_after_finish(rec, executor)
    await executor.run_card_job(card_job([{"name": "A", "command": "echo ok"}]))
    assert rec.of("JOB_FINISHED")[0]["status"] == "failed" and calls == []


async def test_discover_turn_asks_for_the_size_after_discover_finished(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rec, fake = Recorder(), FakeClaude(tmp_path, monkeypatch)
    executor = discover_executor(repo, tmp_path, rec, fake)
    calls = measured_after_finish(rec, executor)
    await executor.run_discover_job(discover_job())
    assert calls == [(PROJECT_ID, repo)]
    assert [m["type"] for m in rec.messages][-2:] == ["DISCOVER_FINISHED", "MEASURE"]


async def test_measurement_runs_outside_the_slots_and_coalesces(repo: Path) -> None:
    """D13, RNF-04, RF-31: a slow measurement neither delays the job's status nor holds a slot, and the jobs
    that end meanwhile give one more measurement, not one each."""
    from agentic_runner.repo_stats import SizeMeter

    started, release = threading.Event(), threading.Event()
    sizes: list[Path] = []

    def measure(path: Path) -> int:
        sizes.append(path)
        started.set()
        release.wait(10)
        return 1

    rec = Recorder()
    executor = Executor(repo.parent, rec)
    await executor.slots.set_limit(1)
    meter = SizeMeter(rec, measure=measure)
    executor.on_clone_used = meter.request
    job = card_job([{"name": "A", "command": "echo ok"}])
    try:
        await asyncio.wait_for(executor.run_card_job(job), 10)
        await asyncio.to_thread(started.wait, 10)
        # The measurement is still running: the only slot is free and two more jobs end meanwhile.
        await asyncio.wait_for(executor.run_card_job(job), 10)
        await asyncio.wait_for(executor.run_card_job(job), 10)
        assert [m["status"] for m in rec.of("JOB_FINISHED")] == ["success"] * 3
        assert rec.of("REPO_STATS") == []
    finally:
        release.set()
    await meter.wait()
    assert len(sizes) == 2
    assert [m["repository_id"] for m in rec.of("REPO_STATS")] == [PROJECT_ID, PROJECT_ID]


async def test_failed_measurement_keeps_the_job_status(repo: Path) -> None:
    """RF-33: a measurement that fails sends nothing and changes nothing of the job."""
    from agentic_runner.repo_stats import SizeMeter

    def measure(_: Path) -> int:
        raise OSError("disk gone")

    rec = Recorder()
    executor = Executor(repo.parent, rec)
    meter = SizeMeter(rec, measure=measure)
    executor.on_clone_used = meter.request
    await executor.run_card_job(card_job([{"name": "A", "command": "echo ok"}]))
    await meter.wait()
    assert [m["status"] for m in rec.of("JOB_FINISHED")] == ["success"]
    assert rec.of("REPO_STATS") == []


# ---------- partial clone (epic 3a00a718, D14) ----------


async def test_partial_clone_logs_that_it_needs_the_network(repo: Path) -> None:
    git(repo, "config", "remote.origin.partialclonefilter", "blob:none")
    rec = Recorder()
    await Executor(repo.parent, rec).run_card_job(card_job([{"name": "A", "command": "echo ok"}]))
    # Informative only: the job runs as usual.
    assert rec.of("JOB_FINISHED")[0]["status"] == "success"
    [note] = [m for m in rec.of("LOG_STREAM") if "Clone parcial" in m["chunk"]]
    assert note["stream"] == "system" and note["job_id"] == "job-1"
    assert "blob:none" in note["chunk"] and "exigem rede" in note["chunk"]


async def test_complete_clone_logs_nothing_about_the_network(repo: Path) -> None:
    rec = Recorder()
    await Executor(repo.parent, rec).run_card_job(card_job([{"name": "A", "command": "echo ok"}]))
    assert "Clone parcial" not in rec.output()


# ---------- jobs of a project for CLONE_DELETE (v11, D4) ----------


async def test_active_jobs_of_lists_the_project_jobs_while_they_run(repo: Path) -> None:
    rec = Recorder()
    executor = Executor(repo.parent, rec)
    executor.submit(card_job([{"name": "A", "command": "sleep 5"}]))
    await wait_for(lambda: rec.of("JOB_STARTED"))
    assert executor.active_jobs_of(PROJECT_ID) == [
        {"job_id": "job-1", "kind": "card", "label": "card Setup (coluna doing)"}
    ]
    assert executor.active_jobs_of(OTHER_PROJECT_ID) == []
    assert executor.cancel("job-1")
    await wait_for(lambda: rec.of("JOB_FINISHED"))
    assert executor.active_jobs_of(PROJECT_ID) == []


async def test_a_job_submitted_in_upper_case_is_found_by_its_canonical_id(repo: Path) -> None:
    """The state is keyed by the canonical id: an alias cannot hide a running job from a CLONE_DELETE."""
    executor = Executor(repo.parent, Recorder())
    executor.submit(card_job([{"name": "A", "command": "sleep 5"}], project_id=PROJECT_ID.upper()))
    await wait_for(lambda: executor.active_jobs_of(PROJECT_ID))
    assert executor.active_jobs_of(PROJECT_ID.upper()) == [
        {"job_id": "job-1", "kind": "card", "label": "card Setup (coluna doing)"}
    ]
    executor.cancel("job-1")
    await executor.shutdown(cancel=False)


async def test_active_jobs_at_lists_jobs_of_any_project_using_the_same_clone(repo: Path) -> None:
    """Two projects may share `<root>/<repo>`: a deletion of the folder must see the other project's job."""
    executor = Executor(repo.parent, Recorder())
    executor.submit(card_job([{"name": "A", "command": "sleep 5"}], project_id=OTHER_PROJECT_ID))
    await wait_for(lambda: executor.active_jobs_at(repo))
    assert executor.active_jobs_at(repo) == [
        {"job_id": "job-1", "kind": "card", "label": "card Setup (coluna doing)"}
    ]
    # The project-based lookup still sees nothing for the other project.
    assert executor.active_jobs_of(PROJECT_ID) == []
    assert executor.active_jobs_at(repo.parent / "other") == []
    executor.cancel("job-1")
    await executor.shutdown(cancel=False)
    assert executor.active_jobs_at(repo) == []


async def test_active_jobs_at_finds_a_job_in_a_renamed_clone(repo: Path) -> None:
    """The dispatch destination is not the real folder when the clone was renamed outside the platform (#256).

    Once `resolve_clone()` finds it by `origin`, the job must be listed under that folder, or a deletion of
    it would race the job."""
    renamed = repo.with_name("design-system")
    repo.rename(renamed)
    executor = Executor(repo.parent, Recorder())
    executor.submit(card_job([{"name": "A", "command": "sleep 5"}]))
    await wait_for(lambda: executor.active_jobs_at(renamed))
    assert executor.active_jobs_at(renamed) == [
        {"job_id": "job-1", "kind": "card", "label": "card Setup (coluna doing)"}
    ]
    assert executor.active_jobs_at(repo) == []
    executor.cancel("job-1")
    await executor.shutdown(cancel=False)
    assert executor.active_jobs_at(renamed) == []


async def test_discover_turn_active_follows_the_workspace_turn(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rec, fake = Recorder(), FakeClaude(tmp_path, monkeypatch)
    executor = discover_executor(repo, tmp_path, rec, fake)
    workspace, repositories = await executor._discover_workspace(discover_job())
    assert not executor.discover_turn_active(PROJECT_ID)
    assert not executor.discover_turn_at(repo)
    async with workspace.turn(repositories):
        assert executor.discover_turn_active(PROJECT_ID)
        assert executor.discover_turn_active(PROJECT_ID.upper())
        assert executor.discover_turn_at(repo)
        assert not executor.discover_turn_at(repo.parent / "other")
    assert not executor.discover_turn_active(PROJECT_ID)
    assert not executor.discover_turn_at(repo)
    assert executor.discover_turn_active(OTHER_PROJECT_ID) is False


async def test_known_clone_and_forget_project_drop_the_caches(repo: Path, tmp_path: Path) -> None:
    executor = Executor(repo.parent, Recorder(), data_dir=tmp_path / "data")
    worktrees = executor.worktrees_of(PROJECT_ID, repo)
    assert executor.worktrees_of(PROJECT_ID.upper(), repo) is worktrees
    assert await executor.known_clone(PROJECT_ID.upper()) == repo
    executor.forget_project(PROJECT_ID.upper(), repo)
    assert await executor.known_clone(PROJECT_ID) is None
    assert executor.worktrees_of(PROJECT_ID, repo) is not worktrees


async def test_forget_repository_drops_other_workspace_members_of_same_clone(repo: Path, tmp_path: Path) -> None:
    """R6: CloneDeleter removes worktrees of `clone` in every workspace, so `forget_repository` must drop
    members of other `repository_id`s pointing at that same clone too."""
    from agentic_runner.discover_worktree import WorkspaceRepository

    other_repo_id = "22222222-2222-4222-8222-222222222222"
    different_clone = tmp_path / "different"
    different_clone.mkdir()
    executor = Executor(repo.parent, Recorder(), data_dir=tmp_path / "data")
    ws_a = executor._workspace_of(PROJECT_ID)
    ws_b = executor._workspace_of(OTHER_PROJECT_ID)
    ws_a.members["repo"] = WorkspaceRepository(
        repository_id=PROJECT_ID, repo_url=REPO_URL, ref="main", label="a", folder="repo", origin=repo
    )
    ws_b.members["shared"] = WorkspaceRepository(
        repository_id=other_repo_id, repo_url=REPO_URL, ref="main", label="b", folder="shared", origin=repo
    )
    ws_b.members["keep"] = WorkspaceRepository(
        repository_id="33333333-3333-4333-8333-333333333333",
        repo_url="https://github.com/acme/different.git",
        ref="main",
        label="c",
        folder="keep",
        origin=different_clone,
    )

    executor.forget_repository(PROJECT_ID, repo)

    assert ws_a.folders() == set()
    assert ws_b.folders() == {"keep"}
    assert await executor.known_clone(other_repo_id) is None


# ---------- sleep inhibitor (epic 32e2969e, D4) ----------


class RecordingSleepInhibitor:
    """Counts acquisitions and releases without touching the system."""

    def __init__(self) -> None:
        self.acquired = 0
        self.released = 0

    def acquire(self) -> None:
        self.acquired += 1

    def release(self) -> None:
        self.released += 1


def test_executor_creates_the_platform_inhibitor_unless_one_is_injected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    created = RecordingSleepInhibitor()
    monkeypatch.setattr("agentic_runner.executor.create_sleep_inhibitor", lambda: created)
    assert Executor(tmp_path, Recorder()).sleep_inhibitor is created
    explicit = RecordingSleepInhibitor()
    assert Executor(tmp_path, Recorder(), sleep_inhibitor=explicit).sleep_inhibitor is explicit


def test_ignored_message_does_not_acquire_the_inhibitor(tmp_path: Path) -> None:
    inhibitor = RecordingSleepInhibitor()
    executor = Executor(tmp_path, Recorder(), sleep_inhibitor=inhibitor)
    executor.submit({"type": "UNKNOWN", "job_id": "job-ignored"})
    assert (inhibitor.acquired, inhibitor.released) == (0, 0)
    assert executor.active_jobs == []


@pytest.mark.parametrize(
    "job",
    [pytest.param(card_job([{"name": "A"}]), id="card"), pytest.param(epic_job("prepare"), id="epic"),
     pytest.param(discover_job(), id="discover")],
)
async def test_each_dispatch_kind_acquires_on_the_first_job_and_releases_on_the_last(
    tmp_path: Path, job: dict[str, Any]
) -> None:
    """The clone is missing, so every job ends quickly without an agent; the lifecycle is what matters."""
    rec = Recorder()
    inhibitor = RecordingSleepInhibitor()
    executor = Executor(tmp_path / "code", rec, sleep_inhibitor=inhibitor)
    executor.submit(job)
    assert (inhibitor.acquired, inhibitor.released) == (1, 0)
    await wait_for(lambda: executor.active_jobs == [])
    assert (inhibitor.acquired, inhibitor.released) == (1, 1)


async def test_inhibitor_follows_the_active_job_count_through_0_1_2_1_0(repo: Path) -> None:
    rec = Recorder()
    inhibitor = RecordingSleepInhibitor()
    executor = Executor(repo.parent, rec, sleep_inhibitor=inhibitor)
    await executor.slots.set_limit(2)
    executor.submit(card_job([{"name": "One", "command": "echo one; sleep 30"}]))
    await wait_for(lambda: "one" in rec.output())
    assert (inhibitor.acquired, inhibitor.released) == (1, 0)  # 0 -> 1

    executor.submit(
        card_job([{"name": "Two", "command": "echo two; sleep 30"}], task_id="task-2", job_id="job-2",
                 branch_name="feature/two")
    )
    await wait_for(lambda: "two" in rec.output())
    assert (inhibitor.acquired, inhibitor.released) == (1, 0)  # 1 -> 2 keeps the same inhibitor

    assert executor.cancel("job-1")
    await wait_for(lambda: "job-1" not in executor.active_jobs)
    assert (inhibitor.acquired, inhibitor.released) == (1, 0)  # 2 -> 1 still has an active job

    assert executor.cancel("job-2")
    await wait_for(lambda: executor.active_jobs == [])
    assert (inhibitor.acquired, inhibitor.released) == (1, 1)  # 1 -> 0


async def test_cancelled_job_releases_the_inhibitor(repo: Path) -> None:
    rec = Recorder()
    inhibitor = RecordingSleepInhibitor()
    executor = Executor(repo.parent, rec, sleep_inhibitor=inhibitor)
    executor.submit(card_job([{"name": "Slow", "command": "echo start; sleep 30"}]))
    await wait_for(lambda: "start" in rec.output())
    assert (inhibitor.acquired, inhibitor.released) == (1, 0)
    assert executor.cancel("job-1")
    await wait_for(lambda: executor.active_jobs == [])
    assert (inhibitor.acquired, inhibitor.released) == (1, 1)


async def test_shutdown_releases_the_inhibitor_with_an_active_job(repo: Path) -> None:
    rec = Recorder()
    inhibitor = RecordingSleepInhibitor()
    executor = Executor(repo.parent, rec, sleep_inhibitor=inhibitor)
    executor.submit(card_job([{"name": "Slow", "command": "echo start; sleep 30"}]))
    await wait_for(lambda: "start" in rec.output())
    await asyncio.wait_for(executor.shutdown(), 15)
    assert executor.active_jobs == []
    assert inhibitor.released >= 1


async def test_shutdown_releases_the_inhibitor_even_without_jobs(tmp_path: Path) -> None:
    inhibitor = RecordingSleepInhibitor()
    executor = Executor(tmp_path, Recorder(), sleep_inhibitor=inhibitor)
    await executor.shutdown()
    assert inhibitor.released == 1


async def test_worktree_release_and_sync_do_not_touch_the_inhibitor(repo: Path) -> None:
    """WORKTREE_RELEASE / WORKTREE_SYNC run outside the jobs and must not hold sleep inhibition (D4)."""
    rec = Recorder()
    inhibitor = RecordingSleepInhibitor()
    executor = Executor(repo.parent, rec, sleep_inhibitor=inhibitor)
    # run_card_job directly bypasses submit(): nothing was acquired, as in the maintenance path.
    await executor.run_card_job(card_job([{"name": "A", "command": "echo ok"}]))
    assert (inhibitor.acquired, inhibitor.released) == (0, 0)
    task = executor.release_worktree(PROJECT_ID, "card", "task-1")
    assert task is not None
    await asyncio.wait_for(task, 10)
    await asyncio.wait_for(executor.sync_worktrees(PROJECT_ID, [], []), 10)
    assert (inhibitor.acquired, inhibitor.released) == (0, 0)


def test_build_pr_body_formats_closes_directive_without_duplicates() -> None:
    assert build_pr_body("Implement auth", None) == "Implement auth"
    assert build_pr_body("", None) == ""
    assert build_pr_body("Implement auth\n", 123) == "Implement auth\n\nCloses #123"
    assert build_pr_body("", 123) == "Closes #123"
    assert build_pr_body("   \n", 123) == "Closes #123"
    assert build_pr_body("Implement auth\n\nCloses #123", 123) == "Implement auth\n\nCloses #123"
    assert build_pr_body("  closes #123\nDetails", 123) == "  closes #123\nDetails"
    assert build_pr_body("Closes #1230", 123) == "Closes #1230\n\nCloses #123"


async def test_card_actions_pass_pr_body_with_closes_and_keep_prompt_clean(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ensure_bodies: list[str] = []
    merge_bodies: list[str] = []

    async def fake_ensure(path: Path, branch: str, base: str, title: str, body: str) -> str:
        ensure_bodies.append(body)
        return "https://example.com/pr/1"

    async def fake_merge(path: Path, branch: str, base: str, title: str = "", body: str = "") -> str:
        merge_bodies.append(body)
        return "https://example.com/pr/1"

    monkeypatch.setattr("agentic_runner.executor.github.ensure_pull_request", fake_ensure)
    monkeypatch.setattr("agentic_runner.executor.github.merge_pull_request", fake_merge)

    rec = Recorder()
    executor = Executor(repo.parent, rec)

    with_issue = card_job(
        [{"name": "A", "command": "echo ok"}],
        description="Original description",
        actions=["ensure_pull_request", "merge_pull_request"],
        github_issue_number=123,
    )
    assert "Closes #123" not in build_card_prompt(with_issue, with_issue["steps"][0])
    await executor.run_card_job(with_issue)

    without_issue = card_job(
        [{"name": "A", "command": "echo ok"}],
        description="Plain description",
        actions=["ensure_pull_request"],
        job_id="job-2",
        github_issue_number=None,
    )
    await executor.run_card_job(without_issue)

    assert ensure_bodies == ["Original description\n\nCloses #123", "Plain description"]
    assert merge_bodies == ["Original description\n\nCloses #123"]


def test_two_repositories_sharing_clone_share_origin_lock(repo: Path, tmp_path: Path) -> None:
    """Two repository_ids pointing to the same physical clone share one origin_lock (v16)."""
    executor = Executor(repo.parent, Recorder(), data_dir=tmp_path / "data")
    repo_a = "11111111-1111-4111-8111-111111111111"
    repo_b = "22222222-2222-4222-8222-222222222222"
    wt_a = executor.worktrees_of(repo_a, repo)
    wt_b = executor.worktrees_of(repo_b, repo)
    assert wt_a is not wt_b
    assert wt_a.origin_lock is wt_b.origin_lock


async def test_card_job_uses_repository_id_for_worktree_and_clone_used(repo: Path, tmp_path: Path) -> None:
    """v16: JOB_DISPATCH with repository_id puts the worktree under <data_dir>/worktrees/<repository_id>."""
    rec = Recorder()
    used: list[tuple[str, Path]] = []
    data_dir = tmp_path / "data"
    executor = Executor(repo.parent, rec, data_dir=data_dir)
    executor.on_clone_used = lambda rid, path: used.append((rid, path))
    repo_id = "11111111-1111-4111-8111-111111111111"
    job = card_job([{"name": "A", "command": "echo ok"}], repository_id=repo_id)
    await executor.run_card_job(job)

    assert rec.of("JOB_FINISHED")[0]["status"] == "success"
    assert (data_dir / "worktrees" / repo_id / "cards" / job["task_id"]).is_dir()
    assert used == [(repo_id, repo)]


@pytest.mark.parametrize(
    ("repo_url", "expected"),
    [
        ("https://github.com/acme/_tools", "tools"),
        ("https://github.com/acme/.github", "github"),
        ("https://github.com/acme/-dash", "dash"),
        (f"https://github.com/acme/{'a' * 120}", "a" * 100),
    ],
)
def test_discover_repositories_legacy_fallback_sanitizes_folder(repo_url: str, expected: str) -> None:
    """R1: legacy dispatches without `repositories` must still yield folders valid under `FOLDER_PATTERN`."""
    from agentic_runner.discover_worktree import valid_folder

    [entry] = discover_repositories(discover_job(repo_url=repo_url))
    assert entry["folder"] == expected
    assert valid_folder(entry["folder"])


# ---------- card jobs: selection of actions and fixed blocks (epic 1cc2aba3, D5, D16, D18) ----------

CARD_STEP = {"name": "a", "card_job": True}


def _denied(args: list[str]) -> list[str]:
    return args[args.index("--disallowedTools") + 1 : args.index("--")]


def _card_args(step: dict[str, Any]) -> list[str]:
    return shlex.split(render_command(DEFAULT_AGENT_COMMAND, {**CARD_STEP, **step}, "p"))


@pytest.mark.parametrize("can_write", [False, True])
def test_card_steps_always_deny_the_fixed_blocks_even_without_the_restriction(can_write: bool) -> None:
    args = _card_args({"can_write": can_write})
    denied = _denied(args)
    for op in ("delete_card", "create_agent", "approve_epic", "close_idea", "set_pipeline"):
        assert f"mcp__agentic-dev__{op}" in denied
        assert f"mcp__*__{op}" in denied
    # Not restricted: nothing beyond the fixed blocks, and the server stays allowed.
    assert "mcp__agentic-dev__*" not in denied and "mcp__agentic-dev__create_card" not in denied
    assert args[args.index("--allowedTools") + 1 :].count("mcp__agentic-dev") == 1


@pytest.mark.parametrize("can_write", [False, True])
def test_restricted_card_step_denies_what_the_backend_left_out_of_the_selection(can_write: bool) -> None:
    step = {
        "can_write": can_write,
        "restricted": True,
        "actions": ["get_card"],
        "denied_actions": ["create_card", "move_card", "delete_card"],
    }
    args = _card_args(step)
    denied = _denied(args)
    assert {"mcp__agentic-dev__create_card", "mcp__agentic-dev__move_card"} <= set(denied)
    assert "mcp__agentic-dev__get_card" not in denied
    assert "mcp__agentic-dev__*" not in denied
    assert "mcp__agentic-dev" in args[args.index("--allowedTools") :]


@pytest.mark.parametrize("can_write", [False, True])
def test_empty_selection_denies_the_whole_agentic_dev_server(can_write: bool) -> None:
    args = _card_args({"can_write": can_write, "restricted": True, "actions": [], "denied_actions": ["get_card"]})
    assert "mcp__agentic-dev__*" in _denied(args)
    assert "mcp__agentic-dev" in args[args.index("--allowedTools") :]


def test_malformed_denied_actions_never_reach_the_command_line() -> None:
    step = {"restricted": True, "actions": ["get_card"], "denied_actions": ["--dangerously-skip", "ok_op", 3, "a b"]}
    mcp = [d for d in _denied(_card_args(step)) if d.startswith("mcp__agentic-dev__") and d not in AGENTIC_MCP_DENIED]
    assert mcp == ["mcp__agentic-dev__ok_op"]


def test_custom_command_of_a_card_step_gets_no_flags() -> None:
    step = {**CARD_STEP, "restricted": True, "actions": [], "denied_actions": ["get_card"], "command": "my-agent --go"}
    assert render_command(DEFAULT_AGENT_COMMAND, step, "p") == "my-agent --go"


async def test_executor_marks_card_job_steps_so_the_fixed_blocks_apply(repo: Path) -> None:
    rec = Recorder()
    executor = Executor(repo.parent, rec, agent_command="echo {tool_flags}")
    await executor.run_card_job(card_job([{"name": "A"}]))
    assert rec.of("JOB_FINISHED")[0]["status"] == "success", rec.messages
    assert "mcp__*__approve_epic" in rec.output() and "mcp__agentic-dev__create_agent" in rec.output()
    assert "mcp__agentic-dev__*" not in rec.output().replace("mcp__agentic-dev__*idea*", "")


def test_fallback_step_inherits_the_selection_and_the_card_mark() -> None:
    step = {
        **CARD_STEP, "model": "a", "command": "custom", "restricted": True, "actions": ["get_card"],
        "denied_actions": ["create_card"],
    }
    fallback_step = build_fallback_step(step, {"model": "b", "harness": "claude"})
    assert "command" not in fallback_step
    denied = _denied(shlex.split(render_command(DEFAULT_AGENT_COMMAND, fallback_step, "p")))
    assert {"mcp__agentic-dev__create_card", "mcp__*__approve_epic"} <= set(denied)


# ---------- card jobs: skills of the registration as a rule in Claude (epic 1cc2aba3, D7) ----------


def _skill_step(rule: dict[str, Any] | None, **extra: Any) -> dict[str, Any]:
    step: dict[str, Any] = {"restricted": True, "actions": ["get_card"], **extra}
    if rule is not None:
        step["skill_rule"] = rule
    return step


@pytest.mark.parametrize("can_write", [False, True])
def test_claude_step_without_listed_skills_disables_slash_commands(can_write: bool) -> None:
    args = _card_args(_skill_step({"disable_all": True}, can_write=can_write))
    assert "--disable-slash-commands" in args and "--settings" not in args
    assert args.index("--disable-slash-commands") < args.index("--allowedTools")


@pytest.mark.parametrize("can_write", [False, True])
def test_claude_step_with_listed_skills_turns_the_others_off(can_write: bool) -> None:
    args = _card_args(_skill_step({"disable_all": False, "disabled": ["other", "x y", "--bad"]}, can_write=can_write))
    settings = json.loads(args[args.index("--settings") + 1])
    assert settings == {"skillOverrides": {"other": "off"}, "disableBundledSkills": True}
    assert "--disable-slash-commands" not in args
    assert "Skill(other)" in _denied(args) and "Skill(--bad)" not in _denied(args)
    assert args.index("--settings") < args.index("--allowedTools")


@pytest.mark.parametrize(
    "step",
    [
        {"restricted": False},  # not restricted: the rule is not applied
        {"command": "my-agent --go"},
    ],
)
def test_skill_rule_is_not_applied_outside_restricted_card_steps(step: dict[str, Any]) -> None:
    rendered = render_command(DEFAULT_AGENT_COMMAND, {**CARD_STEP, **_skill_step({"disable_all": True}), **step}, "p")
    assert "--disable-slash-commands" not in rendered
    legacy = render_command(DEFAULT_AGENT_COMMAND, {"name": "a", **_skill_step({"disable_all": True})}, "p")
    assert "--disable-slash-commands" not in legacy


def _commit_skill(repo: Path, folder: str, body: str = "# s\n", where: str = ".claude/skills") -> None:
    skill = repo / where / folder
    skill.mkdir(parents=True)
    (skill / "SKILL.md").write_text(body)
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", f"skill {folder}")


async def _run_skill_job(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, step: dict[str, Any], **executor_kwargs: Any
) -> tuple[Recorder, dict[str, Any]]:
    home = tmp_path / "home"
    (home / ".claude" / "skills" / "from-home").mkdir(parents=True)
    (home / ".claude" / "skills" / "from-home" / "SKILL.md").write_text("# home\n")
    monkeypatch.setenv("HOME", str(home))
    rec = Recorder()
    executor = Executor(repo.parent, rec, agent_command="echo {tool_flags} -- {prompt}", **executor_kwargs)
    await executor.run_card_job(card_job([{"name": "A", **step}]))
    assert rec.of("JOB_FINISHED")[0]["status"] == "success", rec.messages
    return rec, rec.of("AGENT_RUN_FINISHED")[0]


async def test_restricted_step_without_listed_skills_sees_none(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _commit_skill(repo, "repo-skill")
    rec, run = await _run_skill_job(repo, tmp_path, monkeypatch, {"restricted": True, "actions": [], "skills": []})
    assert "--disable-slash-commands" in rec.output() and run["warnings"] == []


async def test_restricted_step_sees_only_the_listed_skills_and_warns_of_a_missing_one(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _commit_skill(repo, "keep")
    _commit_skill(repo, "drop")
    _commit_skill(repo, "nested-skill", where="pkg/.claude/skills")
    _commit_skill(repo, "folder-name", body="---\nname: declared-name\n---\n# s\n")
    rec, run = await _run_skill_job(
        repo, tmp_path, monkeypatch,
        {"restricted": True, "actions": [], "skills": ["keep", "declared-name", "ghost"]},
    )
    line = next(ln for ln in rec.output().splitlines() if "--settings" in ln)
    settings = json.loads(line[line.index("--settings ") + len("--settings ") :].split(" --")[0])
    assert set(settings["skillOverrides"]) == {"drop", "nested-skill", "from-home"}
    assert settings["disableBundledSkills"] is True
    assert "Skill(drop)" in line and "Skill(keep)" not in line and "Skill(folder-name)" not in line
    # A missing skill only warns, by name; the step did not fail.
    assert run["warnings"] == [{"code": "skill_not_found", "detail": "ghost"}]
    assert "Allowed skills" not in rec.output()


def test_other_harness_keeps_the_allowed_skills_sentence(tmp_path: Path) -> None:
    from agentic_runner.executor import apply_skill_rule

    warnings: list[dict[str, str]] = []
    step = {**CARD_STEP, "restricted": True, "skills": ["a", "b"], "harness": "agy", "step_index": 0}
    assert apply_skill_rule(step, tmp_path, warnings) is step and warnings == []
    assert "Allowed skills: a, b" in build_card_prompt({"title": "t", "branch_name": "b", "column": "c"}, step)


async def test_claude_fallback_of_a_primary_with_its_own_command_gets_the_skill_rule(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _commit_skill(repo, "keep")
    _commit_skill(repo, "drop")
    primary = {
        "restricted": True, "actions": [], "skills": ["keep", "ghost"],
        "command": "echo 'API Error: 429 rate limit exceeded' >&2; exit 1",
        "model": "m", "fallback": {"model": "fb", "harness": "claude", "effort": None},
    }
    rec, run = await _run_skill_job(repo, tmp_path, monkeypatch, primary)
    assert run["fallback"]["status"] == "success"
    line = next(ln for ln in rec.output().splitlines() if "--settings" in ln)
    assert "Skill(drop)" in line and "Skill(keep)" not in line
    assert run["warnings"] == [{"code": "skill_not_found", "detail": "ghost"}]


async def test_unrestricted_step_keeps_the_sentence_and_ignores_the_rule(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rec, run = await _run_skill_job(repo, tmp_path, monkeypatch, {"skills": ["ghost"]})
    assert "Allowed skills: ghost" in rec.output() and "--disable-slash-commands" not in rec.output()
    assert run["warnings"] == []


def test_discover_prompt_keeps_the_allowed_skills_sentence() -> None:
    job = {"step": {"name": "D", "skills": ["x"], "restricted": True, "card_job": True}, "base_branch": "main", "message": "m"}
    assert "Allowed skills: x" in build_discover_prompt(job, True)


def test_fallback_to_another_harness_drops_the_skill_rule() -> None:
    step = {**CARD_STEP, "model": "a", "skills": ["x"], "skill_rule": {"disable_all": False, "disabled": ["y"]}}
    assert "skill_rule" in build_fallback_step(step, {"model": "b", "harness": "claude"})
    other = build_fallback_step(step, {"model": "b", "harness": "agy"})
    assert "skill_rule" not in other and "Allowed skills: x" in build_card_prompt(
        {"title": "t", "branch_name": "b", "column": "c"}, {**other, "step_index": 0}
    )


# ---------- fixed part of the card prompt as the system prompt (epic 1cc2aba3, D10) ----------

SYSTEM_PROMPT_PROBE = (
    "sh -c 'f=; while [ \"$1\" != -- ]; do [ \"$1\" = --append-system-prompt-file ] && f=$2; shift; done; shift; "
    "echo \"FILE=$f\"; [ -n \"$f\" ] && echo \"SYSTEM<<$(cat \"$f\")>>\"; echo \"MESSAGE<<$1>>\"' sh {system_prompt_flags} -- {prompt}"
)


async def test_claude_template_gets_the_fixed_part_as_a_system_prompt_file_outside_the_worktree(
    repo: Path, tmp_path: Path
) -> None:
    data_dir = tmp_path / "home"
    rec = Recorder()
    job = card_job([{"name": "Dev", "prompt": "Be Dev.", "can_write": True}])
    executor = Executor(repo.parent, rec, agent_command=SYSTEM_PROMPT_PROBE, data_dir=data_dir)
    await executor.run_card_job(job)
    assert rec.of("JOB_FINISHED")[0]["status"] == "success", rec.messages
    out = rec.output()
    file = Path(out.split("FILE=")[1].splitlines()[0])
    system = out.split("SYSTEM<<")[1].split(">>\nMESSAGE<<")[0]
    message = out.split("MESSAGE<<")[1].split(">>")[0]
    assert system.startswith("Be Dev.") and WRITE_AGENT_INSTRUCTION in system and VERDICT_INSTRUCTION in system
    assert "## Task: Setup" in message and "Be Dev." not in message and VERDICT_INSTRUCTION not in message
    assert "--exclude-dynamic-system-prompt-sections" not in message
    # Outside every worktree, in the runner's home, and gone once the run ended.
    assert file.parent == data_dir / "system-prompts"
    assert not file.exists()
    assert list((data_dir / "system-prompts").iterdir()) == []


async def test_system_prompt_file_is_removed_when_the_agent_fails(repo: Path, tmp_path: Path) -> None:
    rec = Recorder()
    data_dir = tmp_path / "home"
    executor = Executor(repo.parent, rec, agent_command=SYSTEM_PROMPT_PROBE + "; exit 3", data_dir=data_dir)
    await executor.run_card_job(card_job([{"name": "Dev", "prompt": "Be Dev."}]))
    assert rec.of("JOB_FINISHED")[0]["status"] == "failed"
    assert (data_dir / "system-prompts").is_dir()  # the failed run did write one, so removal is what is checked
    assert list((data_dir / "system-prompts").iterdir()) == []


async def test_template_without_the_placeholder_gets_both_parts_joined(repo: Path, tmp_path: Path) -> None:
    rec = Recorder()
    data_dir = tmp_path / "home"
    executor = Executor(repo.parent, rec, agent_command="printf '%s' {prompt}", data_dir=data_dir)
    job = card_job([{"name": "Dev", "prompt": "Be Dev."}])
    await executor.run_card_job(job)
    expected = build_card_prompt(job, {**job["steps"][0], "card_job": True})
    assert rec.output().count("Be Dev.") == 1
    assert expected.split("\n\n## Task")[0] in rec.output()
    assert rec.output().index("Be Dev.") < rec.output().index("## Task: Setup")
    assert not (data_dir / "system-prompts").exists()


async def test_step_with_its_own_command_gets_the_joined_prompt_in_the_environment(repo: Path, tmp_path: Path) -> None:
    rec = Recorder()
    data_dir = tmp_path / "home"
    executor = Executor(repo.parent, rec, data_dir=data_dir)
    await executor.run_card_job(card_job([{"name": "Dev", "prompt": "Be Dev.", "command": 'echo "$AGENTIC_PROMPT"'}]))
    out = rec.output()
    assert out.index("Be Dev.") < out.index("## Task: Setup")
    assert VERDICT_INSTRUCTION in out
    assert not (data_dir / "system-prompts").exists()


def test_system_prompt_flags_only_in_templates_with_the_placeholder() -> None:
    path = Path("/home/runner/system-prompts/p.md")
    step = {"name": "a"}
    rendered = shlex.split(render_command(DEFAULT_AGENT_COMMAND, step, "msg", system_prompt_file=path))
    assert rendered[rendered.index("--append-system-prompt-file") + 1] == str(path)
    assert "--exclude-dynamic-system-prompt-sections" in rendered
    assert rendered.index("--exclude-dynamic-system-prompt-sections") < rendered.index("--")
    plain = shlex.split(render_command(DEFAULT_AGENT_COMMAND, step, "msg"))
    assert "--append-system-prompt-file" not in plain and "--exclude-dynamic-system-prompt-sections" not in plain
    assert render_command("mytool {prompt}", step, "msg", system_prompt_file=path) == "mytool msg"
    # A discover command with the placeholder must not fail with a KeyError.
    assert "--append-system-prompt-file" not in render_discover_command(
        "claude {system_prompt_flags} -- {prompt}", step, "p", None
    )


def test_executor_warns_at_start_when_the_command_has_no_tool_flags(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level("WARNING", logger="agentic_runner.executor"):
        Executor(tmp_path, Recorder(), agent_command="echo {prompt}")
    assert any("{tool_flags}" in r.getMessage() for r in caplog.records)

    caplog.clear()
    with caplog.at_level("WARNING", logger="agentic_runner.executor"):
        Executor(tmp_path, Recorder(), agent_command="echo {tool_flags} {prompt}")
    assert not caplog.records


async def test_restricted_claude_step_warns_when_the_command_has_no_tool_flags(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    rec = Recorder()
    executor = Executor(repo.parent, rec, agent_command="echo {prompt}")
    await executor.run_card_job(card_job([{"name": "A", "restricted": True, "actions": [], "skills": ["x"]}]))
    run = rec.of("AGENT_RUN_FINISHED")[0]
    assert [w["code"] for w in run["warnings"]] == ["tool_flags_missing"]
    assert "{tool_flags}" in run["warnings"][0]["detail"]


async def test_unrestricted_or_own_command_step_does_not_warn_of_missing_tool_flags(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    rec = Recorder()
    executor = Executor(repo.parent, rec, agent_command="echo {prompt}")
    await executor.run_card_job(
        card_job([{"name": "A"}, {"name": "B", "restricted": True, "actions": [], "command": "echo hi"}])
    )
    assert [r["warnings"] for r in rec.of("AGENT_RUN_FINISHED")] == [[], []]


# ---------- epic generate_cards: secrets of both attempts in the final error handling (RNF-01) ----------


@pytest.mark.parametrize("secret_in", ["step", "fallback"])
async def test_epic_job_failure_redacts_primary_and_fallback_secrets(tmp_path: Path, secret_in: str) -> None:
    secret = f"tok-{secret_in}-secret-value"
    step: dict[str, Any] = {
        "name": "Cards",
        "model": "main-model",
        "agent_env": {"ANTHROPIC_AUTH_TOKEN": secret} if secret_in == "step" else {},
        "fallback": {
            "model": "backup-model",
            "harness": "claude",
            "agent_env": {"ANTHROPIC_AUTH_TOKEN": secret} if secret_in == "fallback" else {},
        },
    }
    rec = Recorder()
    # The invalid project id is echoed by the failure: it carries the secret into the final error handling.
    job = epic_job("generate_cards", project_id=secret, steps=[step])
    await Executor(tmp_path / "code", rec).run_epic_job(job)
    [finished] = rec.of("EPIC_FINISHED")
    assert finished["status"] == "failed"
    assert "***" in finished["error"]
    streamed = "".join(str(e.get("chunk", "")) for e in rec.of("LOG_STREAM"))
    assert secret not in finished["error"]
    assert secret not in streamed


# ---------- discover/technical fallback (epic 3d2a411e, D2) ----------


def _discover_fallback_job(
    *,
    session_id: str | None = "sess-prev",
    fallback: dict[str, Any] | None = None,
    primary_env: dict[str, str] | None = None,
) -> dict[str, Any]:
    job = discover_job(session_id=session_id)
    job["step"] = {
        **job["step"],
        "model": "primary-model",
        "harness": "claude",
        "agent_env": primary_env or {},
        "fallback": fallback
        if fallback is not None
        else {
            "model": "backup-model",
            "title": "Backup Model",
            "harness": "claude",
            "effort": "high",
            "agent_env": {},
        },
    }
    return job


def _make_fake_parser(
    cwd: Path, output: str, session_id: str, input_tokens: int, cost: float | None = 0.5, *, error_text: str | None = None
) -> Any:
    from types import SimpleNamespace

    return SimpleNamespace(
        cwd=cwd,
        output=output,
        session_id=session_id,
        permission_denials=[],
        error_subtype=None,
        error_details=(),
        error_text=error_text,
        stderr_text="",
        usage={
            "state": "complete" if cost is not None else "partial",
            "input_tokens": input_tokens,
            "output_tokens": 5,
            "cache_read_tokens": 0,
            "cache_write_tokens": 0,
            "cost_usd": cost,
            "models": [],
            "steps": [],
        },
    )


async def test_discover_fallback_runs_once_in_fresh_session_and_separates_usage_and_logs(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    primary_secret = "tok-primary-discover-secret"
    fallback_secret = "tok-fallback-discover-secret"
    rec, fake = Recorder(), FakeClaude(tmp_path, monkeypatch)
    executor = discover_executor(repo, tmp_path, rec, fake)
    calls: list[tuple[str | None, str | None]] = []

    async def fake_attempt(
        self: Executor,
        job: dict[str, Any],
        workspace: Any,
        session_id: str | None,
        log: Any,
        parsers: list[Any],
        *,
        step_override: dict[str, Any] | None = None,
        extra_secrets: Any = (),
    ) -> Any:
        step = step_override if step_override is not None else job["step"]
        calls.append((session_id, step.get("model")))
        if step_override is None:
            await log("stdout", f"primary log leaking {primary_secret} and {fallback_secret}\n")
            p = _make_fake_parser(
                workspace.path,
                "partial",
                "sess-primary",
                input_tokens=111,
                cost=None,
                error_text=f"429 rate limit exceeded ({primary_secret})",
            )
            parsers.append(p)
            raise AgentFailed(f"429 rate limit exceeded ({primary_secret})", p)
        p = _make_fake_parser(workspace.path, "fallback reply", "sess-fallback", input_tokens=222, cost=0.75)
        parsers.append(p)
        return p

    monkeypatch.setattr(Executor, "_discover_attempt", fake_attempt)
    job = _discover_fallback_job(
        session_id="sess-old",
        primary_env={"ANTHROPIC_AUTH_TOKEN": primary_secret},
        fallback={
            "model": "backup-model",
            "title": "Backup Model",
            "harness": "claude",
            "effort": "high",
            "agent_env": {"ANTHROPIC_AUTH_TOKEN": fallback_secret},
        },
    )
    await executor.run_discover_job(job)

    assert calls == [("sess-old", "primary-model"), (None, "backup-model")]
    [finished] = rec.of("DISCOVER_FINISHED")
    assert finished["status"] == "success"
    assert finished["output"] == "fallback reply"
    assert finished["session_id"] == "sess-fallback"
    assert finished["fallback"]["status"] == "success"
    assert finished["fallback"]["model"] == "backup-model"
    assert finished["usage"]["input_tokens"] == 222
    assert finished["usage"]["cost_usd"] == 0.75
    primary = finished["primary_attempt"]
    assert primary["model"] == "primary-model"
    assert primary["harness"] == "claude"
    assert primary["usage"]["input_tokens"] == 111
    assert primary_secret not in primary["error"]
    assert primary_secret not in primary["logs"]
    assert fallback_secret not in primary["logs"]
    assert "***" in primary["logs"]
    streamed = "".join(str(e.get("chunk", "")) for e in rec.of("LOG_STREAM"))
    assert "↻ Primary model failed" in streamed
    assert "trying fallback model Backup Model once" in streamed
    assert primary_secret not in streamed
    assert fallback_secret not in streamed


async def test_discover_session_not_found_retries_primary_before_fallback(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rec, fake = Recorder(), FakeClaude(tmp_path, monkeypatch)
    executor = discover_executor(repo, tmp_path, rec, fake)
    calls: list[tuple[str | None, str | None]] = []

    async def fake_attempt(
        self: Executor,
        job: dict[str, Any],
        workspace: Any,
        session_id: str | None,
        log: Any,
        parsers: list[Any],
        *,
        step_override: dict[str, Any] | None = None,
        extra_secrets: Any = (),
    ) -> Any:
        step = step_override if step_override is not None else job["step"]
        calls.append((session_id, step.get("model")))
        if len(calls) == 1:
            raise SessionNotFound("gone")
        if len(calls) == 2:
            p = _make_fake_parser(
                workspace.path,
                "",
                "sess-primary-new",
                input_tokens=10,
                cost=None,
                error_text="429 rate limit exceeded",
            )
            parsers.append(p)
            raise AgentFailed("429 rate limit exceeded", p)
        p = _make_fake_parser(workspace.path, "ok from backup", "sess-backup", input_tokens=20, cost=0.2)
        parsers.append(p)
        return p

    monkeypatch.setattr(Executor, "_discover_attempt", fake_attempt)
    await executor.run_discover_job(_discover_fallback_job(session_id="sess-gone"))

    assert calls == [
        ("sess-gone", "primary-model"),
        (None, "primary-model"),
        (None, "backup-model"),
    ]
    [finished] = rec.of("DISCOVER_FINISHED")
    assert finished["status"] == "success"
    assert finished["session_reset"] is True
    assert finished["fallback"]["status"] == "success"


async def test_discover_cancelled_during_primary_does_not_trigger_fallback(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rec, fake = Recorder(), FakeClaude(tmp_path, monkeypatch)
    executor = discover_executor(repo, tmp_path, rec, fake)
    calls: list[str | None] = []

    async def fake_attempt(
        self: Executor,
        job: dict[str, Any],
        workspace: Any,
        session_id: str | None,
        log: Any,
        parsers: list[Any],
        *,
        step_override: dict[str, Any] | None = None,
        extra_secrets: Any = (),
    ) -> Any:
        step = step_override if step_override is not None else job["step"]
        calls.append(step.get("model"))
        raise asyncio.CancelledError()

    monkeypatch.setattr(Executor, "_discover_attempt", fake_attempt)
    await executor.run_discover_job(_discover_fallback_job())

    assert calls == ["primary-model"]
    [finished] = rec.of("DISCOVER_FINISHED")
    assert finished["status"] == "cancelled"
    assert "fallback" not in finished


async def test_discover_cancelled_during_fallback_marks_fallback_cancelled(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rec, fake = Recorder(), FakeClaude(tmp_path, monkeypatch)
    executor = discover_executor(repo, tmp_path, rec, fake)

    async def fake_attempt(
        self: Executor,
        job: dict[str, Any],
        workspace: Any,
        session_id: str | None,
        log: Any,
        parsers: list[Any],
        *,
        step_override: dict[str, Any] | None = None,
        extra_secrets: Any = (),
    ) -> Any:
        if step_override is None:
            raise AgentFailed("429 rate limit exceeded")
        raise asyncio.CancelledError()

    monkeypatch.setattr(Executor, "_discover_attempt", fake_attempt)
    await executor.run_discover_job(_discover_fallback_job())

    [finished] = rec.of("DISCOVER_FINISHED")
    assert finished["status"] == "cancelled"
    assert finished["fallback"]["status"] == "cancelled"


async def test_discover_fallback_profile_unavailable_reports_composed_error_without_running(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rec, fake = Recorder(), FakeClaude(tmp_path, monkeypatch)
    executor = discover_executor(repo, tmp_path, rec, fake)
    calls: list[str | None] = []

    async def fake_attempt(
        self: Executor,
        job: dict[str, Any],
        workspace: Any,
        session_id: str | None,
        log: Any,
        parsers: list[Any],
        *,
        step_override: dict[str, Any] | None = None,
        extra_secrets: Any = (),
    ) -> Any:
        step = step_override if step_override is not None else job["step"]
        calls.append(step.get("model"))
        raise AgentFailed("429 rate limit exceeded")

    monkeypatch.setattr(Executor, "_discover_attempt", fake_attempt)
    job = _discover_fallback_job(
        fallback={
            "model": "backup-model",
            "title": "Backup Model",
            "harness": "claude",
            "profile_unavailable": True,
        }
    )
    await executor.run_discover_job(job)

    assert calls == ["primary-model"]
    [finished] = rec.of("DISCOVER_FINISHED")
    assert finished["status"] == "failed"
    assert finished["fallback"]["status"] == "profile_unavailable"
    assert "429" in finished["error"]
    assert "Backup Model" in finished["error"]

