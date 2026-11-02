"""Runs dispatched jobs locally and reports progress through `emit` (sent over the WebSocket).

- JOB_DISPATCH  -> in the card's worktree (on its branch): column actions, then the column's steps in order.
- STAGE_DISPATCH -> in the delivery's worktree (detached on origin/<base>): the phase's steps in order; the
  last step's answer is the phase artifact.
- DISCOVER_DISPATCH -> one turn of an idea's refinement chat, read-only, in the project's discover
  worktree, resuming the idea's Claude Code session (research R3/R4).

Each step runs one catalog agent and reports AGENT_RUN_STARTED / AGENT_RUN_FINISHED with its
final answer, the skills it called and any warnings. A step only starts if the previous one
succeeded, and receives the previous answer only when `chain_previous` is set.

Agents without `can_write` run under the WorkspaceGuard: whatever they change in the repository
is reverted when they finish. Agents with `can_write` get edits inside the repository and a fixed
list of shell commands auto-approved.

Card and stage jobs run in their own worktrees (`JobWorktrees`, feature 028), never in the `--repo`
clone, and at most `slots.limit` of them at once (the project's `max_parallel`). Discover turns run in
their own worktree too and take no slot (FR-011).
"""

import asyncio
import contextlib
import functools
import logging
import shlex
from collections.abc import Awaitable, Callable, Coroutine
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from agentic_runner.discover_worktree import DiscoverWorktree
from agentic_runner.handoff import HANDOFF_INSTRUCTION, HandoffError, extract_handoff, render_handoff
from agentic_runner.job_worktrees import JobWorktrees, WorktreeKind
from agentic_runner.slots import SlotLimiter
from agentic_runner.tools import git, github, workspace_guard
from agentic_runner.tools.agent_output import AgentOutputParser, format_denials, merge_usage
from agentic_runner.tools.process import run_streaming

logger = logging.getLogger(__name__)

Emit = Callable[[dict[str, Any]], Awaitable[None]]
Log = Callable[[str, str], Awaitable[None]]
# (step, chained input, the step's warnings) -> prompt; a builder may add warnings (e.g. truncation).
PromptBuilder = Callable[[dict[str, Any], str | None, list[dict[str, str]]], str]
# (step, its final answer) -> extra fields of its AGENT_RUN_FINISHED; raises AgentFailed to fail the step.
StepFinisher = Callable[[dict[str, Any], AgentOutputParser], dict[str, Any]]

# `--` ends option parsing: --disallowedTools is variadic and would otherwise swallow the prompt.
DEFAULT_AGENT_COMMAND = "claude -p --output-format stream-json --verbose {tool_flags} -- {prompt}"
# Every agent may call the Agentic Dev MCP server (e.g. `create_card` from a review), since `claude -p` has
# nobody to approve the call. Irreversible tools stay denied: the server asks for user confirmation first.
AGENTIC_MCP_ALLOWED = "mcp__agentic-dev"
AGENTIC_MCP_DENIED = ["mcp__agentic-dev__delete_card", "mcp__agentic-dev__delete_agent", "mcp__agentic-dev__archive_delivery"]
# Added to the default command for agents without write access (the guard still reverts anything else).
READ_ONLY_TOOL_FLAGS = shlex.join(
    ["--allowedTools", AGENTIC_MCP_ALLOWED, "--disallowedTools", "Edit,Write,NotebookEdit", *AGENTIC_MCP_DENIED]
)
# Agents with write access: `claude -p` has nobody to approve prompts, so edits inside the repository are
# auto-accepted and every shell command is allowed.
# User settings are skipped because user hooks may rewrite commands (e.g. `git` -> `rtk git`).
WRITE_TOOL_FLAGS = shlex.join(
    [
        "--setting-sources", "project,local", "--permission-mode", "acceptEdits",
        "--allowedTools", "Bash", AGENTIC_MCP_ALLOWED, "--disallowedTools", *AGENTIC_MCP_DENIED,
    ]
)
# Discover turns: read-only flags plus the discover MCP tools (an agent must not drive its own idea), and
# `--resume <session>` in {session_flags} when the idea already has a Claude Code session.
DISCOVER_AGENT_COMMAND = "claude -p --output-format stream-json --verbose {tool_flags} {session_flags} -- {prompt}"
DISCOVER_MCP_DENIED = ["mcp__agentic-dev__*idea*"]
DISCOVER_TOOL_FLAGS = shlex.join(
    [
        "--allowedTools", AGENTIC_MCP_ALLOWED,
        "--disallowedTools", "Edit,Write,NotebookEdit", *AGENTIC_MCP_DENIED, *DISCOVER_MCP_DENIED,
    ]
)
# Error of `--resume` with a session the CLI no longer has (other machine, cleaned up, ...).
SESSION_NOT_FOUND = "No conversation found"
DEFAULT_DATA_DIR = Path.home() / ".agentic-runner"
# Longest previous answer handed to a chained step; the full answer stays in the previous step's run.
MAX_CHAIN_CHARS = 100_000


