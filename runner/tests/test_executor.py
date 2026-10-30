import asyncio
import json
import shlex
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from agentic_runner.executor import (
    AGENTIC_MCP_DENIED,
    DEFAULT_AGENT_COMMAND,
    DISCOVER_AGENT_COMMAND,
    DISCOVER_MCP_DENIED,
    MAX_CHAIN_CHARS,
    READ_ONLY_TOOL_FLAGS,
    Executor,
    build_card_prompt,
    build_discover_prompt,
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


# ---------- discover turns ----------

FAKE_CLAUDE = r'''
import json, os, sys
args = sys.argv[1:]
with open(os.environ["FAKE_CLAUDE_LOG"], "a") as log:
    log.write(json.dumps({"args": args, "cwd": os.getcwd()}) + "\n")
resume = args[args.index("--resume") + 1] if "--resume" in args else None
usage = {"input_tokens": 10, "output_tokens": 20}
if resume == "gone":
    if os.environ.get("FAKE_CLAUDE_USAGE"):
        print(json.dumps({"type": "assistant", "message": {"id": "m0", "model": "m", "content": [], "usage": usage}}), flush=True)
    print("No conversation found with session ID: gone", file=sys.stderr)
    sys.exit(1)
prompt = args[args.index("--") + 1]
if "WRITE" in prompt:
    open("scribble.txt", "w").write("x")
session = resume or "new-session"
for event in (
    {"type": "system", "subtype": "init", "session_id": session},
    {"type": "assistant", "message": {"content": [{"type": "text", "text": "thinking"}]}},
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


def discover_executor(repo: Path, tmp_path: Path, rec: Recorder, fake: FakeClaude) -> Executor:
    executor = Executor(repo, rec, data_dir=tmp_path / "data", discover_command=fake.command)
    executor.project_id = "proj-1"
    return executor


async def wait_for(predicate: Callable[[], object], timeout: float = 10.0) -> None:
    for _ in range(int(timeout / 0.05)):
        if predicate():
            return
        await asyncio.sleep(0.05)
    raise AssertionError("timed out")


def test_discover_command_template() -> None:
    assert DISCOVER_AGENT_COMMAND == "claude -p --output-format stream-json --verbose {tool_flags} {session_flags} -- {prompt}"


def test_discover_prompt_with_and_without_context() -> None:
    job = discover_job()
    full = build_discover_prompt(job, with_context=True)
    assert full.startswith("You refine ideas.")
    assert "Allowed skills: grill" in full and "Shop" in full and "main" in full
    assert full.rstrip().endswith("## Mensagem do usuário\nQuero um carrinho")
    assert "### Agente" not in full  # the transcript is only for the fallback
    with_transcript = build_discover_prompt(job, with_context=True, transcript=True)
    assert "### Agente\nOlá" in with_transcript
    assert with_transcript.index("### Agente") < with_transcript.index("## Mensagem do usuário")
    assert build_discover_prompt(job, with_context=False) == "Quero um carrinho"


async def test_submit_routes_discover_dispatch(repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    rec, fake = Recorder(), FakeClaude(tmp_path, monkeypatch)
    executor = discover_executor(repo, tmp_path, rec, fake)
    executor.submit(discover_job())
    await wait_for(lambda: rec.of("DISCOVER_FINISHED"))
    assert not rec.of("STAGE_FINISHED") and not rec.of("JOB_FINISHED")


async def test_first_turn_has_full_prompt_without_resume(repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    rec, fake = Recorder(), FakeClaude(tmp_path, monkeypatch)
    await discover_executor(repo, tmp_path, rec, fake).run_discover_job(discover_job())
    [call] = fake.calls()
    args = call["args"]
    assert "--resume" not in args
    prompt = args[args.index("--") + 1]
    assert "You refine ideas." in prompt and "Quero um carrinho" in prompt
    assert Path(str(call["cwd"])).resolve() == (tmp_path / "data" / "worktrees" / "proj-1" / "discover").resolve()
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


async def test_other_failures_are_not_retried(repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    rec = Recorder()
    executor = Executor(repo, rec, data_dir=tmp_path / "data", discover_command=": {tool_flags} {session_flags} {prompt}; echo boom >&2; exit 2")
    executor.project_id = "proj-1"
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
    executor = Executor(repo, rec, data_dir=tmp_path / "data", discover_command=": {tool_flags} {session_flags} {prompt}; echo go; sleep 30")
    executor.project_id = "proj-1"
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
    assert "Edit,Write,NotebookEdit" in denied and set(AGENTIC_MCP_DENIED) <= set(denied)
    assert "--permission-mode" not in args


async def test_discover_writes_are_reverted(repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    rec, fake = Recorder(), FakeClaude(tmp_path, monkeypatch)
    await discover_executor(repo, tmp_path, rec, fake).run_discover_job(discover_job(message="WRITE please"))
    assert rec.of("DISCOVER_FINISHED")[0]["status"] == "success"
    assert not (tmp_path / "data" / "worktrees" / "proj-1" / "discover" / "scribble.txt").exists()


async def test_unknown_dispatch_type_is_ignored(repo: Path, tmp_path: Path) -> None:
    executor = Executor(repo, Recorder(), data_dir=tmp_path / "data")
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
    await Executor(repo, rec).run_card_job(card_job([{"name": "A", "command": events_command(tmp_path, *USAGE_EVENTS)}]))
    usage = rec.of("AGENT_RUN_FINISHED")[0]["usage"]
    assert (usage["state"], usage["input_tokens"], usage["output_tokens"], usage["cost_usd"]) == ("complete", 10, 20, 0.25)
    assert (usage["duration_ms"], usage["num_turns"], [m["model"] for m in usage["models"]]) == (900, 2, ["m"])


async def test_custom_command_reports_no_usage(repo: Path) -> None:
    rec = Recorder()
    await Executor(repo, rec).run_card_job(card_job([{"name": "A", "command": "echo hi"}]))
    assert "usage" not in rec.of("AGENT_RUN_FINISHED")[0]


async def test_cancelled_step_reports_partial_usage(repo: Path, tmp_path: Path) -> None:
    script = tmp_path / "events.jsonl"
    event = {"type": "assistant", "message": {"id": "m1", "model": "m", "content": [{"type": "text", "text": "working"}],
                                              "usage": {"input_tokens": 10, "output_tokens": 20}}}
    script.write_text(json.dumps(event) + "\n")
    rec = Recorder()
    executor = Executor(repo, rec)
    executor.submit(card_job([{"name": "Slow", "command": f"cat {script}; sleep 30"}]))
    # The text is logged only once the parser has read the event.
    await wait_for(lambda: "working" in rec.output())
    assert executor.cancel("job-1")
    await wait_for(lambda: rec.of("AGENT_RUN_FINISHED"))
    run = rec.of("AGENT_RUN_FINISHED")[0]
    assert run["status"] == "cancelled"
    assert (run["usage"]["state"], run["usage"]["input_tokens"], run["usage"]["cost_usd"]) == ("partial", 10, None)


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


def test_card_prompt_uses_the_column_and_board_names_when_sent() -> None:
    """Feature 026: custom columns have keys like c_1a2b3c4d; the name reads better to the agent."""
    step = {"name": "Dev", "prompt": "Implement it", "skills": []}
    named = card_job([], column="c_1a2b3c4d", column_name="Spec review", board_name="Speckit")
    assert "(Kanban column: Spec review, board: Speckit)" in build_card_prompt(named, step)
    # Older servers only send the key.
    assert "(Kanban column: doing)" in build_card_prompt(card_job([]), step)

