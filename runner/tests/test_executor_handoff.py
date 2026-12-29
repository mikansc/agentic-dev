"""Column handoff in card jobs (features 027 & 034, contracts/runner-protocol.md)."""

import json
import shlex
from pathlib import Path
from typing import Any

import pytest

from agentic_runner.executor import (
    DEFAULT_AGENT_COMMAND,
    MAX_CHAIN_CHARS,
    READ_ONLY_TOOL_FLAGS,
    Executor,
    build_card_prompt as build_card_parts,
    build_handoff_retry_prompt,
    render_command,
    truncate_section,
)
from agentic_runner.handoff import DEFAULT_PRODUCE, build_handoff_instruction, render_handoff

from agentic_runner.tools import git as git_tools
from agentic_runner.tools.agent_output import AgentOutputParser, merge_usage
from agentic_runner.verdict import VERDICT_INSTRUCTION
from tests.conftest import ANTHROPIC_PREFIX, PROJECT_ID, Recorder, card_job, git

HANDOFF_INSTRUCTION = build_handoff_instruction(DEFAULT_PRODUCE)
CONTENT = {"summary": "Built the login", "decisions": ["JWT"], "pending": ["tests"], "risks": []}
HANDOFF = {"column_key": "doing", "column_name": "Doing", "version": 2, "content": CONTENT}

FAKE_HANDOFF_CLAUDE = r'''
import json, os, subprocess, sys

args = sys.argv[1:]
state_path = os.environ["FAKE_HANDOFF_STATE"]
with open(state_path) as f:
    state = json.load(f)

calls = state["calls"]
idx = len(calls)
resume = args[args.index("--resume") + 1] if "--resume" in args else None
prompt = args[args.index("--") + 1] if "--" in args else args[-1]
# The system prompt file only lives while the agent runs: read it now.
sp_path = args[args.index("--append-system-prompt-file") + 1] if "--append-system-prompt-file" in args else None
sp_text = open(sp_path).read() if sp_path else None
calls.append({
    "system_prompt_file": sp_path,
    "system_prompt": sp_text,
    "args": args,
    "cwd": os.getcwd(),
    "resume": resume,
    "prompt": prompt,
    "can_write_env": os.environ.get("AGENTIC_CAN_WRITE"),
})
with open(state_path, "w") as f:
    json.dump(state, f)

plan = state["plan"][idx]

for rel, text in (plan.get("write_files") or {}).items():
    with open(rel, "w") as wf:
        wf.write(text)

if plan.get("commit_message"):
    subprocess.run(["git", "add", "-A"], check=True)
    subprocess.run(["git", "commit", "-q", "-m", plan["commit_message"]], check=True)

for event in plan.get("events") or []:
    print(json.dumps(event), flush=True)

if plan.get("raw_stdout"):
    sys.stdout.write(plan["raw_stdout"])
    sys.stdout.flush()

if plan.get("stderr"):
    print(plan["stderr"], file=sys.stderr, flush=True)

sys.exit(plan.get("exit_code", 0))
'''

def build_card_prompt(*args: Any, **kwargs: Any) -> str:
    """The card prompt as the agent reads it outside Claude: the fixed part, then the variable one."""
    return build_card_parts(*args, **kwargs).joined()


class FakeHandoffClaude:
    def __init__(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, plan: list[dict[str, Any]]) -> None:
        script = tmp_path / "fake_handoff_claude.py"
        script.write_text(FAKE_HANDOFF_CLAUDE)
        self.state_path = tmp_path / "fake_handoff_state.json"
        self.state_path.write_text(json.dumps({"plan": plan, "calls": []}))
        monkeypatch.setenv("FAKE_HANDOFF_STATE", str(self.state_path))
        self.command = DEFAULT_AGENT_COMMAND.replace(
            "claude -p --output-format stream-json --verbose",
            f"python3 {shlex.quote(str(script))}",
        )
        self.script = script

    def calls(self) -> list[dict[str, Any]]:
        data: dict[str, Any] = json.loads(self.state_path.read_text())
        return list(data["calls"])


def stream_turn(
    result_text: str,
    *,
    session_id: str | None = "sess-1",
    msg_id: str = "m1",
    input_tokens: int = 100,
    output_tokens: int = 40,
    cost_usd: float = 0.05,
    is_error: bool = False,
) -> list[dict[str, Any]]:
    usage = {"input_tokens": input_tokens, "output_tokens": output_tokens}
    events: list[dict[str, Any]] = []
    if session_id is not None:
        events.append({"type": "system", "subtype": "init", "session_id": session_id})
    events.append(
        {
            "type": "assistant",
            "message": {
                "id": msg_id,
                "model": "claude-sonnet-4-6",
                "content": [{"type": "text", "text": result_text}],
                "usage": usage,
            },
        }
    )
    events.append(
        {
            "type": "result",
            "subtype": "error_during_execution" if is_error else "success",
            "is_error": is_error,
            "result": result_text,
            **({"session_id": session_id} if session_id is not None else {}),
            "usage": usage,
            "total_cost_usd": cost_usd,
            "duration_ms": 250,
            "num_turns": 1,
            "modelUsage": {
                "claude-sonnet-4-6": {
                    "inputTokens": input_tokens,
                    "outputTokens": output_tokens,
                    "costUSD": cost_usd,
                }
            },
        }
    )
    return events


def parsed_usage(events: list[dict[str, Any]], cwd: Path) -> dict[str, Any] | None:
    parser = AgentOutputParser(cwd)
    for event in events:
        parser.feed(json.dumps(event) + "\n")
    return parser.usage


def without_prompt_parts(usage: dict[str, Any]) -> dict[str, Any]:
    """The usage the parser reported: the step's usage also carries the sizes of the prompt parts (epic f8e061c6, D8)."""
    return {key: value for key, value in usage.items() if key != "prompt_parts"}


