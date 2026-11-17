"""Clone by the project settings (protocol v9, epic 3a00a718, D6, D7, RF-13, RF-22, RNF-08)."""

import asyncio
import os
import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from agentic_runner.cloner import (
    AUTH_PERMISSION,
    DESTINATION_CONFLICT,
    NETWORK,
    NO_SPACE,
    OTHER,
    REPO_NOT_FOUND,
    TEMP_PREFIX,
    Cloner,
    ProgressThrottle,
    classify_failure,
    parse_progress,
)
from tests.conftest import Recorder, git
from tests.test_repos import make_clone

DEMO_URL = "https://github.com/acme/demo"


@pytest.fixture
def source(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A repository git fetches from when asked for DEMO_URL, so nothing reaches GitHub."""
    path = tmp_path / "source"
    path.mkdir()
    for cmd in (
        ["git", "init", "-q", "-b", "main"],
        ["git", "config", "user.email", "t@example.com"],
        ["git", "config", "user.name", "Test"],
    ):
        subprocess.run(cmd, cwd=path, check=True)
    (path / "README.md").write_text("demo\n")
    git(path, "add", "README.md")
    git(path, "commit", "-q", "-m", "init")
    monkeypatch.setenv("GIT_CONFIG_COUNT", "1")
    monkeypatch.setenv("GIT_CONFIG_KEY_0", f"url.file://{path}.insteadOf")
    monkeypatch.setenv("GIT_CONFIG_VALUE_0", DEMO_URL)
    return path


@pytest.fixture
def root(tmp_path: Path) -> Path:
    return tmp_path / "code"


def request(request_id: str = "req-1", url: str = DEMO_URL) -> dict[str, Any]:
    return {"type": "CLONE_REQUEST", "request_id": request_id, "project_id": "proj-1", "repo_url": url, "attempt": 1}


async def run(cloner: Cloner, *messages: dict[str, Any]) -> None:
    tasks = [task for message in messages if (task := cloner.submit(message)) is not None]
    await asyncio.gather(*tasks)


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        ("Receiving objects:  45% (450/1000), 1.20 MiB | 2.00 MiB/s", ("Receiving objects", 45)),
        ("remote: Counting objects: 100% (10/10), done.", ("Counting objects", 100)),
        ("Resolving deltas:   7% (1/14)", ("Resolving deltas", 7)),
        ("Cloning into '/code/demo'...", None),
        ("fatal: repository not found", None),
    ],
)
def test_parse_progress(line: str, expected: tuple[str, int] | None) -> None:
    assert parse_progress(line) == expected


def test_progress_throttle_lets_one_update_per_interval() -> None:
    now = [0.0]
    throttle = ProgressThrottle(1.0, clock=lambda: now[0])
    assert throttle.ready()
    now[0] = 0.5
    assert not throttle.ready()
    now[0] = 1.0
    assert throttle.ready()


@pytest.mark.parametrize(
    ("output", "category"),
    [
        ("git@github.com: Permission denied (publickey).\nfatal: Could not read from remote repository.", AUTH_PERMISSION),
        ("fatal: could not read Username for 'https://github.com': terminal prompts disabled", AUTH_PERMISSION),
        ("remote: Invalid username or password.\nfatal: Authentication failed for 'https://github.com/acme/demo/'",
         AUTH_PERMISSION),
        ("remote: Permission to acme/demo.git denied to someone.", AUTH_PERMISSION),
        ("fatal: unable to access 'https://github.com/acme/demo/': The requested URL returned error: 403", AUTH_PERMISSION),
        ("remote: Repository not found.\nfatal: repository 'https://github.com/acme/demo/' not found", REPO_NOT_FOUND),
        ("fatal: '/tmp/missing.git' does not appear to be a git repository", REPO_NOT_FOUND),
        ("fatal: unable to access 'https://github.com/acme/demo/': Could not resolve host: github.com", NETWORK),
        ("fatal: unable to access 'https://github.com/acme/demo/': Failed to connect to github.com port 443", NETWORK),
        ("ssh: connect to host github.com port 22: Connection timed out", NETWORK),
        ("error: RPC failed; curl 56 Recv failure: Connection reset by peer\nfatal: early EOF", NETWORK),
        ("fatal: write error: No space left on device\nfatal: the remote end hung up unexpectedly", NO_SPACE),
        ("[Errno 28] No space left on device: '/code/demo'", NO_SPACE),
        ("fatal: something nobody expected", OTHER),
        ("", OTHER),
    ],
)
def test_classify_failure(output: str, category: str) -> None:
    failure = classify_failure(128, output)
    assert failure.category == category
    assert failure.retryable is (category == NETWORK)
    # The relevant output of git goes with the classification (RF-18).
    assert (output.strip() or "sem saída") in failure.message
    assert "código 128" in failure.message


def test_classify_failure_guides_the_user() -> None:
    auth = classify_failure(128, "git@github.com: Permission denied (publickey).").message
    assert auth.startswith("Autenticação ou permissão.") and "gh auth login" in auth and "chave SSH" in auth
    assert "Libere espaço em disco" in classify_failure(128, "No space left on device").message
    assert classify_failure(128, "fatal: weird").message.startswith("Outro.")
    assert classify_failure(None, "[Errno 13] Permission denied").message.startswith("Outro.")


async def test_clones_into_root_through_a_temporary_folder(source: Path, root: Path) -> None:
    sent = Recorder()
    cloned: list[tuple[str, Path]] = []

    async def on_cloned(project_id: str, path: Path) -> None:
        # RUNNER_REPOS goes out here, before the result (RF-15).
        assert not sent.of("CLONE_RESULT")
        cloned.append((project_id, path))

    await run(Cloner(root, sent, on_cloned), request())
    [result] = sent.of("CLONE_RESULT")
    assert (result["status"], result["cloned"], result["path"]) == ("success", True, str(root / "demo"))
    assert (root / "demo" / "README.md").read_text() == "demo\n"
    assert git(root / "demo", "config", "--get", "remote.origin.url").strip() == DEMO_URL
    assert cloned == [("proj-1", root / "demo")]
    assert not [p for p in root.iterdir() if p.name.startswith(TEMP_PREFIX)]
    for progress in sent.of("CLONE_PROGRESS"):
        assert progress["request_id"] == "req-1" and 0 <= progress["percent"] <= 100


async def test_same_origin_ends_with_success_without_cloning(root: Path) -> None:
    # No `source`: a real clone would fail, so success proves none ran.
    make_clone(root, "demo", "git@github.com:acme/demo.git")
    sent = Recorder()
    await run(Cloner(root, sent), request())
    [result] = sent.of("CLONE_RESULT")
    assert (result["status"], result["cloned"]) == ("success", False)
    assert not sent.of("CLONE_PROGRESS")


async def test_other_origin_fails_without_touching_the_folder(root: Path) -> None:
    folder = make_clone(root, "demo", "https://github.com/someone/else.git")
    (folder / "work.txt").write_text("keep me")
    sent = Recorder()
    await run(Cloner(root, sent), request())
    [result] = sent.of("CLONE_RESULT")
    assert (result["status"], result["category"]) == ("failed", DESTINATION_CONFLICT)
    assert str(folder) in result["message"] and "https://github.com/someone/else.git" in result["message"]
    assert "Renomeie ou mova" in result["message"]
    assert (folder / "work.txt").read_text() == "keep me"
    assert git(folder, "config", "--get", "remote.origin.url").strip() == "https://github.com/someone/else.git"


async def test_non_empty_folder_that_is_not_a_clone_fails_untouched(root: Path) -> None:
    folder = root / "demo"
    folder.mkdir(parents=True)
    (folder / "notes.txt").write_text("mine")
    sent = Recorder()
    await run(Cloner(root, sent), request())
    [result] = sent.of("CLONE_RESULT")
    assert (result["status"], result["category"]) == ("failed", DESTINATION_CONFLICT)
    assert str(folder) in result["message"] and "Renomeie ou mova" in result["message"]
    assert [p.name for p in folder.iterdir()] == ["notes.txt"]


async def test_empty_folder_takes_the_clone(source: Path, root: Path) -> None:
    (root / "demo").mkdir(parents=True)
    sent = Recorder()
    await run(Cloner(root, sent), request())
    assert sent.of("CLONE_RESULT")[0]["status"] == "success"
    assert (root / "demo" / "README.md").exists()


async def test_two_requests_for_the_same_folder_clone_once(source: Path, root: Path) -> None:
    sent = Recorder()
    await run(Cloner(root, sent), request("req-1"), request("req-2"))
    results = {r["request_id"]: r for r in sent.of("CLONE_RESULT")}
    assert {r["status"] for r in results.values()} == {"success"}
    assert sorted(r["cloned"] for r in results.values()) == [False, True]


async def test_a_running_request_id_is_ignored(source: Path, root: Path) -> None:
    sent = Recorder()
    cloner = Cloner(root, sent)
    first = cloner.submit(request())
    assert first is not None and cloner.submit(request()) is None
    await first
    assert len(sent.of("CLONE_RESULT")) == 1


async def test_git_failure_reports_and_removes_the_temporary_folder(
    root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Nothing answers for this URL: no credential prompt, the clone fails.
    monkeypatch.setenv("GIT_CONFIG_COUNT", "1")
    monkeypatch.setenv("GIT_CONFIG_KEY_0", f"url.file://{tmp_path / 'missing.git'}.insteadOf")
    monkeypatch.setenv("GIT_CONFIG_VALUE_0", DEMO_URL)
    sent = Recorder()
    await run(Cloner(root, sent), request())
    [result] = sent.of("CLONE_RESULT")
    assert (result["status"], result["category"]) == ("failed", REPO_NOT_FOUND)
    assert result["message"].startswith("Repositório inexistente.")
    assert "missing.git" in result["message"]
    assert not (root / "demo").exists()
    assert not [p for p in root.iterdir() if p.name.startswith(TEMP_PREFIX)]


async def test_invalid_url_fails(root: Path) -> None:
    sent = Recorder()
    await run(Cloner(root, sent), request(url="not a url"))
    [result] = sent.of("CLONE_RESULT")
    assert (result["status"], result["category"]) == ("failed", OTHER)


async def test_shutdown_cancels_and_cleans_up(root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # A `git` that never ends: the clone is still running when the runner stops.
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    fake = bin_dir / "git"
    fake.write_text('#!/bin/sh\nmkdir -p "$6"\nsleep 30\n')
    fake.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}:{__import__('os').environ['PATH']}")
    sent = Recorder()
    cloner = Cloner(root, sent)
    task = cloner.submit(request())
    assert task is not None
    for _ in range(100):
        if root.is_dir() and any(p.name.startswith(TEMP_PREFIX) for p in root.iterdir()):
            break
        await asyncio.sleep(0.05)
    await cloner.shutdown()
    assert task.cancelled() and cloner.active == []
    assert not [p for p in root.iterdir() if p.name.startswith(TEMP_PREFIX)]
    assert not sent.of("CLONE_RESULT")


@pytest.fixture
def fake_git(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Callable[[str], Path]:
    """Puts a `git` first on PATH whose `git clone` runs `body` (the destination is `$5`); every other git command
    and `real_clone` in `body` go to the real git. `calls` counts the clone attempts."""
    real = shutil.which("git")
    assert real is not None
    bin_dir = tmp_path / "fake-bin"
    bin_dir.mkdir()
    calls = tmp_path / "clone-calls"

    def install(body: str) -> Path:
        script = bin_dir / "git"
        script.write_text(
            "#!/bin/sh\n"
            f'if [ "$1" != clone ]; then exec "{real}" "$@"; fi\n'
            f'echo x >> "{calls}"\n'
            f'N=$(wc -l < "{calls}" | tr -d " ")\n'
            f'real_clone() {{ exec "{real}" "$@"; }}\n'
            f"{body}\n"
        )
        script.chmod(0o755)
        monkeypatch.setenv("PATH", f"{bin_dir}:{os.environ['PATH']}")
        return calls

    return install


def attempts(calls: Path) -> int:
    return len(calls.read_text().splitlines()) if calls.exists() else 0


def leftovers(root: Path) -> list[str]:
    return [p.name for p in root.iterdir() if p.name.startswith(TEMP_PREFIX)] if root.is_dir() else []


PARTIAL = 'mkdir -p "$5" && echo partial > "$5/partial"'


async def test_auth_failure_fails_without_a_new_attempt(root: Path, fake_git: Callable[[str], Path]) -> None:
    calls = fake_git(f'{PARTIAL}\necho "git@github.com: Permission denied (publickey)." >&2\nexit 128')
    sent = Recorder()
    await run(Cloner(root, sent, retry_delay=0), request())
    [result] = sent.of("CLONE_RESULT")
    assert (result["status"], result["category"]) == ("failed", AUTH_PERMISSION)
    assert "gh auth login" in result["message"] and "chave SSH" in result["message"]
    assert "Permission denied (publickey)" in result["message"]
    assert attempts(calls) == 1
    assert leftovers(root) == [] and not (root / "demo").exists()


async def test_network_failure_then_success_ends_ready(source: Path, root: Path, fake_git: Callable[[str], Path]) -> None:
    calls = fake_git(
        'if [ "$N" = 1 ]; then\n'
        f"  {PARTIAL}\n"
        "  echo \"fatal: unable to access 'https://github.com/acme/demo/': Could not resolve host: github.com\" >&2\n"
        "  exit 128\n"
        "fi\n"
        'real_clone "$@"'
    )
    sent = Recorder()
    await run(Cloner(root, sent, retry_delay=0), request())
    [result] = sent.of("CLONE_RESULT")
    assert (result["status"], result["cloned"]) == ("success", True)
    assert attempts(calls) == 2
    assert (root / "demo" / "README.md").exists() and not (root / "demo" / "partial").exists()
    assert leftovers(root) == []


async def test_repeated_network_failure_is_a_network_error(root: Path, fake_git: Callable[[str], Path]) -> None:
    calls = fake_git(f'{PARTIAL}\necho "ssh: connect to host github.com port 22: Connection timed out" >&2\nexit 128')
    sent = Recorder()
    await run(Cloner(root, sent, retry_delay=0), request())
    [result] = sent.of("CLONE_RESULT")
    assert (result["status"], result["category"]) == ("failed", NETWORK)
    assert attempts(calls) == 2
    assert leftovers(root) == [] and not (root / "demo").exists()


@pytest.mark.parametrize(
    ("stderr", "category"),
    [
        ("fatal: write error: No space left on device", NO_SPACE),
        ("remote: Repository not found.", REPO_NOT_FOUND),
        ("fatal: something nobody expected", OTHER),
    ],
)
async def test_other_failures_are_classified_once_and_cleaned(
    root: Path, fake_git: Callable[[str], Path], stderr: str, category: str
) -> None:
    calls = fake_git(f'{PARTIAL}\necho "{stderr}" >&2\nexit 128')
    sent = Recorder()
    await run(Cloner(root, sent, retry_delay=0), request())
    [result] = sent.of("CLONE_RESULT")
    assert (result["status"], result["category"]) == ("failed", category)
    assert stderr in result["message"]
    assert attempts(calls) == 1
    assert leftovers(root) == []


async def test_failure_keeps_the_empty_destination_the_user_had(root: Path, fake_git: Callable[[str], Path]) -> None:
    (root / "demo").mkdir(parents=True)
    fake_git(f'{PARTIAL}\necho "fatal: weird" >&2\nexit 128')
    sent = Recorder()
    await run(Cloner(root, sent, retry_delay=0), request())
    assert sent.of("CLONE_RESULT")[0]["category"] == OTHER
    assert (root / "demo").is_dir() and leftovers(root) == []


async def test_failed_rename_gives_back_the_empty_destination(
    source: Path, root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (root / "demo").mkdir(parents=True)

    def full_disk(src: Any, dst: Any) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr("agentic_runner.cloner.os.rename", full_disk)
    sent = Recorder()
    await run(Cloner(root, sent, retry_delay=0), request())
    [result] = sent.of("CLONE_RESULT")
    assert (result["status"], result["category"]) == ("failed", NO_SPACE)
    assert (root / "demo").is_dir() and not any((root / "demo").iterdir())
    assert leftovers(root) == []


async def test_a_temporary_folder_it_did_not_create_is_never_removed(root: Path, fake_git: Callable[[str], Path]) -> None:
    calls = fake_git("exit 0")
    temp = root / f"{TEMP_PREFIX}demo-req-1"
    temp.mkdir(parents=True)
    (temp / "someone-else.txt").write_text("keep me")
    sent = Recorder()
    await run(Cloner(root, sent, retry_delay=0), request())
    [result] = sent.of("CLONE_RESULT")
    assert (result["status"], result["category"]) == ("failed", DESTINATION_CONFLICT)
    assert (temp / "someone-else.txt").read_text() == "keep me"
    assert attempts(calls) == 0
