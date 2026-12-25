import json
import shutil
from pathlib import Path
from typing import Any

from agentic_runner.tools.process import run_capture


class GitHubError(RuntimeError):
    pass


class MergeConflictError(GitHubError):
    """The PR cannot be merged (conflict with its base or not mergeable): the card goes back to its agents."""


# `gh repo view --json` fields and the matching `gh pr merge` flag, in order of preference (research R9).
MERGE_METHODS = (("mergeCommitAllowed", "--merge"), ("squashMergeAllowed", "--squash"), ("rebaseMergeAllowed", "--rebase"))
_CONFLICT_HINTS = ("not mergeable", "conflict", "cannot be cleanly created")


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


async def pull_request_url(repo: Path, branch: str) -> str | None:
    """URL of the branch's PR, read only (`gh pr view`); None when the branch has none or `gh` cannot tell."""
    if shutil.which("gh") is None:
        return None
    code, out = await run_capture(["gh", "pr", "view", branch, "--json", "url"], repo)
    if code != 0:
        return None
    try:
        url = json.loads(out).get("url")
    except (ValueError, AttributeError):
        return None
    return url if isinstance(url, str) and url.startswith(("http://", "https://")) else None


async def edit_pull_request_body(repo: Path, branch: str, body: str) -> None:
    """Updates the body of the branch's PR via `gh pr edit`."""
    await _gh(repo, "pr", "edit", branch, "--body", body)


async def merge_pull_request(repo: Path, branch: str, base: str, title: str = "", body: str = "") -> str | None:
    """Merges the branch into `base` through its PR (feature 029, R9); returns the PR url.

    A branch without commits beyond `origin/<base>` has nothing to merge: None, and no PR is created.
    The method is the first one the repository allows (merge commit, squash, rebase). A PR that cannot be
    merged raises MergeConflictError.
    """
    _require_gh()
    await run_capture(["git", "fetch", "--quiet", "origin", base], repo)
    code, out = await run_capture(["git", "rev-list", "--count", f"origin/{base}..HEAD"], repo)
    if code == 0 and out.strip() == "0":
        return None
    url = await ensure_pull_request(repo, branch, base, title or branch, body)
    out = await _gh(repo, "repo", "view", "--json", ",".join(field for field, _ in MERGE_METHODS))
    try:
        allowed = json.loads(out)
    except ValueError as exc:
        raise GitHubError(f"gh repo view returned an unexpected answer: {out[:200]}") from exc
    flag = next((flag for field, flag in MERGE_METHODS if allowed.get(field)), None)
    if flag is None:
        raise GitHubError("The repository allows no merge method")
    code, out = await run_capture(["gh", "pr", "merge", branch, flag], repo)
    if code != 0:
        if any(hint in out.lower() for hint in _CONFLICT_HINTS):
            raise MergeConflictError(f"Pull request {url} cannot be merged into {base}: {out}")
        raise GitHubError(f"gh pr merge failed: {out}")
    return url
