import shutil
from pathlib import Path

from agentic_runner.tools.process import run_capture


class GitHubError(RuntimeError):
    pass


async def ensure_pull_request(repo: Path, branch: str, base: str, title: str, body: str) -> str:
    """Returns the URL of the branch's open PR, pushing the branch and creating the PR if needed (uses `gh`)."""
    if shutil.which("gh") is None:
        raise GitHubError("GitHub CLI (gh) is not installed; cannot create the pull request")
    code, out = await run_capture(["gh", "pr", "view", branch, "--json", "url", "--jq", ".url"], repo)
    if code == 0 and out:
        return out
    code, out = await run_capture(["git", "push", "--set-upstream", "origin", branch], repo)
    if code != 0:
        raise GitHubError(f"git push failed: {out}")
    code, out = await run_capture(
        ["gh", "pr", "create", "--base", base, "--head", branch, "--title", title, "--body", body or title], repo
    )
    if code != 0:
        raise GitHubError(f"gh pr create failed: {out}")
    return out.splitlines()[-1] if out else ""