def emits(content: dict[str, Any]) -> str:
    return "printf '%s' " + shlex.quote("Done.\n<handoff>" + json.dumps(content) + "</handoff>")


def count_in_prompt(text: str) -> str:
    return f'echo "$AGENTIC_PROMPT" | grep -c {shlex.quote(text)} || true'


def test_instruction_only_for_the_last_step_of_a_producing_column() -> None:
    job = card_job([{"name": "A"}, {"name": "B"}], produce_handoff=True)
    first, last = job["steps"]
    assert HANDOFF_INSTRUCTION not in build_card_prompt(job, first)
    last_prompt = build_card_prompt(job, last)
    assert HANDOFF_INSTRUCTION in last_prompt
    # Both instructions are part of the fixed text, ahead of everything that varies per run (D10).
    parts = build_card_parts(job, last)
    assert HANDOFF_INSTRUCTION in parts.fixed and parts.fixed.endswith(VERDICT_INSTRUCTION)
    assert HANDOFF_INSTRUCTION not in parts.variable and VERDICT_INSTRUCTION not in parts.variable
    assert last_prompt.index(VERDICT_INSTRUCTION) < last_prompt.index("## Task: Setup")


REFS = {
    "files": [
        {"path": "src/a.py", "access": "changed", "change": "modified", "note": "entrada"},
        {"path": "src/old.py", "access": "changed", "change": "deleted"},
        {"path": "src/new.py", "access": "changed", "change": "renamed", "previous_path": "src/prev.py"},
        {"path": "docs/x.md", "access": "read", "note": "contexto"},
    ],
    "commits": [{"sha": "abcdef1234567890"}],
    "pr_url": "https://github.com/o/r/pull/1",
    "checks": [{"name": "pytest", "result": "failed", "note": "2 falhas"}],
}
GUIDANCE = "Comece pelos arquivos listados; leia outros só se precisar."


def test_consumed_handoff_reaches_every_step() -> None:
    job = card_job([{"name": "A"}, {"name": "B"}, {"name": "C"}, {"name": "D"}], handoff=HANDOFF)
    for step in job["steps"]:
        prompt = build_card_prompt(job, step)
        assert "## Handoff da coluna Doing" in prompt
        assert "### Decisões\n- JWT" in prompt


def test_refs_section_and_guidance_reach_every_step() -> None:
    job = card_job([{"name": "A"}, {"name": "B"}], handoff={**HANDOFF, "refs": REFS})
    for step in job["steps"]:
        prompt = build_card_prompt(job, step)
        assert "### Referências" in prompt and GUIDANCE in prompt
        assert "#### Alterados\n- src/a.py — entrada\n- src/old.py (removido)\n- src/prev.py → src/new.py (renomeado)" in prompt
        assert "#### Lidos e relevantes\n- docs/x.md — contexto" in prompt
        assert "#### Commits\n- abcdef1" in prompt and "abcdef12" not in prompt
        assert "#### Pull request\n- https://github.com/o/r/pull/1" in prompt
        assert "#### Testes e lint\n- pytest: falhou — 2 falhas" in prompt


@pytest.mark.parametrize("refs", [None, {}, {"files": [], "commits": [], "pr_url": None, "checks": []}])
def test_no_refs_means_no_section_and_no_guidance(refs: dict[str, Any] | None) -> None:
    job = card_job([{"name": "A"}, {"name": "B"}], handoff={**HANDOFF, "refs": refs})
    for step in job["steps"]:
        prompt = build_card_prompt(job, step)
        assert "## Handoff da coluna Doing" in prompt
        assert "Referências" not in prompt and GUIDANCE not in prompt


def test_long_file_list_is_delivered_whole_below_the_cut() -> None:
    files = [{"path": f"src/mod{i}.py", "access": "read"} for i in range(500)]
    job = card_job([{"name": "A"}], handoff={**HANDOFF, "refs": {"files": files}})
    warnings: list[dict[str, str]] = []
    prompt = build_card_prompt(job, job["steps"][0], None, warnings)
    assert "- src/mod0.py" in prompt and "- src/mod499.py" in prompt and warnings == []


def test_truncate_section_does_not_repeat_the_same_warning() -> None:
    warnings: list[dict[str, str]] = []
    truncate_section("x" * (MAX_CHAIN_CHARS + 1), warnings, "handoff_truncated", "Handoff")
    truncate_section("x" * (MAX_CHAIN_CHARS + 1), warnings, "handoff_truncated", "Handoff")
    assert len(warnings) == 1


def test_columns_without_handoff_keep_the_same_prompt() -> None:
    job = card_job([{"name": "A"}])
    plain = build_card_prompt(job, job["steps"][0])
    flagged = card_job([{"name": "A"}], produce_handoff=False, handoff=None)
    assert build_card_prompt(flagged, flagged["steps"][0]) == plain
    assert "Handoff" not in plain


def test_default_agent_command_and_render_command_session_flags() -> None:
    assert (
        DEFAULT_AGENT_COMMAND
        == "claude -p --output-format stream-json --verbose {model_flags} {tool_flags} {session_flags} "
        "{system_prompt_flags} -- {prompt}"
    )
    normal = shlex.split(render_command(DEFAULT_AGENT_COMMAND, {"name": "Dev", "can_write": True}, "do work"))
    assert "--resume" not in normal
    assert "--permission-mode" in normal

    resumed = shlex.split(
        render_command(
            DEFAULT_AGENT_COMMAND,
            {"name": "Dev", "can_write": True},
            "fix handoff",
            session_id="sess-42",
            force_read_only=True,
        )
    )
    assert resumed[resumed.index("--resume") + 1] == "sess-42"
    assert resumed.index("--resume") < resumed.index("--")
    assert "--permission-mode" not in resumed
    assert shlex.split(READ_ONLY_TOOL_FLAGS) == resumed[resumed.index("--setting-sources") : resumed.index("--resume")]

    # Custom templates without `{session_flags}` continue formatting cleanly when `session_id` is None.
    assert render_command("custom-cli {prompt}", {"name": "Dev", "can_write": True}, "hello") == "custom-cli hello"


