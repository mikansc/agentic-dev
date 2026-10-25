"""Runs dispatched jobs locally and reports progress through `emit` (sent over the WebSocket).

- JOB_DISPATCH  -> checkout branch, column actions, then the column's steps in order.
- STAGE_DISPATCH -> the phase's steps in order; the last step's answer is the phase artifact.

Each step runs one catalog agent and reports AGENT_RUN_STARTED / AGENT_RUN_FINISHED with its
final answer, the skills it called and any warnings. A step only starts if the previous one
succeeded, and receives the previous answer only when `chain_previous` is set.

Agents without `can_write` run under the WorkspaceGuard: whatever they change in the repository
is reverted when they finish. Agents with `can_write` get edits inside the repository and a fixed
list of shell commands auto-approved. All jobs are serialized because they share one working tree.
"""

import asyncio
import contextlib
import logging
import shlex
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from agentic_runner.tools import git, github, workspace_guard
from agentic_runner.tools.agent_output import AgentOutputParser, format_denials
from agentic_runner.tools.process import run_streaming

logger = logging.getLogger(__name__)

Emit = Callable[[dict[str, Any]], Awaitable[None]]
Log = Callable[[str, str], Awaitable[None]]
PromptBuilder = Callable[[dict[str, Any], str | None], str]

# `--` ends option parsing: --disallowedTools is variadic and would otherwise swallow the prompt.
DEFAULT_AGENT_COMMAND = "claude -p --output-format stream-json --verbose {tool_flags} -- {prompt}"
# Added to the default command for agents without write access (the guard still reverts anything else).
READ_ONLY_TOOL_FLAGS = '--disallowedTools "Edit,Write,NotebookEdit"'
# Agents with write access: `claude -p` has nobody to approve prompts, so edits inside the repository are
# auto-accepted and only these shell commands run; everything else is denied (and reported).
WRITE_ALLOWED_COMMANDS = (
    "ls", "pwd", "mkdir",
    "git status", "git diff", "git log", "git show", "git add", "git commit", "git rm", "git mv", "git restore",
    "uv", "npm", "pnpm", "yarn",
    "pytest", "ruff", "mypy", "npx vitest", "npx tsc", "npx eslint",
)
# Deny rules win over allow rules: nothing leaves the machine from an agent (column actions push instead).
WRITE_DENIED_RULES = (
    "Bash(git push *)", "Bash(npm publish *)", "Bash(pnpm publish *)", "Bash(yarn publish *)", "Bash(uv publish *)",
)
# User settings are skipped because user hooks may rewrite commands (e.g. `git` -> `rtk git`) past the rules.
WRITE_TOOL_FLAGS = shlex.join(
    [
        "--setting-sources", "project,local",
        "--permission-mode", "acceptEdits",
        "--allowedTools", *(rule for cmd in WRITE_ALLOWED_COMMANDS for rule in (f"Bash({cmd})", f"Bash({cmd} *)")),
        "--disallowedTools", *WRITE_DENIED_RULES,
    ]
)
# Longest previous answer handed to a chained step; the full answer stays in the previous step's run.
MAX_CHAIN_CHARS = 100_000


class AgentFailed(Exception):
    def __init__(self, message: str, parser: AgentOutputParser | None = None) -> None:
        super().__init__(message)
        self.parser = parser  # set when the agent ran: its answer is still reported


def _now() -> str:
    return datetime.now(UTC).isoformat()


def build_card_prompt(job: dict[str, Any], step: dict[str, Any], chained: str | None = None) -> str:
    parts = [
        step.get("prompt") or f"You are {step['name']}.",
        f"## Task: {job['title']}",
        job.get("description") or "",
        f"Work on git branch `{job['branch_name']}` (Kanban column: {job['column']}).",
    ]
    if step.get("skills"):
        parts.append("Allowed skills: " + ", ".join(step["skills"]))
    if chained is not None:
        parts.append(f"## Output of the previous agent\n{chained}")
    return "\n\n".join(p for p in parts if p)


def build_stage_prompt(job: dict[str, Any], step: dict[str, Any], chained: str | None = None) -> str:
    parts = [
        step.get("prompt") or f"You are {step['name']}.",
        f"## Delivery: {job['title']}\nObjective: {job.get('objective', '')}",
        # phase_name is optional: older control planes only send the key.
        f"## Current phase: {job.get('phase_name') or job['phase']}",
    ]
    for phase, content in (job.get("context") or {}).items():
        parts.append(f"## Approved artifact — {phase}\n{content}")
    if step.get("skills"):
        parts.append("Allowed skills: " + ", ".join(step["skills"]))
    if chained is not None:
        parts.append(f"## Output of the previous agent\n{chained}")
    if job["phase"] == "task_breakdown":
        parts.append("Answer with a Markdown checklist: one `- [ ] <task title>` per task, details indented below.")
    return "\n\n".join(parts)


