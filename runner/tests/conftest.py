import subprocess
from pathlib import Path
from typing import Any

import pytest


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


def card_job(agents: list[dict[str, Any]], **extra: Any) -> dict[str, Any]:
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
        "agents": agents,
        "actions": [],
        **extra,
    }
