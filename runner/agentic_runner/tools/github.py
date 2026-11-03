import json
import shutil
from pathlib import Path
from typing import Any

from agentic_runner.tools.process import run_capture


class GitHubError(RuntimeError):
    pass


def _require_gh() -> None:
    if shutil.which("gh") is None:
        raise GitHubError("GitHub CLI (gh) is not installed; cannot manage the pull request")


async def _gh(repo: Path, *args: str) -> str:
    _require_gh()
    code, out = await run_capture(["gh", *args], repo)
    if code != 0:
        raise GitHubError(f"gh {' '.join(args[:2])} failed: {out}")
    return out


async def ensure_pull_request(
    repo: Path, branch: str, base: str, title: str, body: str, *, draft: bool = False
) -> str:
    """Returns the URL of the branch's open PR, pushing the branch and creating the PR if needed (uses `gh`).

    An existing PR of the branch is reused as is (draft or not); `draft` only applies to a new one.
    """
    _require_gh()
    code, out = await run_capture(["gh", "pr", "view", branch, "--json", "url", "--jq", ".url"], repo)
    if code == 0 and out:
        return out
    code, out = await run_capture(["git", "push", "--set-upstream", "origin", branch], repo)
    if code != 0:
        raise GitHubError(f"git push failed: {out}")
    command = ["gh", "pr", "create", "--base", base, "--head", branch, "--title", title, "--body", body or title]
    if draft:
        command.append("--draft")
    code, out = await run_capture(command, repo)
    if code != 0:
        raise GitHubError(f"gh pr create failed: {out}")
    return out.splitlines()[-1] if out else ""


async def edit_pull_request_body(repo: Path, branch: str, body: str) -> None:
    """Replaces the body of the branch's PR."""
    await _gh(repo, "pr", "edit", branch, "--body", body)


async def mark_ready(repo: Path, branch: str) -> None:
    """Takes the branch's PR out of draft (`gh pr ready`)."""
    await _gh(repo, "pr", "ready", branch)


async def pull_request_state(repo: Path, branch: str) -> dict[str, Any]:
    """`{"state": "open" | "closed" | "merged", "url", "merged_at"}` of the branch's PR."""
    out = await _gh(repo, "pr", "view", branch, "--json", "state,mergedAt,url")
    try:
        data = json.loads(out)
    except ValueError as exc:
        raise GitHubError(f"gh pr view returned an unexpected answer: {out[:200]}") from exc
    return {
        "state": str(data.get("state", "")).lower(),
        "url": data.get("url"),
        "merged_at": data.get("mergedAt") or None,
    }