class AgentFailed(Exception):
    def __init__(self, message: str, parser: AgentOutputParser | None = None) -> None:
        super().__init__(message)
        self.parser = parser  # set when the agent ran: its answer is still reported


class SessionNotFound(AgentFailed):
    """`--resume` failed because the Claude Code session does not exist on this machine."""


def _now() -> str:
    return datetime.now(UTC).isoformat()


def column_label(job: dict[str, Any]) -> str:
    """Display name of the job's column; older servers only send its key (feature 026)."""
    return str(job.get("column_name") or job["column"])


def is_last_step(job: dict[str, Any], step: dict[str, Any]) -> bool:
    """A chain always runs to its end (restarts too), so the job's last step is the column's last agent."""
    return bool(job["steps"]) and step["step_index"] == job["steps"][-1]["step_index"]


def build_card_prompt(
    job: dict[str, Any],
    step: dict[str, Any],
    chained: str | None = None,
    warnings: list[dict[str, str]] | None = None,
) -> str:
    board = f", board: {job['board_name']}" if job.get("board_name") else ""
    parts = [
        step.get("prompt") or f"You are {step['name']}.",
        f"## Task: {job['title']}",
        job.get("description") or "",
        f"Work on git branch `{job['branch_name']}` (Kanban column: {column_label(job)}{board}).",
    ]
    if step.get("skills"):
        parts.append("Allowed skills: " + ", ".join(step["skills"]))
    # Feature 027: only the chain's first agent gets the previous column's handoff.
    if job.get("handoff") and step["step_index"] == 0:
        section = render_handoff(job["handoff"])
        parts.append(truncate_section(section, warnings if warnings is not None else [], "handoff_truncated", "Handoff"))
    if chained is not None:
        parts.append(f"## Output of the previous agent\n{chained}")
    if job.get("produce_handoff") and is_last_step(job, step):
        parts.append(HANDOFF_INSTRUCTION)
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


def build_discover_prompt(job: dict[str, Any], with_context: bool, transcript: bool = False) -> str:
    """A resumed session already has the instructions: it only gets the message (research R11)."""
    if not with_context:
        return str(job["message"])
    step = job["step"]
    parts = [step.get("prompt") or f"You are {step['name']}."]
    if step.get("skills"):
        parts.append("Allowed skills: " + ", ".join(step["skills"]))
    parts.append(f"## Projeto\n{job.get('project_name', '')} (branch padrão: `{job['base_branch']}`)")
    if transcript and job.get("transcript"):
        parts.append(f"## Histórico da conversa\n{job['transcript']}")
    parts.append(f"## Mensagem do usuário\n{job['message']}")
    return "\n\n".join(parts)


def render_discover_command(template: str, step: dict[str, Any], prompt: str, session_id: str | None) -> str:
    if step.get("command"):
        return str(step["command"])
    return template.format(
        prompt=shlex.quote(prompt),
        model=shlex.quote(step.get("model") or ""),
        name=shlex.quote(step["name"]),
        tool_flags=DISCOVER_TOOL_FLAGS,
        session_flags=shlex.join(["--resume", session_id]) if session_id else "",
    )


