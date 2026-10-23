from pathlib import Path

from agentic_runner.tools.process import run_capture


class GitError(RuntimeError):
    pass


async def _git(repo: Path, *args: str) -> str:
    code, out = await run_capture(["git", *args], repo)
    if code != 0:
        raise GitError(f"git {' '.join(args)} failed: {out}")
    return out


async def is_repo(repo: Path) -> bool:
    code, _ = await run_capture(["git", "rev-parse", "--git-dir"], repo)
    return code == 0


async def checkout_branch(repo: Path, branch: str, base: str) -> str:
    """Checks out `branch`, creating it from `base` (preferring origin/<base>) when it doesn't exist."""
    await run_capture(["git", "fetch", "--quiet", "origin"], repo)  # best effort: repo may have no remote
    code, _ = await run_capture(["git", "rev-parse", "--verify", "--quiet", f"refs/heads/{branch}"], repo)
    if code == 0:
        await _git(repo, "checkout", branch)
        return f"Checked out existing branch {branch}"
    for start in (f"origin/{base}", base, "HEAD"):
        code, _ = await run_capture(["git", "rev-parse", "--verify", "--quiet", start], repo)
        if code == 0:
            await _git(repo, "checkout", "-b", branch, start)
            return f"Created branch {branch} from {start}"
    raise GitError(f"Could not create branch {branch}")


async def head_commit(repo: Path) -> str | None:
    code, out = await run_capture(["git", "rev-parse", "--short=12", "HEAD"], repo)
    return out if code == 0 else None


async def version(repo: Path) -> str | None:
    code, out = await run_capture(["git", "--version"], repo)
    return out.removeprefix("git version ").strip() if code == 0 else None