async def test_valid_block_is_reported_on_the_last_step(repo: Path) -> None:
    rec = Recorder()
    await Executor(repo.parent, rec).run_card_job(
        card_job(
            [{"name": "A", "command": count_in_prompt("<handoff>")}, {"name": "B", "command": emits(CONTENT)}],
            produce_handoff=True,
        )
    )
    first, last = rec.of("AGENT_RUN_FINISHED")
    assert first["output"] == "0" and "handoff" not in first
    assert last["status"] == "success" and last["handoff"] == CONTENT
    assert rec.of("JOB_FINISHED")[0]["status"] == "success"


async def test_missing_block_on_explicit_command_skips_resume_and_preserves_commit(repo: Path) -> None:
    rec = Recorder()
    executor = Executor(repo.parent, rec)
    await executor.run_card_job(card_job([{"name": "A", "command": "echo all done"}], produce_handoff=True))
    run = rec.of("AGENT_RUN_FINISHED")[0]
    assert run["status"] == "success"
    assert "error" not in run
    assert run["output"] == "all done"
    assert run["handoff"] is None
    assert run["warnings"] == [{"code": "handoff_unparsed", "detail": "missing <handoff> block"}]
    job_done = rec.of("JOB_FINISHED")[0]
    assert job_done["status"] == "success"
    assert job_done["commit_hash"] == git(executor.worktrees_of(PROJECT_ID, repo).card_path("task-1"), "rev-parse", "--short=12", "HEAD").strip()


async def test_invalid_block_on_explicit_command_names_the_field_in_warning(repo: Path) -> None:
    rec = Recorder()
    await Executor(repo.parent, rec).run_card_job(
        card_job([{"name": "A", "command": emits({**CONTENT, "risks": "none"})}], produce_handoff=True)
    )
    run = rec.of("AGENT_RUN_FINISHED")[0]
    assert run["status"] == "success"
    assert run["handoff"] is None
    assert run["warnings"] == [{"code": "handoff_unparsed", "detail": "field 'risks' missing or invalid"}]
    assert rec.of("JOB_FINISHED")[0]["status"] == "success"