def render_command(template: str, step: dict[str, Any], prompt: str) -> str:
    if step.get("command"):
        return str(step["command"])
    return template.format(
        prompt=shlex.quote(prompt),
        model=shlex.quote(step.get("model") or ""),
        name=shlex.quote(step["name"]),
        tool_flags=WRITE_TOOL_FLAGS if step.get("can_write") else READ_ONLY_TOOL_FLAGS,
    )


def truncate_section(text: str, warnings: list[dict[str, str]], code: str, label: str) -> str:
    if len(text) <= MAX_CHAIN_CHARS:
        return text
    warnings.append({"code": code, "detail": f"{label} truncated from {len(text)} to {MAX_CHAIN_CHARS} characters"})
    return text[:MAX_CHAIN_CHARS]


def chained_input(previous: str, warnings: list[dict[str, str]]) -> str:
    return truncate_section(previous, warnings, "chain_input_truncated", "Previous answer")


def handoff_finisher(job: dict[str, Any]) -> StepFinisher | None:
    """For a producing column: the last step's answer must end with a valid handoff (feature 027)."""
    if not job.get("produce_handoff"):
        return None

    def finish(step: dict[str, Any], parser: AgentOutputParser) -> dict[str, Any]:
        if not is_last_step(job, step):
            return {}
        try:
            return {"handoff": extract_handoff(parser.output)}
        except HandoffError as exc:
            raise AgentFailed(f"Invalid handoff: {exc}", parser) from exc

    return finish


