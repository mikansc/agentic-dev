import asyncio
import json
import shlex
import subprocess
from pathlib import Path

from agentic_runner.executor import (
    AGENTIC_MCP_DENIED,
    DEFAULT_AGENT_COMMAND,
    MAX_CHAIN_CHARS,
    READ_ONLY_TOOL_FLAGS,
    Executor,
    build_stage_prompt,
    render_command,
)
from tests.conftest import Recorder, card_job, git, stage_job


async def test_runs_agents_in_order_on_branch_and_streams_logs(repo: Path) -> None:
    rec = Recorder()
    executor = Executor(repo, rec)
    await executor.run_card_job(
        card_job([{"name": "A", "command": "echo first"}, {"name": "B", "command": "echo second >&2"}])
    )
    out = rec.output()
    assert out.index("first") < out.index("second")
    assert any(m["stream"] == "stderr" and m["chunk"] == "second\n" for m in rec.of("LOG_STREAM"))
    finished = rec.of("JOB_FINISHED")[0]
    assert finished["status"] == "success" and finished["task_id"] == "task-1"
    assert finished["commit_hash"]
    branch = subprocess.run(["git", "branch", "--show-current"], cwd=repo, capture_output=True, text=True).stdout
    assert branch.strip() == "feature/abc-setup"


async def test_reports_each_step_with_its_answer(repo: Path) -> None:
    rec = Recorder()
    await Executor(repo, rec).run_card_job(
        card_job([{"name": "A", "command": "echo first"}, {"name": "B", "command": "echo second"}])
    )
    kinds = [m["type"] for m in rec.messages if m["type"].startswith("AGENT_RUN")]
    assert kinds == ["AGENT_RUN_STARTED", "AGENT_RUN_FINISHED"] * 2
    finished = rec.of("AGENT_RUN_FINISHED")
    assert [(m["step_index"], m["status"], m["output"]) for m in finished] == [(0, "success", "first"), (1, "success", "second")]
    assert all(m["job_id"] == "job-1" and m["warnings"] == [] and m["finished_at"] for m in finished)


