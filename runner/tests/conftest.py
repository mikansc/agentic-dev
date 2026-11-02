import subprocess
from pathlib import Path
from typing import Any

import pytest


@pytest.fixture(autouse=True)
def default_data_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Job worktrees of an Executor built without `data_dir` go to the test's tmp dir, not ~/.agentic-runner."""
    path = tmp_path / "default-data"
    monkeypatch.setattr("agentic_runner.executor.DEFAULT_DATA_DIR", path)
    return path


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    path = tmp_path / "repo"
    path.mkdir()
    for cmd in (
        ["git", "init", "-q", "-b", "main"],
        ["git", "config", "user.email", "t@example.com"],
        ["git", "config", "user.name", "Test"],
        ["git", "commit", "-q", "--allow-empty", "-m", "init"],
    ):
        subprocess.run(cmd, cwd=path, check=True)
    return path


class Recorder:
    def __init__(self) -> None:
        self.messages: list[dict[str, Any]] = []

    async def __call__(self, message: dict[str, Any]) -> None:
        self.messages.append(message)

    def of(self, kind: str) -> list[dict[str, Any]]:
        return [m for m in self.messages if m["type"] == kind]

    def output(self) -> str:
        return "".join(m["chunk"] for m in self.of("LOG_STREAM"))


def steps(*specs: dict[str, Any]) -> list[dict[str, Any]]:
    """Dispatch steps from partial agent specs (read-only and unchained unless stated)."""
    return [
        {"agent_id": f"agent-{i}", "version": 1, "skills": [], "can_write": False, "chain_previous": False, **spec,
         "step_index": i}
        for i, spec in enumerate(specs)
    ]


def card_job(step_specs: list[dict[str, Any]], **extra: Any) -> dict[str, Any]:
    return {
        "type": "JOB_DISPATCH",
        "task_id": "task-1",
        "job_id": "job-1",
        "delivery_id": "d-1",
        "column": "doing",
        "branch_name": "feature/abc-setup",
        "base_branch": "main",
        "title": "Setup",
        "description": "Do it",
        "steps": steps(*step_specs),
        "actions": [],
        **extra,
    }


def stage_job(step_specs: list[dict[str, Any]], **extra: Any) -> dict[str, Any]:
    return {
        "type": "STAGE_DISPATCH",
        "job_id": "s-1",
        "delivery_id": "d-1",
        "phase": "discovery",
        "base_branch": "main",
        "title": "Auth",
        "objective": "Login",
        "context": {},
        "steps": steps(*step_specs),
        **extra,
    }


def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True).stdout
