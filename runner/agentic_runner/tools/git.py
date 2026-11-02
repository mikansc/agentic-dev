import re
from pathlib import Path

from agentic_runner.tools.process import run_capture

# `git worktree add` refusing a branch checked out elsewhere; git >= 2.42 says "used by worktree".
_CHECKED_OUT_AT = re.compile(r"is already (?:checked out|used by worktree) at '([^']+)'")


class GitError(RuntimeError):
    def __init__(self, message: str, output: str = "") -> None:
        super().__init__(message)
        self.output = output  # git's combined stdout/stderr, e.g. for checked_out_at()


async def _git(repo: Path, *args: str) -> str:
    code, out = await run_capture(["git", *args], repo)
    if code != 0:
        raise GitError(f"git {' '.join(args)} failed: {out}", out)
    return out


async def is_repo(repo: Path) -> bool:
    code, _ = await run_capture(["git", "rev-parse", "--git-dir"], repo)
    return code == 0


async def head_commit(repo: Path) -> str | None:
    code, out = await run_capture(["git", "rev-parse", "--short=12", "HEAD"], repo)
    return out if code == 0 else None


async def version(repo: Path) -> str | None:
    code, out = await run_capture(["git", "--version"], repo)
    return out.removeprefix("git version ").strip() if code == 0 else None


async def current_branch(path: Path) -> str | None:
    """Branch checked out at `path`; None when detached or not a repository."""
    code, out = await run_capture(["git", "rev-parse", "--abbrev-ref", "HEAD"], path)
    return out if code == 0 and out and out != "HEAD" else None


async def branch_exists(repo: Path, ref: str) -> bool:
    """Whether `ref` resolves (e.g. `refs/heads/<b>` or `origin/<b>`)."""
    code, _ = await run_capture(["git", "rev-parse", "--verify", "--quiet", ref], repo)
    return code == 0


async def has_remote(repo: Path, name: str = "origin") -> bool:
    code, _ = await run_capture(["git", "remote", "get-url", name], repo)
    return code == 0


async def is_clean(repo: Path) -> bool:
    """No tracked changes and no untracked files (`git status --porcelain` is empty)."""
    return await _git(repo, "status", "--porcelain") == ""


async def detach(repo: Path) -> None:
    """Leaves the current branch for a detached HEAD on the same commit, freeing the branch for a worktree."""
    await _git(repo, "checkout", "--quiet", "--detach")


async def worktree_add(
    origin: Path, path: Path, branch: str, new_branch: bool = False, start: str | None = None
) -> None:
    """Adds a worktree of `origin` at `path` with `branch` checked out.

    With `new_branch`, `branch` is created from `start` (`git worktree add -b`). A failure raises
    GitError whose `output` can be given to `checked_out_at`.
    """
    if new_branch:
        if start is None:
            raise ValueError("start is required to create a new branch")
        await _git(origin, "worktree", "add", "--quiet", "-b", branch, str(path), start)
    else:
        await _git(origin, "worktree", "add", "--quiet", str(path), branch)


async def worktree_add_detached(origin: Path, path: Path, start: str) -> None:
    """Adds a worktree of `origin` at `path` in a detached HEAD on `start` (no local branch)."""
    await _git(origin, "worktree", "add", "--quiet", "--detach", str(path), start)


async def worktree_remove(origin: Path, path: Path) -> None:
    """Removes the worktree at `path`, discarding whatever it has pending (`--force`)."""
    await _git(origin, "worktree", "remove", "--force", str(path))


async def worktree_prune(origin: Path) -> None:
    """Forgets worktrees whose directory no longer exists, so their branches can be checked out again."""
    await _git(origin, "worktree", "prune")


def checked_out_at(stderr: str) -> Path | None:
    """Where git says a branch is already checked out, from a failed `worktree add`; None for other errors."""
    match = _CHECKED_OUT_AT.search(stderr)
    return Path(match.group(1)) if match else None