def render_command(template: str, step: dict[str, Any], prompt: str) -> str:
    if step.get("command"):
        return str(step["command"])
    return template.format(
        prompt=shlex.quote(prompt),
        model=shlex.quote(step.get("model") or ""),
        name=shlex.quote(step["name"]),
        tool_flags=WRITE_TOOL_FLAGS if step.get("can_write") else READ_ONLY_TOOL_FLAGS,
    )


def chained_input(previous: str, warnings: list[dict[str, str]]) -> str:
    if len(previous) <= MAX_CHAIN_CHARS:
        return previous
    warnings.append(
        {
            "code": "chain_input_truncated",
            "detail": f"Previous answer truncated from {len(previous)} to {MAX_CHAIN_CHARS} characters",
        }
    )
    return previous[:MAX_CHAIN_CHARS]


class Executor:
    def __init__(self, repo_path: Path, emit: Emit, agent_command: str = DEFAULT_AGENT_COMMAND) -> None:
        self.repo_path = repo_path
        self.emit = emit
        self.agent_command = agent_command
        self._tasks: dict[str, asyncio.Task[None]] = {}
        self._repo_lock = asyncio.Lock()

    @property
    def active_jobs(self) -> list[str]:
        return list(self._tasks)

    def submit(self, message: dict[str, Any]) -> None:
        job_id = str(message["job_id"])
        runner = self.run_card_job if message["type"] == "JOB_DISPATCH" else self.run_stage_job
        task = asyncio.create_task(runner(message), name=f"job-{job_id}")
        self._tasks[job_id] = task
        task.add_done_callback(lambda _: self._tasks.pop(job_id, None))

    def cancel(self, job_id: str | None) -> bool:
        task = self._tasks.get(str(job_id)) if job_id else None
        if task is None:
            return False
        task.cancel()
        return True

    async def shutdown(self) -> None:
        tasks = list(self._tasks.values())
        for task in tasks:
            task.cancel()
        for task in tasks:
            with contextlib.suppress(asyncio.CancelledError):
                await task

    # ---------- steps ----------

    async def _run_agent(self, step: dict[str, Any], prompt: str, log: Log) -> AgentOutputParser:
        env = {
            "AGENTIC_AGENT_NAME": step["name"],
            "AGENTIC_AGENT_MODEL": step.get("model") or "",
            "AGENTIC_SKILLS": ",".join(step.get("skills") or []),
            "AGENTIC_PROMPT": prompt,
            "AGENTIC_CAN_WRITE": "1" if step.get("can_write") else "0",
        }
        parser = AgentOutputParser()

        async def on_output(stream: str, chunk: str) -> None:
            if stream != "stdout":
                await log(stream, chunk)
            elif (shown := parser.feed(chunk)) is not None:
                await log(stream, shown)

        await log("system", f"▶ Agent '{step['name']}' started\n")
        command = render_command(self.agent_command, step, prompt)
        code = await run_streaming(command, self.repo_path, on_output, env=env)
        if code != 0:
            raise AgentFailed(f"Agent '{step['name']}' exited with code {code}", parser)
        if parser.is_error:
            raise AgentFailed(f"Agent '{step['name']}' reported an error: {parser.output[:500]}", parser)
        await log("system", f"✔ Agent '{step['name']}' finished\n")
        return parser

    async def _run_step(
        self, job_id: str, step: dict[str, Any], previous: str | None, build_prompt: PromptBuilder, log: Log
    ) -> str:
        """Runs one step and reports it; returns the agent's final answer or raises on failure."""
        index = step["step_index"]
        warnings: list[dict[str, str]] = []
        chained = chained_input(previous, warnings) if step.get("chain_previous") and previous is not None else None
        result: dict[str, Any] = {
            "type": "AGENT_RUN_FINISHED",
            "job_id": job_id,
            "step_index": index,
            "chained_input": chained,
            "warnings": warnings,
            "skills_called": [],
            "output": "",
        }
        await self.emit({"type": "AGENT_RUN_STARTED", "job_id": job_id, "step_index": index, "started_at": _now()})
        snap: workspace_guard.Snapshot | None = None
        try:
            if not step.get("can_write"):
                try:
                    snap = await workspace_guard.snapshot(self.repo_path)
                except workspace_guard.NotAGitRepository as exc:
                    raise AgentFailed("Read-only agent requires a git repository") from exc
            parser: AgentOutputParser | None = None
            try:
                parser = await self._run_agent(step, build_prompt(step, chained), log)
            finally:
                if snap is not None:
                    reverted = await workspace_guard.restore(self.repo_path, snap)
                    if reverted:
                        warnings.append({"code": "write_attempt", "detail": "Reverted: " + ", ".join(reverted)})
                        await log("system", f"↺ Reverted changes of read-only agent: {', '.join(reverted)}\n")
            if denials := parser.permission_denials:
                warnings.append({"code": "permission_denied", "detail": format_denials(denials, self.repo_path)})
                await log("system", f"⛔ Agent '{step['name']}' was denied {len(denials)} action(s)\n")
                if step.get("can_write"):
                    # A write agent that was blocked did not finish its work: fail rather than auto-advance.
                    raise AgentFailed(
                        f"Agent '{step['name']}' was denied {len(denials)} action(s); see the permission_denied warning",
                        parser,
                    )
            result.update(status="success", output=parser.output, skills_called=parser.skills_called)
            return parser.output
        except asyncio.CancelledError:
            result.update(status="cancelled", error="Job cancelled")
            raise
        except Exception as exc:
            if isinstance(exc, AgentFailed) and exc.parser is not None:
                result.update(output=exc.parser.output, skills_called=exc.parser.skills_called)
            result.update(status="failed", error=str(exc))
            raise
        finally:
            result["finished_at"] = _now()
            await self.emit(result)

    async def _run_steps(self, job: dict[str, Any], build_prompt: PromptBuilder, log: Log) -> str:
        answer: str | None = None
        for step in job["steps"]:
            answer = await self._run_step(str(job["job_id"]), step, answer, build_prompt, log)
        return answer or ""

    # ---------- card jobs ----------

    async def run_card_job(self, job: dict[str, Any]) -> None:
        task_id, job_id = job["task_id"], job["job_id"]

        async def log(stream: str, chunk: str) -> None:
            await self.emit({"type": "LOG_STREAM", "task_id": task_id, "job_id": job_id, "stream": stream, "chunk": chunk})

        result: dict[str, Any] = {"type": "JOB_FINISHED", "task_id": task_id, "job_id": job_id}
        try:
            async with self._repo_lock:
                await self.emit({"type": "JOB_STARTED", "task_id": task_id, "job_id": job_id})
                if await git.is_repo(self.repo_path):
                    await log("system", (await git.checkout_branch(self.repo_path, job["branch_name"], job["base_branch"])) + "\n")
                else:
                    await log("system", f"{self.repo_path} is not a git repository; skipping checkout\n")
                if "ensure_pull_request" in job.get("actions", []):
                    url = await github.ensure_pull_request(
                        self.repo_path, job["branch_name"], job["base_branch"], job["title"], job.get("description", "")
                    )
                    await log("system", f"Pull request: {url}\n")
                await self._run_steps(job, lambda step, chained: build_card_prompt(job, step, chained), log)
                result.update(
                    status="success",
                    commit_hash=await git.head_commit(self.repo_path),
                    summary=f"{len(job['steps'])} agent(s) completed in column {job['column']}",
                )
        except asyncio.CancelledError:
            result.update(status="cancelled", summary="Job cancelled")
        except Exception as exc:  # noqa: BLE001 - any failure is reported to the control plane
            logger.exception("Job %s failed", job_id)
            await log("stderr", f"✖ {exc}\n")
            result.update(status="failed", error=str(exc))
        await self.emit(result)

    # ---------- stage jobs ----------

    async def run_stage_job(self, job: dict[str, Any]) -> None:
        delivery_id, phase, job_id = job["delivery_id"], job["phase"], job["job_id"]

        async def log(stream: str, chunk: str) -> None:
            await self.emit(
                {"type": "LOG_STREAM", "delivery_id": delivery_id, "phase": phase, "job_id": job_id, "stream": stream, "chunk": chunk}
            )

        result: dict[str, Any] = {"type": "STAGE_FINISHED", "delivery_id": delivery_id, "phase": phase, "job_id": job_id}
        try:
            # Stage agents share the working tree too: a guard restore must never race another job's writes.
            async with self._repo_lock:
                output = await self._run_steps(job, lambda step, chained: build_stage_prompt(job, step, chained), log)
            result.update(status="success", output=output)
        except asyncio.CancelledError:
            result.update(status="cancelled")
        except Exception as exc:  # noqa: BLE001
            logger.exception("Stage job %s failed", job_id)
            await log("stderr", f"✖ {exc}\n")
            result.update(status="failed", error=str(exc))
        await self.emit(result)