class Executor:
    def __init__(
        self,
        repo_path: Path,
        emit: Emit,
        agent_command: str = DEFAULT_AGENT_COMMAND,
        *,
        data_dir: Path | None = None,
        discover_command: str = DISCOVER_AGENT_COMMAND,
    ) -> None:
        self.repo_path = repo_path
        self.emit = emit
        self.agent_command = agent_command
        self.data_dir = data_dir or DEFAULT_DATA_DIR
        self.discover_command = discover_command
        self._project_id: str | None = None
        self._job_worktrees: JobWorktrees | None = None
        self._tasks: dict[str, asyncio.Task[None]] = {}
        # WORKTREE_RELEASE / WORKTREE_SYNC run in the background, apart from jobs: JOB_CANCEL never
        # targets them and a cancelled job releases nothing (R4). Cancelled on shutdown.
        self._maintenance: set[asyncio.Task[None]] = set()
        # Card and stage jobs running at once; follows the project's max_parallel (feature 028, R11).
        self.slots = SlotLimiter()
        self._worktrees: dict[str, DiscoverWorktree] = {}

    @property
    def project_id(self) -> str | None:
        """Project this runner is registered for (RUNNER_REGISTERED); keys the discover and job worktrees (R21)."""
        return self._project_id

    @project_id.setter
    def project_id(self, value: str | None) -> None:
        if value != self._project_id:
            self._project_id = value
            self._job_worktrees = None  # rebuilt for the new project on first use

    @property
    def worktrees(self) -> JobWorktrees:
        """Card and delivery worktrees of the registered project, created once the project is known.

        A dispatch only arrives after RUNNER_REGISTERED; "default" only keys an executor used without it.
        """
        if self._job_worktrees is None:
            self._job_worktrees = JobWorktrees(self.data_dir, self.repo_path, self._project_id or "default")
        return self._job_worktrees

    @property
    def active_jobs(self) -> list[str]:
        return list(self._tasks)

    def submit(self, message: dict[str, Any]) -> None:
        job_id = str(message["job_id"])
        handlers = {
            "JOB_DISPATCH": self.run_card_job,
            "STAGE_DISPATCH": self.run_stage_job,
            "DISCOVER_DISPATCH": self.run_discover_job,
        }
        runner = handlers.get(str(message.get("type")))
        if runner is None:
            logger.error("Ignoring job %s of unknown type %r", job_id, message.get("type"))
            return
        task = asyncio.create_task(runner(message), name=f"job-{job_id}")
        self._tasks[job_id] = task
        task.add_done_callback(lambda _: self._tasks.pop(job_id, None))

    def cancel(self, job_id: str | None) -> bool:
        task = self._tasks.get(str(job_id)) if job_id else None
        if task is None:
            return False
        task.cancel()
        return True

    @property
    def maintenance_tasks(self) -> list[asyncio.Task[None]]:
        return list(self._maintenance)

    def _background(self, coro: Coroutine[Any, Any, None], name: str) -> asyncio.Task[None]:
        task = asyncio.create_task(coro, name=name)
        self._maintenance.add(task)
        task.add_done_callback(self._maintenance.discard)
        return task

    def release_worktree(self, kind: str, worktree_id: str) -> asyncio.Task[None] | None:
        """WORKTREE_RELEASE: removes the worktree in the background once its job (if any) ends (FR-038)."""
        if kind not in ("card", "delivery") or not worktree_id:
            logger.warning("Ignoring WORKTREE_RELEASE of %r %r", kind, worktree_id)
            return None
        resolved: WorktreeKind = "card" if kind == "card" else "delivery"
        logger.info("Releasing %s worktree %s", kind, worktree_id)
        return self._background(self.worktrees.release(resolved, worktree_id), f"release-{kind}-{worktree_id}")

    def sync_worktrees(self, cards: list[str], deliveries: list[str]) -> asyncio.Task[None]:
        """WORKTREE_SYNC: removes, in the background, the worktrees of cards and deliveries no longer active (R2)."""
        logger.info("Syncing worktrees: %d active card(s), %d active delivery(ies)", len(cards), len(deliveries))
        return self._background(self.worktrees.sync(cards, deliveries), "worktree-sync")

    async def shutdown(self) -> None:
        tasks = [*self._tasks.values(), *self._maintenance]
        for task in tasks:
            task.cancel()
        for task in tasks:
            with contextlib.suppress(asyncio.CancelledError):
                await task

    # ---------- steps ----------

    async def _run_agent(
        self,
        step: dict[str, Any],
        prompt: str,
        log: Log,
        *,
        cwd: Path,
        command: str | None = None,
        stderr: list[str] | None = None,
        parser: AgentOutputParser | None = None,
    ) -> AgentOutputParser:
        env = {
            "AGENTIC_AGENT_NAME": step["name"],
            "AGENTIC_AGENT_MODEL": step.get("model") or "",
            "AGENTIC_SKILLS": ",".join(step.get("skills") or []),
            "AGENTIC_PROMPT": prompt,
            "AGENTIC_CAN_WRITE": "1" if step.get("can_write") else "0",
        }
        # The caller may own the parser, so a cancelled run still reports what it consumed.
        parser = parser or AgentOutputParser()

        async def on_output(stream: str, chunk: str) -> None:
            if stream == "stderr" and stderr is not None:
                stderr.append(chunk)
            if stream != "stdout":
                await log(stream, chunk)
            elif (shown := parser.feed(chunk)) is not None:
                await log(stream, shown)

        await log("system", f"▶ Agent '{step['name']}' started\n")
        command = command or render_command(self.agent_command, step, prompt)
        code = await run_streaming(command, cwd, on_output, env=env)
        if code != 0:
            raise AgentFailed(f"Agent '{step['name']}' exited with code {code}", parser)
        if parser.is_error:
            raise AgentFailed(f"Agent '{step['name']}' reported an error: {parser.output[:500]}", parser)
        await log("system", f"✔ Agent '{step['name']}' finished\n")
        return parser

    async def _run_step(
        self,
        job_id: str,
        step: dict[str, Any],
        previous: str | None,
        build_prompt: PromptBuilder,
        log: Log,
        finish: StepFinisher | None = None,
        *,
        cwd: Path,
    ) -> str:
        """Runs one step in `cwd` (the job's worktree) and reports it; returns its final answer or raises."""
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
        parser = AgentOutputParser()
        try:
            if not step.get("can_write"):
                try:
                    snap = await workspace_guard.snapshot(cwd)
                except workspace_guard.NotAGitRepository as exc:
                    raise AgentFailed("Read-only agent requires a git repository") from exc
            try:
                await self._run_agent(step, build_prompt(step, chained, warnings), log, cwd=cwd, parser=parser)
            finally:
                if snap is not None:
                    reverted = await workspace_guard.restore(cwd, snap)
                    if reverted:
                        warnings.append({"code": "write_attempt", "detail": "Reverted: " + ", ".join(reverted)})
                        await log("system", f"↺ Reverted changes of read-only agent: {', '.join(reverted)}\n")
            if denials := parser.permission_denials:
                warnings.append({"code": "permission_denied", "detail": format_denials(denials, cwd)})
                await log("system", f"⛔ Agent '{step['name']}' was denied {len(denials)} action(s)\n")
                if step.get("can_write"):
                    # A write agent that was blocked did not finish its work: fail rather than auto-advance.
                    raise AgentFailed(
                        f"Agent '{step['name']}' was denied {len(denials)} action(s); see the permission_denied warning",
                        parser,
                    )
            if finish is not None:
                result.update(finish(step, parser))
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
            if (usage := parser.usage) is not None:
                result["usage"] = usage
            await self.emit(result)

    async def _run_steps(
        self,
        job: dict[str, Any],
        build_prompt: PromptBuilder,
        log: Log,
        finish: StepFinisher | None = None,
        *,
        cwd: Path,
    ) -> str:
        # A chain restarted from step N > 0 starts with the saved output of step N-1 (protocol 3).
        answer: str | None = job.get("previous_output")
        for step in job["steps"]:
            answer = await self._run_step(str(job["job_id"]), step, answer, build_prompt, log, finish, cwd=cwd)
        return answer or ""

    # ---------- card jobs ----------

    async def _prepare_worktree(self, job: dict[str, Any], path: Path, log: Log) -> None:
        """Runs the project's setup command if needed (feature 028, US4): inside the job's slot and worktree
        lock, outside the `origin_lock`, before JOB_STARTED. A failure ends the job before any agent."""
        await self.worktrees.prepare(path, job.get("setup_command"), log)

    async def run_card_job(self, job: dict[str, Any]) -> None:
        task_id, job_id = job["task_id"], job["job_id"]

        async def log(stream: str, chunk: str) -> None:
            await self.emit({"type": "LOG_STREAM", "task_id": task_id, "job_id": job_id, "stream": stream, "chunk": chunk})

        result: dict[str, Any] = {"type": "JOB_FINISHED", "task_id": task_id, "job_id": job_id}
        try:
            # Order of contracts/runner-protocol.md: slot -> worktree lock -> worktree -> JOB_STARTED -> steps.
            async with self.slots:
                worktrees = self.worktrees
                path = worktrees.card_path(str(task_id))
                async with worktrees.lock(path):
                    await worktrees.ensure_card_worktree(str(task_id), job["branch_name"], job["base_branch"], log)
                    await self._prepare_worktree(job, path, log)
                    await self.emit({"type": "JOB_STARTED", "task_id": task_id, "job_id": job_id})
                    if "ensure_pull_request" in job.get("actions", []):
                        url = await github.ensure_pull_request(
                            path, job["branch_name"], job["base_branch"], job["title"], job.get("description", "")
                        )
                        await log("system", f"Pull request: {url}\n")
                    await self._run_steps(
                        job,
                        lambda step, chained, warnings: build_card_prompt(job, step, chained, warnings),
                        log,
                        handoff_finisher(job),
                        cwd=path,
                    )
                    result.update(
                        status="success",
                        commit_hash=await git.head_commit(path),
                        summary=f"{len(job['steps'])} agent(s) completed in column {column_label(job)}",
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
            async with self.slots:
                worktrees = self.worktrees
                path = worktrees.delivery_path(str(delivery_id))
                async with worktrees.lock(path):
                    await worktrees.ensure_delivery_worktree(str(delivery_id), job["base_branch"], log)
                    await self._prepare_worktree(job, path, log)
                    output = await self._run_steps(
                        job, lambda step, chained, _warnings: build_stage_prompt(job, step, chained), log, cwd=path
                    )
            result.update(status="success", output=output)
        except asyncio.CancelledError:
            result.update(status="cancelled")
        except Exception as exc:  # noqa: BLE001
            logger.exception("Stage job %s failed", job_id)
            await log("stderr", f"✖ {exc}\n")
            result.update(status="failed", error=str(exc))
        await self.emit(result)

    # ---------- discover turns ----------

    def _discover_worktree(self, job: dict[str, Any]) -> DiscoverWorktree:
        project_id = str(job.get("project_id") or self.project_id or "default")
        if project_id not in self._worktrees:
            self._worktrees[project_id] = DiscoverWorktree(self.data_dir, self.repo_path, project_id)
        return self._worktrees[project_id]

    async def _discover_attempt(
        self,
        job: dict[str, Any],
        cwd: Path,
        session_id: str | None,
        log: Log,
        parsers: list[AgentOutputParser],
        *,
        transcript: bool = False,
    ) -> AgentOutputParser:
        """One run of the discover agent, read-only: whatever it changes in the worktree is reverted.

        Its parser is appended to `parsers` before it runs, so the turn reports the usage of every attempt.
        """
        step = job["step"]
        prompt = build_discover_prompt(job, with_context=session_id is None, transcript=transcript)
        command = render_discover_command(self.discover_command, step, prompt, session_id)
        try:
            snap = await workspace_guard.snapshot(cwd)
        except workspace_guard.NotAGitRepository as exc:
            raise AgentFailed("Discover worktree is not a git repository") from exc
        stderr: list[str] = []
        parser = AgentOutputParser()
        parsers.append(parser)
        try:
            await self._run_agent(step, prompt, log, cwd=cwd, command=command, stderr=stderr, parser=parser)
        except AgentFailed as exc:
            texts = ["".join(stderr), (exc.parser.error_text or "") if exc.parser else ""]
            if session_id and any(SESSION_NOT_FOUND in text for text in texts):
                raise SessionNotFound(f"Session {session_id} not found", exc.parser) from exc
            raise
        finally:
            reverted = await workspace_guard.restore(cwd, snap)
            if reverted:
                await log("system", f"↺ Reverted changes of the discover agent: {', '.join(reverted)}\n")
        if denials := parser.permission_denials:
            await log("system", f"⛔ {format_denials(denials, cwd)}\n")
        return parser

    async def run_discover_job(self, job: dict[str, Any]) -> None:
        job_id, idea_id = job["job_id"], job["idea_id"]

        async def log(stream: str, chunk: str) -> None:
            await self.emit({"type": "LOG_STREAM", "job_id": job_id, "idea_id": idea_id, "stream": stream, "chunk": chunk})

        result: dict[str, Any] = {
            "type": "DISCOVER_FINISHED",
            "job_id": job_id,
            "idea_id": idea_id,
            "turn_id": job["turn_id"],
            "status": "failed",
            "output": "",
            "error": None,
            "session_id": None,
            "session_reset": False,
        }
        parsers: list[AgentOutputParser] = []
        try:
            # No slot: the turn reads its own worktree and never waits for a card or stage job (R4, FR-011).
            worktree = self._discover_worktree(job)
            await worktree.prepare(job["base_branch"], log)
            async with worktree.turn():
                session_id = job.get("session_id") or None
                try:
                    parser = await self._discover_attempt(job, worktree.path, session_id, log, parsers)
                except SessionNotFound:
                    # Resuming failed: redo the turn once from the transcript in a new session (R3).
                    await log("system", f"Session {session_id} not found; restarting the conversation from its history\n")
                    result["session_reset"] = True
                    parser = await self._discover_attempt(job, worktree.path, None, log, parsers, transcript=True)
            result.update(status="success", output=parser.output, session_id=parser.session_id)
        except asyncio.CancelledError:
            result.update(status="cancelled", error="Turn cancelled")
        except Exception as exc:  # noqa: BLE001 - any failure is reported to the control plane
            logger.exception("Discover job %s failed", job_id)
            if isinstance(exc, AgentFailed) and exc.parser is not None:
                result.update(output=exc.parser.output, session_id=exc.parser.session_id)
            await log("stderr", f"✖ {exc}\n")
            result.update(status="failed", error=str(exc))
        if (usage := functools.reduce(merge_usage, (p.usage for p in parsers), None)) is not None:
            result["usage"] = usage
        await self.emit(result)