async def test_resume_retries_once_read_only_reverts_retry_writes_and_combines_output(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    secret = ANTHROPIC_PREFIX + "super-secret-token"
    first_text = (
        f"## Summary\nImplemented login flow (auth={secret}).\n\n"
        '<handoff>{"summary": "Built the login", "decisions": ["JWT"], "pending": ["tests"]}</handoff>'
    )
    repaired_handoff = {"summary": "Built the login", "decisions": ["JWT"], "pending": ["tests"], "risks": ["rate limit"]}
    second_text = f"<handoff>{json.dumps(repaired_handoff)}</handoff>"

    turn1_events = stream_turn(first_text, session_id="sess-abc", msg_id="m1", input_tokens=120, output_tokens=60, cost_usd=0.08)
    turn2_events = stream_turn(second_text, session_id="sess-abc", msg_id="m2", input_tokens=30, output_tokens=25, cost_usd=0.02)

    fake = FakeHandoffClaude(
        tmp_path,
        monkeypatch,
        plan=[
            {
                "write_files": {"login.py": "def login():\n    return True\n"},
                "commit_message": "feat: add login",
                "events": turn1_events,
            },
            {
                # Attempt rogue edits and new files during the --resume retry; WorkspaceGuard MUST revert them
                # while keeping login.py from the 1st run intact!
                "write_files": {"login.py": "CORRUPTED DURING RETRY\n", "rogue_retry.txt": "should vanish\n"},
                "events": turn2_events,
            },
        ],
    )
    rec = Recorder()
    executor = Executor(repo.parent, rec, agent_command=fake.command)
    await executor.run_card_job(
        card_job(
            [{"name": "Implementer", "can_write": True, "agent_env": {"ANTHROPIC_AUTH_TOKEN": secret}}],
            produce_handoff=True,
        )
    )

    calls = fake.calls()
    assert len(calls) == 2

    # 1st call had write permissions and no --resume.
    assert calls[0]["resume"] is None
    assert "--permission-mode" in calls[0]["args"]
    assert calls[0]["can_write_env"] == "1"

    # 2nd call used --resume <session_id>, read-only flags, and retry prompt with exact error + HANDOFF_INSTRUCTION.
    assert calls[1]["resume"] == "sess-abc"
    assert "--permission-mode" not in calls[1]["args"]
    assert "Edit,Write,NotebookEdit" in calls[1]["args"]
    assert calls[1]["can_write_env"] == "0"
    assert "field 'risks' missing or invalid" in calls[1]["prompt"]
    assert HANDOFF_INSTRUCTION in calls[1]["prompt"]

    worktree = executor.worktrees_of(PROJECT_ID, repo).card_path("task-1")
    assert (worktree / "login.py").read_text() == "def login():\n    return True\n"
    assert not (worktree / "rogue_retry.txt").exists()

    expected_commit = git(worktree, "rev-parse", "--short=12", "HEAD").strip()
    assert git(worktree, "log", "-1", "--pretty=%s").strip() == "feat: add login"

    run = rec.of("AGENT_RUN_FINISHED")[0]
    assert run["status"] == "success"
    assert "error" not in run
    assert run["handoff"] == repaired_handoff
    expected_combined = (
        first_text.replace(secret, "***")
        + "\n\n<handoff>"
        + json.dumps(repaired_handoff, ensure_ascii=False)
        + "</handoff>"
    )
    assert run["output"] == expected_combined
    assert secret not in run["output"]
    assert secret not in rec.output()
    assert run["warnings"] == [{"code": "handoff_retried", "detail": "field 'risks' missing or invalid"}]
    assert without_prompt_parts(run["usage"]) == merge_usage(parsed_usage(turn1_events, worktree), parsed_usage(turn2_events, worktree))

    job_done = rec.of("JOB_FINISHED")[0]
    assert job_done["status"] == "success"
    assert job_done["commit_hash"] == expected_commit


async def test_uncommitted_files_from_first_run_survive_retry_guard_while_retry_edits_revert(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    turn1_events = stream_turn("Implemented draft without handoff.", session_id="sess-dirty", msg_id="m1")
    turn2_events = stream_turn(f"<handoff>{json.dumps(CONTENT)}</handoff>", session_id="sess-dirty", msg_id="m2")
    fake = FakeHandoffClaude(
        tmp_path,
        monkeypatch,
        plan=[
            {"write_files": {"draft.txt": "from-first-run\n"}, "events": turn1_events},
            {"write_files": {"draft.txt": "overwritten-in-retry\n", "extra.txt": "bad\n"}, "events": turn2_events},
        ],
    )
    rec = Recorder()
    executor = Executor(repo.parent, rec, agent_command=fake.command)
    await executor.run_card_job(card_job([{"name": "Dev", "can_write": True}], produce_handoff=True))

    worktree = executor.worktrees_of(PROJECT_ID, repo).card_path("task-1")
    assert (worktree / "draft.txt").read_text() == "from-first-run\n"
    assert not (worktree / "extra.txt").exists()
    assert rec.of("AGENT_RUN_FINISHED")[0]["handoff"] == CONTENT


async def test_handoff_instruction_travels_in_the_system_prompt_and_the_retry_resumes_without_it(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D10, D12: the instruction is asked in the fixed part; the `--resume` retry keeps its own short prompt."""
    turn1 = stream_turn("Done without a block.", session_id="sess-sp", msg_id="m1")
    turn2 = stream_turn(f"<handoff>{json.dumps(CONTENT)}</handoff>", session_id="sess-sp", msg_id="m2")
    fake = FakeHandoffClaude(tmp_path, monkeypatch, plan=[{"events": turn1}, {"events": turn2}])
    rec = Recorder()
    await Executor(repo.parent, rec, agent_command=fake.command, data_dir=tmp_path / "home").run_card_job(
        card_job([{"name": "Dev", "prompt": "Be Dev."}], produce_handoff=True)
    )

    first, retry = fake.calls()
    assert HANDOFF_INSTRUCTION in first["system_prompt"] and VERDICT_INSTRUCTION in first["system_prompt"]
    assert HANDOFF_INSTRUCTION not in first["prompt"] and "## Task: Setup" in first["prompt"]
    assert retry["resume"] == "sess-sp" and retry["system_prompt_file"] is None
    assert rec.of("AGENT_RUN_FINISHED")[0]["handoff"] == CONTENT


async def test_still_invalid_after_single_retry_emits_handoff_unparsed_and_keeps_commit(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    turn1_events = stream_turn("Finished implementation without block.", session_id="sess-2", msg_id="m1", input_tokens=80, output_tokens=30)
    turn2_events = stream_turn('<handoff>{"summary": "   ", "decisions": [], "pending": [], "risks": []}</handoff>', session_id="sess-2", msg_id="m2", input_tokens=20, output_tokens=15)
    turn3_events = stream_turn(f"<handoff>{json.dumps(CONTENT)}</handoff>", session_id="sess-2", msg_id="m3")

    fake = FakeHandoffClaude(
        tmp_path,
        monkeypatch,
        plan=[
            {
                "write_files": {"app.py": "x = 1\n"},
                "commit_message": "feat: add app",
                "events": turn1_events,
            },
            {
                "write_files": {"rogue.py": "bad = 1\n"},
                "events": turn2_events,
            },
            {"events": turn3_events},  # Must NEVER be reached: at most 1 retry!
        ],
    )
    rec = Recorder()
    executor = Executor(repo.parent, rec, agent_command=fake.command)
    await executor.run_card_job(card_job([{"name": "Dev", "can_write": True}], produce_handoff=True))

    assert len(fake.calls()) == 2
    worktree = executor.worktrees_of(PROJECT_ID, repo).card_path("task-1")
    assert not (worktree / "rogue.py").exists()
    expected_commit = git(worktree, "rev-parse", "--short=12", "HEAD").strip()
    assert git(worktree, "log", "-1", "--pretty=%s").strip() == "feat: add app"

    run = rec.of("AGENT_RUN_FINISHED")[0]
    assert run["status"] == "success"
    assert "error" not in run
    assert run["handoff"] is None
    assert run["output"] == "Finished implementation without block."
    assert run["warnings"] == [{"code": "handoff_unparsed", "detail": "field 'summary' missing or invalid"}]
    assert without_prompt_parts(run["usage"]) == merge_usage(parsed_usage(turn1_events, worktree), parsed_usage(turn2_events, worktree))

    job_done = rec.of("JOB_FINISHED")[0]
    assert job_done["status"] == "success"
    assert job_done["commit_hash"] == expected_commit


async def test_skips_resume_when_session_id_is_missing(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    turn1_events = stream_turn("Done without session id.", session_id=None, msg_id="m1")
    fake = FakeHandoffClaude(tmp_path, monkeypatch, plan=[{"events": turn1_events}])
    rec = Recorder()
    executor = Executor(repo.parent, rec, agent_command=fake.command)
    await executor.run_card_job(card_job([{"name": "Dev", "can_write": True}], produce_handoff=True))

    assert len(fake.calls()) == 1
    run = rec.of("AGENT_RUN_FINISHED")[0]
    assert run["status"] == "success"
    assert run["handoff"] is None
    assert run["output"] == "Done without session id."
    assert run["warnings"] == [{"code": "handoff_unparsed", "detail": "missing <handoff> block"}]
    assert rec.of("JOB_FINISHED")[0]["status"] == "success"


async def test_skips_resume_when_custom_agent_command_lacks_session_flags(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    turn1_events = stream_turn("Done with custom template.", session_id="sess-custom", msg_id="m1")
    fake = FakeHandoffClaude(tmp_path, monkeypatch, plan=[{"events": turn1_events}])
    custom_template = f"python3 {shlex.quote(str(fake.script))} {{model_flags}} {{tool_flags}} -- {{prompt}}"
    assert "{session_flags}" not in custom_template

    rec = Recorder()
    executor = Executor(repo.parent, rec, agent_command=custom_template)
    await executor.run_card_job(card_job([{"name": "Dev", "can_write": True}], produce_handoff=True))

    assert len(fake.calls()) == 1
    run = rec.of("AGENT_RUN_FINISHED")[0]
    assert run["status"] == "success"
    assert run["handoff"] is None
    assert run["output"] == "Done with custom template."
    assert run["warnings"] == [{"code": "handoff_unparsed", "detail": "missing <handoff> block"}]
    assert rec.of("JOB_FINISHED")[0]["status"] == "success"


@pytest.mark.parametrize("via_error_event", [False, True])
async def test_session_not_found_on_resume_falls_back_cleanly_to_handoff_unparsed(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, via_error_event: bool
) -> None:
    turn1_events = stream_turn("Completed work, forgot handoff.", session_id="sess-gone", msg_id="m1", input_tokens=90, output_tokens=45)
    retry_step: dict[str, Any]
    if via_error_event:
        retry_events = stream_turn(
            "No conversation found with session ID: sess-gone",
            session_id="sess-gone",
            msg_id="m2",
            input_tokens=5,
            output_tokens=5,
            is_error=True,
        )
        retry_step = {"write_files": {"dirty_retry.txt": "revert-me\n"}, "events": retry_events, "exit_code": 0}
    else:
        retry_events = []
        retry_step = {
            "write_files": {"dirty_retry.txt": "revert-me\n"},
            "stderr": "No conversation found with session ID: sess-gone",
            "exit_code": 1,
        }

    fake = FakeHandoffClaude(
        tmp_path,
        monkeypatch,
        plan=[
            {"write_files": {"done.py": "ok = True\n"}, "commit_message": "feat: done", "events": turn1_events},
            retry_step,
        ],
    )
    rec = Recorder()
    executor = Executor(repo.parent, rec, agent_command=fake.command)
    await executor.run_card_job(card_job([{"name": "Dev", "can_write": True}], produce_handoff=True))

    assert len(fake.calls()) == 2
    worktree = executor.worktrees_of(PROJECT_ID, repo).card_path("task-1")
    assert not (worktree / "dirty_retry.txt").exists()
    expected_commit = git(worktree, "rev-parse", "--short=12", "HEAD").strip()

    run = rec.of("AGENT_RUN_FINISHED")[0]
    assert run["status"] == "success"
    assert "error" not in run
    assert run["handoff"] is None
    assert run["output"] == "Completed work, forgot handoff."
    assert run["warnings"] == [{"code": "handoff_unparsed", "detail": "missing <handoff> block"}]
    expected_usage = merge_usage(
        parsed_usage(turn1_events, worktree),
        parsed_usage(retry_events, worktree) if retry_events else None,
    )
    assert without_prompt_parts(run["usage"]) == expected_usage

    job_done = rec.of("JOB_FINISHED")[0]
    assert job_done["status"] == "success"
    assert job_done["commit_hash"] == expected_commit


async def test_non_producing_column_ignores_blocks(repo: Path) -> None:
    rec = Recorder()
    await Executor(repo.parent, rec).run_card_job(card_job([{"name": "A", "command": "echo no block"}]))
    run = rec.of("AGENT_RUN_FINISHED")[0]
    assert run["status"] == "success" and "handoff" not in run


async def test_first_agent_receives_the_handoff_section(repo: Path) -> None:
    rec = Recorder()
    await Executor(repo.parent, rec).run_card_job(
        card_job(
            [
                {"name": "A", "command": count_in_prompt("Handoff da coluna Doing")},
                {"name": "B", "command": count_in_prompt("Handoff da coluna Doing")},
            ],
            handoff=HANDOFF,
        )
    )
    assert [r["output"] for r in rec.of("AGENT_RUN_FINISHED")] == ["1", "1"]


async def test_long_handoff_is_truncated_with_warning(repo: Path) -> None:
    rec = Recorder()
    big = {**HANDOFF, "content": {**CONTENT, "summary": "x" * (MAX_CHAIN_CHARS + 10)}}
    await Executor(repo.parent, rec).run_card_job(card_job([{"name": "A", "command": "echo ok"}], handoff=big))
    run = rec.of("AGENT_RUN_FINISHED")[0]
    assert run["status"] == "success"
    assert [w["code"] for w in run["warnings"]] == ["handoff_truncated"]
    assert run["handoff_chars"] == MAX_CHAIN_CHARS


async def test_handoff_chars_is_reported_on_every_run_and_absent_without_handoff(repo: Path) -> None:
    rec = Recorder()
    steps = [{"name": "A", "command": "echo ok"}, {"name": "B", "command": "echo ok"}]
    await Executor(repo.parent, rec).run_card_job(card_job(steps, handoff=HANDOFF))
    expected = len(render_handoff(HANDOFF))
    assert [r["handoff_chars"] for r in rec.of("AGENT_RUN_FINISHED")] == [expected, expected]
    plain = Recorder()
    await Executor(repo.parent, plain).run_card_job(card_job([{"name": "A", "command": "echo ok"}]))
    assert "handoff_chars" not in plain.of("AGENT_RUN_FINISHED")[0]


COMMIT_AND_EMIT = (
    "mkdir -p .agentic-tmp && echo t > .agentic-tmp/out.txt && echo a > a.txt && echo b > b.txt "
    "&& git add a.txt b.txt && git -c user.email=t@e.com -c user.name=T commit -qm one "
    "&& echo c > c.txt && git add c.txt && git -c user.email=t@e.com -c user.name=T commit -qm two "
    "&& echo dirty > dirty.txt && " + emits(CONTENT)
)


async def test_system_refs_cover_what_was_committed_and_the_pr(repo: Path, fake_gh: Any) -> None:
    fake_gh.update(prs={"feature/abc-setup": {"url": "https://github.com/acme/demo/pull/9", "state": "OPEN"}})
    rec = Recorder()
    await Executor(repo.parent, rec).run_card_job(
        card_job([{"name": "A", "command": COMMIT_AND_EMIT, "can_write": True}], produce_handoff=True)
    )
    done = rec.of("JOB_FINISHED")[0]
    assert done["status"] == "success"
    refs = done["handoff_system_refs"]
    assert sorted(f["path"] for f in refs["files"]) == ["a.txt", "b.txt", "c.txt"]
    assert {f["access"] for f in refs["files"]} == {"changed"} and {f["change"] for f in refs["files"]} == {"created"}
    assert len(refs["commits"]) == 2 and all(len(c["sha"]) == 40 for c in refs["commits"])
    assert refs["pr_url"] == "https://github.com/acme/demo/pull/9"
    assert rec.of("AGENT_RUN_FINISHED")[0]["warnings"] == []
    assert all(call[:2] == ["pr", "view"] for call in fake_gh.calls)


async def test_system_refs_are_empty_without_commits_or_pr_and_survey_runs_once(repo: Path, fake_gh: Any) -> None:
    rec = Recorder()
    steps_ = [{"name": "A", "command": "echo ok"}, {"name": "B", "command": emits(CONTENT)}]
    await Executor(repo.parent, rec).run_card_job(card_job(steps_, produce_handoff=True))
    assert rec.of("JOB_FINISHED")[0]["handoff_system_refs"] == {}
    assert len(fake_gh.calls) == 1  # one survey for the whole job, none for the first step


async def test_system_refs_only_on_producing_columns_that_succeed(repo: Path, fake_gh: Any) -> None:
    plain = Recorder()
    await Executor(repo.parent, plain).run_card_job(card_job([{"name": "A", "command": "echo ok"}]))
    assert "handoff_system_refs" not in plain.of("JOB_FINISHED")[0]
    failed = Recorder()
    await Executor(repo.parent, failed).run_card_job(
        card_job([{"name": "A", "command": "echo nope; exit 3"}], produce_handoff=True)
    )
    assert failed.of("JOB_FINISHED")[0]["status"] == "failed"
    assert "handoff_system_refs" not in failed.of("JOB_FINISHED")[0]
    assert fake_gh.calls == []


async def test_survey_failure_keeps_the_column_and_warns_in_portuguese(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def boom(*_: Any, **__: Any) -> str:
        raise git_tools.GitError("git merge-base falhou")

    monkeypatch.setattr(git_tools, "merge_base", boom)
    rec = Recorder()
    await Executor(repo.parent, rec).run_card_job(
        card_job([{"name": "A", "command": emits(CONTENT)}], produce_handoff=True)
    )
    run = rec.of("AGENT_RUN_FINISHED")[0]
    assert run["status"] == "success" and run["handoff"] == CONTENT
    assert [w["code"] for w in run["warnings"]] == ["handoff_system_refs_failed"]
    assert run["warnings"][0]["detail"] == "git merge-base falhou"
    assert "Referências do sistema não levantadas" in rec.output()
    done = rec.of("JOB_FINISHED")[0]
    assert done["status"] == "success" and "handoff_system_refs" not in done


# --- Agent references: format, existence and the single retry (epic 3d19367b, D4) ---------------------------

LOGIN = "def login():\n    return True\n"


def block(refs: Any, content: dict[str, Any] = CONTENT) -> str:
    return "Done.\n<handoff>" + json.dumps({**content, "refs": refs}) + "</handoff>"


def refs_of(*paths: str, note: str | None = None) -> dict[str, Any]:
    return {"files": [{"path": p, **({"note": note} if note else {})} for p in paths]}


def commit_in_main(repo: Path, files: dict[str, str]) -> None:
    for name, text in files.items():
        (repo / name).write_text(text)
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "base")


def emitting(text: str) -> str:
    return "printf '%s' " + shlex.quote(text)


def resumable(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *texts: str) -> FakeHandoffClaude:
    """A fake agent whose first turn commits login.py and answers `texts[0]`; the next turns only answer."""
    plan: list[dict[str, Any]] = []
    for i, text in enumerate(texts):
        turn = {"events": stream_turn(text, session_id="sess-r", msg_id=f"m{i}")}
        if i == 0:
            turn.update(write_files={"login.py": LOGIN}, commit_message="feat: login")
        plan.append(turn)
    return FakeHandoffClaude(tmp_path, monkeypatch, plan=plan)


async def run_resumable(repo: Path, fake: FakeHandoffClaude) -> tuple[Recorder, dict[str, Any]]:
    rec = Recorder()
    await Executor(repo.parent, rec, agent_command=fake.command).run_card_job(
        card_job([{"name": "Dev", "can_write": True}], produce_handoff=True)
    )
    assert rec.of("JOB_FINISHED")[0]["status"] == "success"
    return rec, rec.of("AGENT_RUN_FINISHED")[0]


async def test_valid_refs_ride_with_the_handoff_and_notes_are_cut_with_a_warning(repo: Path) -> None:
    long_note = "n" * 250
    command = "echo a > a.txt && git add a.txt && git commit -qm one && " + emitting(
        block(
            {
                "files": [{"path": "a.txt", "note": long_note}, {"path": "./a.txt"}],
                "checks": [{"name": "pytest", "result": "not_run"}],
            }
        )
    )
    rec = Recorder()
    await Executor(repo.parent, rec).run_card_job(
        card_job([{"name": "A", "command": command, "can_write": True}], produce_handoff=True)
    )
    run = rec.of("AGENT_RUN_FINISHED")[0]
    assert run["handoff"]["refs"] == {
        "files": [{"path": "a.txt", "note": "n" * 200}, {"path": "a.txt", "note": None}],
        "checks": [{"name": "pytest", "result": "not_run", "note": None}],
    }
    assert [w["code"] for w in run["warnings"]] == ["handoff_note_truncated"]
    assert "200" in run["warnings"][0]["detail"]


async def test_removed_and_renamed_files_are_valid_references(repo: Path) -> None:
    commit_in_main(repo, {"old.txt": "o\n", "was.txt": "same content here\n" * 5})
    command = (
        "git rm -q old.txt && git mv was.txt now.txt && git commit -qm move && "
        + emitting(block(refs_of("old.txt", "was.txt", "now.txt")))
    )
    rec = Recorder()
    await Executor(repo.parent, rec).run_card_job(
        card_job([{"name": "A", "command": command, "can_write": True}], produce_handoff=True)
    )
    run = rec.of("AGENT_RUN_FINISHED")[0]
    assert [f["path"] for f in run["handoff"]["refs"]["files"]] == ["old.txt", "was.txt", "now.txt"]
    assert run["warnings"] == []


@pytest.mark.parametrize(
    ("path", "setup"),
    [
        ("ghost.txt", "true"),  # does not exist (also what a file of another repository looks like)
        ("loose.txt", "echo l > loose.txt"),  # exists, never versioned
        ("pkg", "mkdir pkg && echo p > pkg/m.txt && git add pkg && git commit -qm pkg"),  # a folder
        ("A.TXT", "echo a > a.txt && git add a.txt && git commit -qm a"),  # exact match, no case folding
    ],
)
async def test_nonexistent_untracked_folder_and_wrong_case_are_discarded_without_a_resumable_session(
    repo: Path, path: str, setup: str
) -> None:
    rec = Recorder()
    await Executor(repo.parent, rec).run_card_job(
        card_job([{"name": "A", "command": f"{setup} && " + emitting(block(refs_of(path))), "can_write": True}], produce_handoff=True)
    )
    run = rec.of("AGENT_RUN_FINISHED")[0]
    assert run["status"] == "success" and run["handoff"] == CONTENT  # text kept, references dropped
    (warning,) = run["warnings"]
    assert warning["code"] == "handoff_refs_discarded" and warning["reason"] == "existence"
    assert f"files[0]: '{path}' não é um arquivo versionado deste repositório" in warning["detail"]
    assert "não havia como pedir correção" in warning["detail"]
    assert rec.of("JOB_FINISHED")[0]["status"] == "success"


async def test_format_problem_without_a_session_is_discarded_with_reason_format(repo: Path) -> None:
    rec = Recorder()
    await Executor(repo.parent, rec).run_card_job(
        card_job([{"name": "A", "command": emitting(block(refs_of("/etc/passwd")))}], produce_handoff=True)
    )
    run = rec.of("AGENT_RUN_FINISHED")[0]
    assert run["handoff"] == CONTENT
    assert run["warnings"][0]["reason"] == "format" and "caminho absoluto" in run["warnings"][0]["detail"]


async def test_invalid_reference_gets_the_single_retry_with_the_reason_and_the_fix_is_kept(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fixed = {"files": [{"path": "login.py", "note": "entrypoint"}], "checks": [{"name": "pytest", "result": "passed"}]}
    fake = resumable(tmp_path, monkeypatch, block(refs_of("nope.py")), block(fixed))
    rec, run = await run_resumable(repo, fake)
    calls = fake.calls()
    assert len(calls) == 2  # one model call beyond the answer itself
    assert calls[1]["resume"] == "sess-r" and calls[1]["can_write_env"] == "0"
    assert "invalid references: files[0]: 'nope.py' is not a file tracked by git" in calls[1]["prompt"]
    assert run["handoff"]["refs"] == {
        "files": [{"path": "login.py", "note": "entrypoint"}],
        "checks": [{"name": "pytest", "result": "passed", "note": None}],
    }
    assert [w["code"] for w in run["warnings"]] == ["handoff_retried"]
    assert run["output"].endswith("</handoff>") and "login.py" in run["output"]


async def test_reference_that_persists_after_the_retry_is_discarded_and_the_column_goes_on(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = resumable(tmp_path, monkeypatch, block(refs_of("nope.py")), block(refs_of("still-nope.py")), block(refs_of("login.py")))
    rec, run = await run_resumable(repo, fake)
    assert len(fake.calls()) == 2  # never a second retry
    assert run["handoff"] == CONTENT
    (warning,) = run["warnings"]
    assert warning["code"] == "handoff_refs_discarded" and warning["reason"] == "existence"
    assert "persistiu após a nova tentativa" in warning["detail"] and "still-nope.py" in warning["detail"]
    assert "Referências do agente descartadas" in rec.output()


async def test_text_retry_that_returns_invalid_references_keeps_the_text_without_a_second_attempt(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    broken = "Done.\n<handoff>" + json.dumps({"summary": "S", "decisions": []}) + "</handoff>"
    fake = resumable(tmp_path, monkeypatch, broken, block({"files": "a.py"}), block(refs_of("login.py")))
    rec, run = await run_resumable(repo, fake)
    assert len(fake.calls()) == 2
    assert run["handoff"] == CONTENT
    assert [w["code"] for w in run["warnings"]] == ["handoff_retried", "handoff_refs_discarded"]
    assert run["warnings"][1]["reason"] == "format" and "files: files não é uma lista" in run["warnings"][1]["detail"]


async def test_invalid_reference_whose_retry_loses_the_text_keeps_the_original_text(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = resumable(tmp_path, monkeypatch, block(refs_of("nope.py")), "no block this time")
    _, run = await run_resumable(repo, fake)
    assert run["handoff"] == CONTENT
    assert [w["code"] for w in run["warnings"]] == ["handoff_refs_discarded"]
    assert "persistiu após a nova tentativa" in run["warnings"][0]["detail"]


async def test_valid_references_cost_no_retry(repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fake = resumable(tmp_path, monkeypatch, block(refs_of("login.py", note="the entrypoint")))
    _, run = await run_resumable(repo, fake)
    assert len(fake.calls()) == 1
    assert run["handoff"]["refs"]["files"] == [{"path": "login.py", "note": "the entrypoint"}]
    assert run["warnings"] == []


async def test_references_are_not_checked_when_they_are_absent(repo: Path) -> None:
    rec = Recorder()
    await Executor(repo.parent, rec).run_card_job(card_job([{"name": "A", "command": emits(CONTENT)}], produce_handoff=True))
    assert rec.of("AGENT_RUN_FINISHED")[0]["handoff"] == CONTENT


async def test_unlistable_tracked_files_discard_without_retry(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def boom(*_: Any, **__: Any) -> set[str]:
        raise git_tools.GitError("git ls-files falhou")

    monkeypatch.setattr(git_tools, "tracked_files", boom)
    rec = Recorder()
    await Executor(repo.parent, rec).run_card_job(
        card_job([{"name": "A", "command": emitting(block(refs_of("a.py")))}], produce_handoff=True)
    )
    run = rec.of("AGENT_RUN_FINISHED")[0]
    assert run["handoff"] == CONTENT and run["status"] == "success"
    assert run["warnings"][0]["reason"] == "unverifiable"
    assert rec.of("JOB_FINISHED")[0]["status"] == "success"


# ---------- instruction and extraction guided by the manifest (epic 04edd5a0, D6/D7) ----------

PLAN_MANIFEST = {
    "produce": {
        "default_fields": ["summary", "decisions"],
        "extras": [
            {"key": "estrategia", "description": "", "max_chars": 30},
            {"key": "pontos_de_atencao", "description": "", "max_chars": 2000},
        ],
    }
}


def test_instruction_comes_from_the_manifest_of_every_producer_step_in_the_fixed_part() -> None:
    job = card_job([{"name": "A", "context_manifest": PLAN_MANIFEST}, {"name": "B"}], produce_handoff=False)
    first, last = job["steps"]
    instruction = build_handoff_instruction(PLAN_MANIFEST["produce"])
    assert instruction in build_card_parts(job, first).fixed
    assert instruction not in build_card_parts(job, first).variable
    assert "Handoff" not in build_card_parts(job, last).fixed  # not a producer: no instruction


def test_instruction_is_the_same_text_on_different_boards() -> None:
    one = card_job([{"name": "A", "context_manifest": PLAN_MANIFEST}], board_name="Kanban A")
    other = card_job([{"name": "A", "context_manifest": PLAN_MANIFEST}], board_name="Kanban B", branch_name="other")
    assert build_card_parts(one, one["steps"][0]).fixed == build_card_parts(other, other["steps"][0]).fixed


def test_instruction_names_only_declared_extras() -> None:
    job = card_job([{"name": "A", "context_manifest": PLAN_MANIFEST}])
    fixed = build_card_parts(job, job["steps"][0]).fixed
    assert "`estrategia` (text, at most 30 characters" in fixed and "`pontos_de_atencao`" in fixed
    assert "`risks`" not in fixed


def test_without_a_manifest_the_last_step_of_a_producing_column_keeps_the_default_instruction() -> None:
    job = card_job([{"name": "A"}], produce_handoff=True)
    assert HANDOFF_INSTRUCTION in build_card_parts(job, job["steps"][0]).fixed


def test_retry_prompt_carries_the_instruction_of_the_manifest() -> None:
    prompt = build_handoff_retry_prompt("field 'summary' missing or invalid", PLAN_MANIFEST["produce"])
    assert build_handoff_instruction(PLAN_MANIFEST["produce"]) in prompt and "`estrategia`" in prompt


async def test_read_only_retry_runs_for_any_producer_step_and_cuts_extras(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    first = "<handoff>{\"decisions\": []}</handoff>"
    fixed = {"summary": "Plano", "decisions": ["d"], "extras": {"estrategia": "e" * 50, "outro": "x"}}
    turn1 = stream_turn(first, session_id="sess-plan", msg_id="m1")
    turn2 = stream_turn(f"<handoff>{json.dumps(fixed)}</handoff>", session_id="sess-plan", msg_id="m2")
    fake = FakeHandoffClaude(tmp_path, monkeypatch, plan=[{"events": turn1}, {"events": turn2}])
    rec = Recorder()
    executor = Executor(repo.parent, rec, agent_command=fake.command)
    # The column does not flag a handoff: the step produces because its manifest says so.
    await executor.run_card_job(card_job([{"name": "Planner", "context_manifest": PLAN_MANIFEST}], produce_handoff=False))

    calls = fake.calls()
    assert len(calls) == 2 and calls[1]["resume"] == "sess-plan" and calls[1]["can_write_env"] == "0"
    assert "`estrategia`" in calls[1]["prompt"]
    run = rec.of("AGENT_RUN_FINISHED")[0]
    assert run["handoff"] == {
        "summary": "Plano", "decisions": ["d"], "pending": [], "risks": [], "extras": {"estrategia": "e" * 30},
    }
    codes = [w["code"] for w in run["warnings"]]
    assert codes == ["handoff_retried", "handoff_extra_truncated", "handoff_extra_ignored"]
