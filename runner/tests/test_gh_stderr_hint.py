"""Issue #504: newer `gh` versions print a hint on stderr; the PR url read by the runner must be the url only, and a
PR already merged (e.g. by an agent) must still be reported as merged."""

import os
import subprocess
from pathlib import Path

import pytest

from agentic_runner.tools.github import GitHubError, _extract_pr_url, ensure_pull_request, merge_pull_request

PR_URL = "https://github.com/acme/demo/pull/503"
HINT = (
    "hint: if you need to wait for this pull request to be reviewed, merged, or closed before continuing, "
    "use this instead of polling:\n"
    f"    gh event listen --resource {PR_URL} --event ...\n"
)


@pytest.fixture
def hinting_gh(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A `gh` whose `pr view` writes the hint to stderr and the data to stdout, like the real one."""
    bin_dir = tmp_path / "hint-bin"
    bin_dir.mkdir()
    gh = bin_dir / "gh"
    gh.write_text(
        "#!/bin/sh\n"
        'if [ "$1 $2" = "pr view" ]; then\n'
        f"  printf '%s' '{HINT}' >&2\n"
        '  case "$*" in\n'
        f"    *state*) echo '{{\"state\":\"MERGED\",\"mergedAt\":\"2026-12-23T23:58:00Z\",\"url\":\"{PR_URL}\"}}' ;;\n"
        f"    *) echo '{PR_URL}' ;;\n"
        "  esac\n"
        "  exit 0\n"
        "fi\n"
        "exit 1\n"
    )
    gh.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}")


def _git(cwd: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


async def test_existing_pr_url_ignores_the_gh_hint_on_stderr(tmp_path: Path, hinting_gh: None) -> None:
    url = await ensure_pull_request(tmp_path, "feature/x", "main", "title", "body")

    assert url == PR_URL


async def test_pr_already_merged_without_new_commits_is_reported(tmp_path: Path, hinting_gh: None) -> None:
    origin, repo = tmp_path / "origin.git", tmp_path / "repo"
    _git(tmp_path, "init", "-q", "--bare", "-b", "main", str(origin))
    _git(tmp_path, "clone", "-q", str(origin), str(repo))
    _git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "init")
    _git(repo, "push", "-q", "origin", "HEAD:main")
    _git(repo, "switch", "-q", "-c", "feature/x")

    url = await merge_pull_request(repo, "feature/x", "main")

    assert url == PR_URL


@pytest.mark.parametrize(
    "stdout",
    [
        f"{PR_URL}foo\n",
        f"{PR_URL}/files\n",
        f"{PR_URL}?diff=split\n",
        f"{PR_URL}\nhttps://github.com/acme/demo/pull/504\n",
        "not-a-url\n",
        "",
    ],
)
def test_extract_pr_url_rejects_ambiguous_or_malformed_stdout(stdout: str) -> None:
    with pytest.raises(GitHubError, match="did not return a GitHub PR URL"):
        _extract_pr_url(stdout, "gh pr view")
