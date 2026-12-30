import base64
import json
import os
import subprocess
import sys
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest


@pytest.fixture(autouse=True)
def default_data_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Job worktrees of an Executor built without `data_dir` go to the test's tmp dir, not ~/.agentic-runner."""
    path = tmp_path / "default-data"
    monkeypatch.setattr("agentic_runner.executor.DEFAULT_DATA_DIR", path)
    return path


@pytest.fixture(autouse=True)
def isolated_personal_codex_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The operator's own Codex home (`$CODEX_HOME`) is an empty folder of the test, never the real `~/.codex`."""
    path = tmp_path / "personal-codex"
    monkeypatch.setenv("CODEX_HOME", str(path))
    return path


@pytest.fixture(autouse=True)
def isolated_personal_claude_config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The operator's own Claude Code configuration (`$CLAUDE_CONFIG_DIR/.claude.json`) is an empty folder of the
    test, never the real `~/.claude.json`: its MCP token must not reach a test run."""
    path = tmp_path / "personal-claude"
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(path))
    return path


class _SilentSleepInhibitor:
    """A no-op inhibitor: tests must never spawn `caffeinate`/`systemd-inhibit` nor log unsupported-platform warnings."""

    def acquire(self) -> None:
        pass

    def release(self) -> None:
        pass


@pytest.fixture(autouse=True)
def no_sleep_inhibitor(monkeypatch: pytest.MonkeyPatch) -> None:
    """Executors built without an explicit `sleep_inhibitor` get the no-op, not the real platform strategy."""
    monkeypatch.setattr("agentic_runner.executor.create_sleep_inhibitor", lambda: _SilentSleepInhibitor())


# The project of the test jobs: its clone is `repo`, at `<root>/repo` with the root being `tmp_path` (D10).
# Project ids are UUIDs (v11): the runner canonicalizes them before any comparison or path.
PROJECT_ID = "d3f4e5a6-7b8c-4d9e-a0b1-c2d3e4f5a6b7"
OTHER_PROJECT_ID = "9b2c3d4e-5f60-4718-8a9b-0c1d2e3f4a5b"
REPO_URL = "https://github.com/acme/repo"
REMOTE = "remote.git"

# Credential-shaped fakes for the redaction tests (#474). They are assembled at runtime so no literal with the shape
# of a real credential sits in the repo (secret scanners flag those); each value equals the literal it replaced.
FAKE_JWT_HEADER = base64.urlsafe_b64encode(b'{"alg":"HS256"}').decode().rstrip("=")
FAKE_JWT = f"{FAKE_JWT_HEADER}.payload.sig"
ANTHROPIC_PREFIX = "sk-" + "ant-"
FAKE_ANTHROPIC_KEY_PREFIX = ANTHROPIC_PREFIX + "api03-"
FAKE_ANTHROPIC_KEY_SUFFIX = "1234567890abcdef1234567890"
FAKE_ANTHROPIC_KEY = FAKE_ANTHROPIC_KEY_PREFIX + FAKE_ANTHROPIC_KEY_SUFFIX
OPENAI_PROJECT_KEY_PREFIX = "sk-" + "proj-"
GOOGLE_KEY_PREFIX = "AI" + "za"
FAKE_GOOGLE_KEY = GOOGLE_KEY_PREFIX + "SyD1234567890abcdefghijklmnopqrstuv"
GITHUB_TOKEN_PREFIX = "gh" + "p_"
FAKE_GITHUB_TOKEN = GITHUB_TOKEN_PREFIX + "0123456789abcdefghijklmnopqrstuvwx"
AWS_KEY_PREFIX = "AK" + "IA"
FAKE_AWS_KEY = AWS_KEY_PREFIX + "ABCDEFGHIJKLMNOP"
SLACK_BOT_TOKEN_PREFIX = "xo" + "xb-"
FAKE_BASIC_AUTH = base64.b64encode(b"user:pass").decode()
FAKE_URL_USER = "user"
FAKE_URL_PASSWORD = "s3cr3t"
FAKE_URL_CREDENTIALS = f"{FAKE_URL_USER}:{FAKE_URL_PASSWORD}"


def credential_url(password: str, rest: str, *, scheme: str = "https", user: str = FAKE_URL_USER) -> str:
    """A URL carrying `user` and `password` as inline credentials before `rest` (host and path).

    Built at runtime so no URL with inline credentials sits in the repo."""
    return f"{scheme}://{user}:{password}" + "@" + rest


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """The project's clone: `origin` is REPO_URL, which git fetches from and pushes to `tmp_path/remote.git`
    (missing until a test creates it), so nothing reaches GitHub."""
    path = tmp_path / "repo"
    path.mkdir()
    for cmd in (
        ["git", "init", "-q", "-b", "main"],
        ["git", "config", "user.email", "t@example.com"],
        ["git", "config", "user.name", "Test"],
        ["git", "commit", "-q", "--allow-empty", "-m", "init"],
        ["git", "remote", "add", "origin", f"{REPO_URL}.git"],
        ["git", "config", f"url.{tmp_path / REMOTE}.insteadOf", f"{REPO_URL}.git"],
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
        {"agent_id": f"agent-{i}", "version": 1, "skills": [], "can_write": False, **spec,
         "step_index": i}
        for i, spec in enumerate(specs)
    ]


def card_job(step_specs: list[dict[str, Any]], **extra: Any) -> dict[str, Any]:
    """A card dispatch. `produce_handoff=True` marks the last step as one that delivers a handoff, as the backend
    does for a producing column (epic 04edd5a0, D13)."""
    produce = extra.pop("produce_handoff", False)
    specs = [dict(spec) for spec in step_specs]
    if produce and specs:
        specs[-1] = {**specs[-1], "produces": True}
    return {
        "type": "JOB_DISPATCH",
        "task_id": "task-1",
        "job_id": "job-1",
        "epic_id": "e-1",
        "column": "doing",
        "branch_name": "feature/abc-setup",
        "base_branch": "main",
        "title": "Setup",
        "description": "Do it",
        "steps": steps(*specs),
        "actions": [],
        "project_id": PROJECT_ID,
        "repo_url": REPO_URL,
        **extra,
    }


def epic_job(action: str = "prepare", **extra: Any) -> dict[str, Any]:
    return {
        "type": "EPIC_DISPATCH",
        "job_id": "e-job-1",
        "epic_id": "e-1",
        "action": action,
        "base_branch": "main",
        "feature_branch": "epic/e-1-auth",
        "project_id": PROJECT_ID,
        "repo_url": REPO_URL,
        **extra,
    }


def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True).stdout


class FakeGh:
    """The `gh` on PATH during a test (tests/fixtures/fake_gh.py): configure its state, read its calls."""

    def __init__(self, state_path: Path) -> None:
        self.state_path = state_path
        self.write({"prs": {}, "calls": []})

    def read(self) -> dict[str, Any]:
        data: dict[str, Any] = json.loads(self.state_path.read_text())
        return data

    def write(self, state: dict[str, Any]) -> None:
        self.state_path.write_text(json.dumps(state))

    def update(self, **changes: Any) -> None:
        self.write({**self.read(), **changes})

    @property
    def calls(self) -> list[list[str]]:
        return list(self.read()["calls"])

    @property
    def prs(self) -> dict[str, dict[str, Any]]:
        return dict(self.read()["prs"])

    @property
    def comments(self) -> dict[str, dict[str, Any]]:
        return dict(self.read().get("comments", {}))

    @property
    def api_calls(self) -> list[list[str]]:
        return [call for call in self.calls if call[0] == "api"]


@pytest.fixture
def fake_gh(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> FakeGh:
    bin_dir = tmp_path / "fake-bin"
    bin_dir.mkdir()
    script = Path(__file__).parent / "fixtures" / "fake_gh.py"
    gh = bin_dir / "gh"
    gh.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{script}" "$@"\n')
    gh.chmod(0o755)
    fake = FakeGh(tmp_path / "fake-gh.json")
    monkeypatch.setenv("FAKE_GH_STATE", str(fake.state_path))
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}")
    return fake


class FakeBackend:
    """A local HTTP server answering GET /api/v1/runner/whoami with a configurable status and body."""

    def __init__(self) -> None:
        self.status = 200
        self.body: object = {"github_login": "alice", "token_name": "laptop", "token_prefix": "agd_pat_abc123"}
        self.requests: list[tuple[str, str | None]] = []
        backend = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                backend.requests.append((self.path, self.headers.get("Authorization")))
                payload = json.dumps(backend.body).encode()
                self.send_response(backend.status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def log_message(self, format: str, *args: object) -> None:
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def refuse(self, status: int, code: str) -> None:
        self.status, self.body = status, {"detail": "refused", "code": code}

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def backend() -> Iterator[FakeBackend]:
    fake = FakeBackend()
    yield fake
    fake.close()


@pytest.fixture
def step_contexts() -> dict[int, str]:
    """The context the (fake) cloud answers with for each step index of a card job; a step without one gets none."""
    return {}


@pytest.fixture(autouse=True)
def answer_step_contexts(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch, step_contexts: dict[int, str]
) -> None:
    """Card jobs wait for the cloud's STEP_CONTEXT between steps (protocol 23). Tests that do not exercise the wait are
    answered at once with `step_contexts`; those that ask for the `real_step_context` fixture get the real wait."""
    if "real_step_context" in request.fixturenames:
        return

    async def answer(self: Any, job_id: str, next_step: dict[str, Any]) -> tuple[str | None, list[dict[str, Any]]]:
        return step_contexts.get(next_step["step_index"]), []

    monkeypatch.setattr("agentic_runner.executor.Executor._wait_step_context", answer)


@pytest.fixture
def real_step_context() -> None:
    """Marks a test that exercises the real wait for STEP_CONTEXT (see `answer_step_contexts`)."""
