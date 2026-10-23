"""Runs dispatched jobs locally and reports progress through `emit` (sent over the WebSocket).

- JOB_DISPATCH  -> checkout branch, column actions, then the column's agents in order.
- STAGE_DISPATCH -> the phase's agents in order; the last agent's stdout is the phase artifact.

An agent only starts if the previous one succeeded. Card jobs are serialized because they
share one working tree.
"""

import asyncio
import contextlib
import logging
import shlex
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from agentic_runner.tools import git, github
from agentic_runner.tools.process import run_streaming

logger = logging.getLogger(__name__)

Emit = Callable[[dict[str, Any]], Awaitable[None]]

DEFAULT_AGENT_COMMAND = "claude --print {prompt}"


class AgentFailed(Exception):
    pass


def build_card_prompt(job: dict[str, Any], agent: dict[str, Any]) -> str:
    parts = [
        agent.get("prompt") or f"You are {agent['name']}.",
        f"## Task: {job['title']}",
        job.get("description") or "",
        f"Work on git branch `{job['branch_name']}` (Kanban column: {job['column']}).",
    ]
    if agent.get("skills"):
        parts.append("Allowed skills: " + ", ".join(agent["skills"]))
    return "\n\n".join(p for p in parts if p)


def build_stage_prompt(job: dict[str, Any], agent: dict[str, Any], previous_output: str) -> str:
    parts = [
        agent.get("prompt") or f"You are {agent['name']}.",
        f"## Delivery: {job['title']}\nObjective: {job.get('objective', '')}",
        f"## Current phase: {job['phase']}",
    ]
    for phase, content in (job.get("context") or {}).items():
        parts.append(f"## Approved artifact — {phase}\n{content}")
    if previous_output:
        parts.append(f"## Output of the previous agent\n{previous_output}")
    if job["phase"] == "task_breakdown":
        parts.append("Answer with a Markdown checklist: one `- [ ] <task title>` per task, details indented below.")
    return "\n\n".join(parts)


def render_command(template: str, agent: dict[str, Any], prompt: str) -> str:
    if agent.get("command"):
        return str(agent["command"])
    return template.format(
        prompt=shlex.quote(prompt),
        model=shlex.quote(agent.get("model") or ""),
        name=shlex.quote(agent["name"]),
    )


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

    # ---------- helpers ----------

    async def _run_agent(
        self, command: str, agent: dict[str, Any], prompt: str, log: Callable[[str, str], Awaitable[None]],
        capture: list[str] | None = None,
    ) -> None:
        env = {
            "AGENTIC_AGENT_NAME": agent["name"],
            "AGENTIC_AGENT_MODEL": agent.get("model") or "",
            "AGENTIC_SKILLS": ",".join(agent.get("skills") or []),
            "AGENTIC_PROMPT": prompt,
        }
        await log("system", f"▶ Agent '{agent['name']}' started\n")
        code = await run_streaming(command, self.repo_path, log, env=env, capture_stdout=capture)
        if code != 0:
            raise AgentFailed(f"Agent '{agent['name']}' exited with code {code}")
        await log("system", f"✔ Agent '{agent['name']}' finished\n")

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
                for agent in job["agents"]:
                    prompt = build_card_prompt(job, agent)
                    await self._run_agent(render_command(self.agent_command, agent, prompt), agent, prompt, log)
                result.update(
                    status="success",
                    commit_hash=await git.head_commit(self.repo_path),
                    summary=f"{len(job['agents'])} agent(s) completed in column {job['column']}",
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
        output = ""
        try:
            for agent in job["agents"]:
                prompt = build_stage_prompt(job, agent, output)
                captured: list[str] = []
                await self._run_agent(render_command(self.agent_command, agent, prompt), agent, prompt, log, captured)
                output = "".join(captured).strip()
            result.update(status="success", output=output)
        except asyncio.CancelledError:
            result.update(status="cancelled")
        except Exception as exc:  # noqa: BLE001
            logger.exception("Stage job %s failed", job_id)
            await log("stderr", f"✖ {exc}\n")
            result.update(status="failed", error=str(exc))
        await self.emit(result)