async def test_second_agent_does_not_run_after_failure(repo: Path) -> None:
    rec = Recorder()
    await Executor(repo, rec).run_card_job(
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
    executor = Executor(repo, rec)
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
    assert not (repo / "partial.txt").exists()


async def test_agent_command_template_quotes_prompt(repo: Path) -> None:
    rec = Recorder()
    executor = Executor(repo, rec, agent_command="printf '%s|%s' {name} {prompt}")
    await executor.run_card_job(card_job([{"name": "Dev", "prompt": "it's $HOME `x`"}]))
    assert rec.of("JOB_FINISHED")[0]["status"] == "success", rec.messages
    assert "Dev|it's $HOME `x`" in rec.output()


def test_render_prefers_explicit_command() -> None:
    assert render_command("x {prompt}", {"name": "a", "command": "make test"}, "p") == "make test"
    assert render_command(DEFAULT_AGENT_COMMAND, {"name": "a", "command": "make test", "can_write": True}, "p") == "make test"
    # A custom template without {tool_flags} gets no permission flags at all.
    assert render_command("mytool {prompt}", {"name": "a", "can_write": True}, "p") == "mytool p"


def test_read_only_agents_get_no_write_permissions() -> None:
    assert shlex.split(READ_ONLY_TOOL_FLAGS) == [
        "--allowedTools", "mcp__agentic-dev", "--disallowedTools", "Edit,Write,NotebookEdit", *AGENTIC_MCP_DENIED
    ]
    for step in ({"name": "a", "can_write": False}, {"name": "a"}):
        command = render_command(DEFAULT_AGENT_COMMAND, step, "p")
        assert not any(flag in command for flag in ("--permission-mode", "Bash", "--setting-sources"))


def test_read_only_agents_get_edit_tools_disabled() -> None:
    template = "claude {tool_flags} {prompt}"
    assert render_command(template, {"name": "a", "can_write": False}, "p") == f"claude {READ_ONLY_TOOL_FLAGS} p"


def test_writable_agents_get_accept_edits_and_any_shell_command() -> None:
    args = shlex.split(render_command("claude {tool_flags} -- {prompt}", {"name": "a", "can_write": True}, "p"))
    assert args == [
        "claude", "--setting-sources", "project,local", "--permission-mode", "acceptEdits",
        "--allowedTools", "Bash", "mcp__agentic-dev", "--disallowedTools", *AGENTIC_MCP_DENIED, "--", "p",
    ]


def test_agents_never_get_irreversible_mcp_tools() -> None:
    assert set(AGENTIC_MCP_DENIED) == {
        "mcp__agentic-dev__delete_card", "mcp__agentic-dev__delete_agent", "mcp__agentic-dev__archive_delivery"
    }


def test_default_command_keeps_prompt_out_of_variadic_tool_flags() -> None:
    command = render_command(DEFAULT_AGENT_COMMAND, {"name": "a", "can_write": False}, "p")
    assert command.endswith(f"{READ_ONLY_TOOL_FLAGS} -- p")
    args = shlex.split(render_command(DEFAULT_AGENT_COMMAND, {"name": "a", "can_write": True}, "--help me"))
    assert args[-2:] == ["--", "--help me"]


async def test_non_git_directory_runs_writable_agents_only(tmp_path: Path) -> None:
    rec = Recorder()
    await Executor(tmp_path, rec).run_card_job(card_job([{"name": "A", "command": "echo ok", "can_write": True}]))
    assert rec.of("JOB_FINISHED")[0]["status"] == "success"
    assert "not a git repository" in rec.output()

    rec = Recorder()
    await Executor(tmp_path, rec).run_card_job(card_job([{"name": "A", "command": "echo ok"}]))
    assert rec.of("JOB_FINISHED")[0]["status"] == "failed"
    assert rec.of("AGENT_RUN_FINISHED")[0]["error"] == "Read-only agent requires a git repository"


async def test_read_only_agent_changes_are_reverted(repo: Path) -> None:
    (repo / "keep.txt").write_text("v1\n")
    git(repo, "add", "keep.txt")
    git(repo, "commit", "-q", "-m", "keep")
    rec = Recorder()
    await Executor(repo, rec).run_card_job(
        card_job([{"name": "Reviewer", "command": "echo hacked > keep.txt; echo notes > NOTES.md; echo done"}])
    )
    assert rec.of("JOB_FINISHED")[0]["status"] == "success"
    run = rec.of("AGENT_RUN_FINISHED")[0]
    assert run["output"] == "done"
    assert run["warnings"] == [{"code": "write_attempt", "detail": "Reverted: NOTES.md, keep.txt"}]
    assert git(repo, "status", "--porcelain") == ""
    assert (repo / "keep.txt").read_text() == "v1\n"


async def test_writable_agent_keeps_changes_and_later_reader_sees_them(repo: Path) -> None:
    rec = Recorder()
    await Executor(repo, rec).run_card_job(
        card_job(
            [
                {"name": "Dev", "command": "echo code > app.py", "can_write": True},
                # Read-only reviewer: its own write is reverted, the developer agent's file stays.
                {"name": "Reviewer", "command": "cat app.py; echo junk >> app.py"},
            ]
        )
    )
    assert rec.of("JOB_FINISHED")[0]["status"] == "success"
    assert (repo / "app.py").read_text() == "code\n"
    runs = rec.of("AGENT_RUN_FINISHED")
    assert runs[0]["warnings"] == []
    assert runs[1]["output"] == "code"
    assert runs[1]["warnings"][0]["code"] == "write_attempt"


async def test_chaining_passes_previous_answer_only_when_enabled(repo: Path) -> None:
    rec = Recorder()
    await Executor(repo, rec).run_card_job(
        card_job(
            [
                {"name": "A", "command": "echo alpha"},
                {"name": "B", "command": 'echo "$AGENTIC_PROMPT" | grep -c alpha || true', "chain_previous": True},
                {"name": "C", "command": 'echo "$AGENTIC_PROMPT" | grep -c "previous agent" || true'},
            ]
        )
    )
    runs = rec.of("AGENT_RUN_FINISHED")
    assert [r["output"] for r in runs] == ["alpha", "1", "0"]
    assert [r["chained_input"] for r in runs] == [None, "alpha", None]


def restarted_job(step_specs: list[dict[str, object]], first_index: int, **extra: object) -> dict[str, object]:
    """A restart from `first_index`: steps keep their original chain index (feature 016)."""
    job = card_job(step_specs, **extra)
    for offset, step in enumerate(job["steps"]):
        step["step_index"] = first_index + offset
    return job


async def test_previous_output_feeds_the_first_chained_step(repo: Path) -> None:
    rec = Recorder()
    await Executor(repo, rec).run_card_job(
        restarted_job(
            [
                {"name": "B", "command": 'echo "$AGENTIC_PROMPT" | grep -c "planned-X" || true', "chain_previous": True},
                {"name": "C", "command": "echo done"},
            ],
            1,
            previous_output="planned-X",
        )
    )
    runs = rec.of("AGENT_RUN_FINISHED")
    assert [(r["step_index"], r["status"], r["output"]) for r in runs] == [(1, "success", "1"), (2, "success", "done")]
    assert runs[0]["chained_input"] == "planned-X"
    assert [m["step_index"] for m in rec.of("AGENT_RUN_STARTED")] == [1, 2]


async def test_previous_output_is_ignored_by_an_unchained_first_step(repo: Path) -> None:
    rec = Recorder()
    await Executor(repo, rec).run_card_job(
        restarted_job([{"name": "B", "command": 'echo "$AGENTIC_PROMPT" | grep -c "planned-X" || true'}], 1, previous_output="planned-X")
    )
    run = rec.of("AGENT_RUN_FINISHED")[0]
    assert (run["output"], run["chained_input"]) == ("0", None)


async def test_without_previous_output_the_first_step_gets_no_input(repo: Path) -> None:
    rec = Recorder()
    await Executor(repo, rec).run_card_job(
        restarted_job([{"name": "B", "command": "echo ok", "chain_previous": True}], 1)
    )
    run = rec.of("AGENT_RUN_FINISHED")[0]
    assert (run["status"], run["chained_input"]) == ("success", None)


async def test_long_chained_answer_is_truncated_with_warning(repo: Path) -> None:
    rec = Recorder()
    big = MAX_CHAIN_CHARS + 50
    await Executor(repo, rec).run_stage_job(
        stage_job(
            [
                {"name": "A", "command": f"python3 -c \"print('x' * {big})\""},
                {"name": "B", "command": "echo ok", "chain_previous": True},
            ]
        )
    )
    runs = rec.of("AGENT_RUN_FINISHED")
    assert len(runs[0]["output"]) == big
    assert len(runs[1]["chained_input"]) == MAX_CHAIN_CHARS
    assert runs[1]["warnings"][0]["code"] == "chain_input_truncated"


async def test_empty_chained_answer_does_not_fail(repo: Path) -> None:
    rec = Recorder()
    await Executor(repo, rec).run_stage_job(
        stage_job([{"name": "A", "command": "true"}, {"name": "B", "command": "echo ok", "chain_previous": True}])
    )
    assert rec.of("STAGE_FINISHED")[0]["status"] == "success"
    assert rec.of("AGENT_RUN_FINISHED")[1]["chained_input"] == ""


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
    await Executor(repo, rec).run_card_job(card_job([{"name": "Reviewer", "command": f"cat {script}"}]))
    run = rec.of("AGENT_RUN_FINISHED")[0]
    assert (run["status"], run["output"], run["skills_called"]) == ("success", "LGTM", ["review"])
    assert "Let me review." in rec.output() and "⚙ Skill: review" in rec.output()
    assert '"type"' not in rec.output()


async def test_stage_job_chains_agents_and_returns_last_output(repo: Path) -> None:
    rec = Recorder()
    executor = Executor(repo, rec)
    await executor.run_stage_job(
        stage_job(
            [
                {"name": "Planner", "command": "echo draft"},
                # The second agent sees the first one's output in its prompt.
                {
                    "name": "Refiner",
                    "command": 'printf -- "- [ ] Task A\\n"; echo "$AGENTIC_PROMPT" | grep -c draft >&2',
                    "chain_previous": True,
                },
            ],
            phase="task_breakdown",
            context={"discovery": "reqs"},
        )
    )
    finished = rec.of("STAGE_FINISHED")[0]
    assert finished["status"] == "success"
    assert finished["output"] == "- [ ] Task A"
    assert all(m["phase"] == "task_breakdown" for m in rec.of("LOG_STREAM"))
    assert any(m["stream"] == "stderr" and m["chunk"].strip() == "1" for m in rec.of("LOG_STREAM"))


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
    await Executor(repo, rec).run_card_job(card_job([{"name": "A", "command": command}]))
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
    await Executor(repo, rec).run_card_job(
        card_job([{"name": "Dev", "command": push_denied(tmp_path), "can_write": True}, {"name": "B", "command": "echo never"}])
    )
    run = rec.of("AGENT_RUN_FINISHED")[0]
    assert (run["status"], run["output"], run["warnings"]) == ("failed", "could not push", [PUSH_DENIED_WARNING])
    assert run["error"] == "Agent 'Dev' was denied 1 action(s); see the permission_denied warning"
    assert len(rec.of("AGENT_RUN_FINISHED")) == 1 and "never" not in rec.output()
    assert rec.of("JOB_FINISHED")[0]["status"] == "failed"


async def test_read_only_agent_with_denied_actions_only_warns(repo: Path, tmp_path: Path) -> None:
    rec = Recorder()
    await Executor(repo, rec).run_stage_job(stage_job([{"name": "Analyst", "command": push_denied(tmp_path)}]))
    run = rec.of("AGENT_RUN_FINISHED")[0]
    assert (run["status"], run["output"], run["warnings"]) == ("success", "could not push", [PUSH_DENIED_WARNING])
    assert rec.of("STAGE_FINISHED")[0]["status"] == "success"


def test_stage_prompt_uses_the_phase_name_when_sent() -> None:
    step = {"name": "Security", "prompt": "Review"}
    job = stage_job([], phase="p_9f3a1c20", phase_name="Revisão de Segurança", context={"Descoberta": "Scope"})
    prompt = build_stage_prompt(job, step)
    assert "## Current phase: Revisão de Segurança" in prompt
    assert "## Approved artifact — Descoberta\nScope" in prompt


def test_stage_prompt_falls_back_to_the_key_without_phase_name() -> None:
    # Control planes older than ADR-0005 send no phase_name.
    prompt = build_stage_prompt(stage_job([]), {"name": "Analyst"})
    assert "## Current phase: discovery" in prompt


def test_task_breakdown_is_still_recognised_by_key_after_a_rename() -> None:
    job = stage_job([], phase="task_breakdown", phase_name="Tarefas")
    assert "Markdown checklist" in build_stage_prompt(job, {"name": "Planner"})
