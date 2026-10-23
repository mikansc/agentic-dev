import asyncio
import subprocess
from pathlib import Path

from agentic_runner.executor import Executor, render_command
from tests.conftest import Recorder, card_job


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


async def test_second_agent_does_not_run_after_failure(repo: Path) -> None:
    rec = Recorder()
    await Executor(repo, rec).run_card_job(
        card_job([{"name": "A", "command": "echo boom; exit 3"}, {"name": "B", "command": "echo never"}])
    )
    finished = rec.of("JOB_FINISHED")[0]
    assert finished["status"] == "failed"
    assert "exited with code 3" in finished["error"]
    assert "never" not in rec.output()


async def test_cancel_terminates_process(repo: Path) -> None:
    rec = Recorder()
    executor = Executor(repo, rec)
    executor.submit(card_job([{"name": "Slow", "command": "echo start; sleep 30"}]))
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
    assert executor.active_jobs == []


async def test_agent_command_template_quotes_prompt(repo: Path) -> None:
    rec = Recorder()
    executor = Executor(repo, rec, agent_command="printf '%s|%s' {name} {prompt}")
    await executor.run_card_job(card_job([{"name": "Dev", "prompt": "it's $HOME `x`"}]))
    assert rec.of("JOB_FINISHED")[0]["status"] == "success", rec.messages
    assert "Dev|it's $HOME `x`" in rec.output()


def test_render_prefers_explicit_command() -> None:
    assert render_command("x {prompt}", {"name": "a", "command": "make test"}, "p") == "make test"


async def test_non_git_directory_still_runs(tmp_path: Path) -> None:
    rec = Recorder()
    await Executor(tmp_path, rec).run_card_job(card_job([{"name": "A", "command": "echo ok"}]))
    assert rec.of("JOB_FINISHED")[0]["status"] == "success"
    assert "not a git repository" in rec.output()


async def test_stage_job_chains_agents_and_returns_last_output(tmp_path: Path) -> None:
    rec = Recorder()
    executor = Executor(tmp_path, rec)
    await executor.run_stage_job(
        {
            "type": "STAGE_DISPATCH",
            "job_id": "s-1",
            "delivery_id": "d-1",
            "phase": "task_breakdown",
            "title": "Auth",
            "objective": "Login",
            "context": {"discovery": "reqs"},
            "agents": [
                {"name": "Planner", "command": "echo draft"},
                # The second agent sees the first one's output in its prompt.
                {"name": "Refiner", "command": 'printf -- "- [ ] Task A\\n"; echo "$AGENTIC_PROMPT" | grep -c draft >&2'},
            ],
        }
    )
    finished = rec.of("STAGE_FINISHED")[0]
    assert finished["status"] == "success"
    assert finished["output"] == "- [ ] Task A"
    assert all(m["phase"] == "task_breakdown" for m in rec.of("LOG_STREAM"))
    assert any(m["stream"] == "stderr" and m["chunk"].strip() == "1" for m in rec.of("LOG_STREAM"))
