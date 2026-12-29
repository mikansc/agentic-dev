import re
from collections.abc import Iterable
from pathlib import Path, PurePosixPath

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


async def remote_url(repo: Path, name: str = "origin") -> str | None:
    """The remote's URL as configured (`remote.<name>.url`), before `url.*.insteadOf` rewrites; None if unset."""
    code, out = await run_capture(["git", "config", "--get", f"remote.{name}.url"], repo)
    return out if code == 0 and out else None


async def partial_clone_filter(repo: Path, name: str = "origin") -> str | None:
    """The clone's partial clone filter (`remote.<name>.partialclonefilter`, e.g. `blob:none`); None when the
    clone is complete or git cannot read it."""
    code, out = await run_capture(["git", "config", "--get", f"remote.{name}.partialclonefilter"], repo)
    return out if code == 0 and out else None


async def is_clean(repo: Path) -> bool:
    """No tracked changes and no untracked files (`git status --porcelain` is empty)."""
    return await _git(repo, "status", "--porcelain") == ""


async def unpushed_branches(repo: Path) -> list[str]:
    """Local branches with commits that no remote-tracking ref contains, sorted.

    Both a branch ahead of its upstream and a branch without upstream are reported: deleting the clone would
    lose those commits. A branch fully pushed (or merged into a remote) is left out. A repository without
    remotes reports every branch with commits.
    """
    out = await _git(repo, "for-each-ref", "--format=%(refname:short)", "refs/heads")
    unpushed: list[str] = []
    for branch in out.splitlines():
        if not branch:
            continue
        code, count = await run_capture(["git", "rev-list", "--count", branch, "--not", "--remotes"], repo)
        if code == 0 and int(count.strip() or "0") > 0:
            unpushed.append(branch)
    return unpushed


async def stash_count(repo: Path) -> int:
    """Number of stashes in the repository (`git stash list`)."""
    out = await _git(repo, "stash", "list")
    return len([line for line in out.splitlines() if line.strip()])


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


async def worktree_remove(origin: Path, path: Path) -> None:
    """Removes the worktree at `path`, discarding whatever it has pending (`--force`)."""
    await _git(origin, "worktree", "remove", "--force", str(path))


async def worktree_prune(origin: Path) -> None:
    """Forgets worktrees whose directory no longer exists, so their branches can be checked out again."""
    await _git(origin, "worktree", "prune")


async def worktree_origin(path: Path) -> Path | None:
    """The clone a linked worktree belongs to (the folder holding its common `.git`); None if unknown."""
    code, out = await run_capture(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"], path)
    if code != 0 or not out:
        return None
    common = Path(out)
    return common.parent if common.name == ".git" else None


async def common_dir(path: Path) -> Path | None:
    """The git directory a worktree shares with its clone (the clone's `.git`); None outside a repository."""
    code, out = await run_capture(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"], path)
    return Path(out) if code == 0 and out else None


def checked_out_at(stderr: str) -> Path | None:
    """Where git says a branch is already checked out, from a failed `worktree add`; None for other errors."""
    match = _CHECKED_OUT_AT.search(stderr)
    return Path(match.group(1)) if match else None


def _inside(path: Path, relative: str) -> Path:
    """`relative` resolved inside `path`; absolute paths and `..` are refused."""
    rel = PurePosixPath(relative)
    if not relative or rel.is_absolute() or ".." in rel.parts:
        raise GitError(f"Caminho inválido fora da worktree: {relative!r}")
    return path / Path(*rel.parts)


async def write_files_and_commit(path: Path, files: Iterable[tuple[str, str]], message: str) -> bool:
    """Writes `(relative path, content)` files in the worktree, stages only them and commits if anything
    changed. Returns whether a commit was made."""
    written: list[str] = []
    for relative, content in files:
        target = _inside(path, relative)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content)
        written.append(relative)
    if not written:
        return False
    await _git(path, "add", "--", *written)
    code, _ = await run_capture(["git", "diff", "--cached", "--quiet", "--", *written], path)
    if code == 0:
        return False
    await _git(path, "commit", "--quiet", "-m", message, "--", *written)
    return True


async def commits_ahead(path: Path, base: str) -> int:
    """Commits of HEAD not in `base`."""
    return int(await _git(path, "rev-list", "--count", f"{base}..HEAD") or "0")


async def commit_empty(path: Path, message: str) -> None:
    await _git(path, "commit", "--quiet", "--allow-empty", "-m", message)


async def push(path: Path, branch: str) -> None:
    """`git push --set-upstream origin <branch>`."""
    await _git(path, "push", "--quiet", "--set-upstream", "origin", branch)


async def pull_ff_only(path: Path, branch: str) -> None:
    """Brings the branch up to `origin/<branch>`, refusing anything but a fast-forward."""
    await _git(path, "pull", "--quiet", "--ff-only", "origin", branch)


# ---------- references of a finished column (epic 3d19367b, D2/D3) ----------

REFS_LIST_MAX = 500  # same cap as the cloud's HandoffRefs lists
_REFS_TMP_DIR = ".agentic-tmp"
_CHANGE_BY_STATUS = {"A": "created", "M": "modified", "T": "modified", "D": "deleted", "R": "renamed", "C": "created"}
_SHA = re.compile(r"^[0-9a-f]{40,64}$")


async def fetch_base(repo: Path, base: str) -> bool:
    """`git fetch origin <base>` on a best-effort basis: a failure (offline, no remote) only means the local
    ref is used as it is."""
    code, _ = await run_capture(["git", "fetch", "--quiet", "origin", base], repo)
    return code == 0


async def merge_base(repo: Path, base: str) -> str:
    """The commit where HEAD left `base`: against `origin/<base>` when it exists, else the local `<base>`."""
    for ref in (f"origin/{base}", base):
        if await branch_exists(repo, f"{ref}^{{commit}}"):
            return (await _git(repo, "merge-base", ref, "HEAD")).strip()
    raise GitError(f"Branch alvo {base!r} não encontrado para comparar")


def _safe_ref_path(path: str) -> bool:
    rel = PurePosixPath(path)
    if not path or rel.is_absolute() or ".." in rel.parts or "\\" in path or any(ord(c) < 32 for c in path):
        return False
    return rel.parts[0] != _REFS_TMP_DIR


def parse_name_status(raw: str) -> list[dict[str, str]]:
    """Entries of `git diff --name-status -M -z`: `{path, change[, previous_path]}`, in git's order.

    Anything that is not a committed repository file is left out: `.agentic-tmp/`, absolute paths, `..`.
    """
    fields = raw.split("\0")
    entries: list[dict[str, str]] = []
    i = 0
    while i < len(fields):
        status = fields[i]
        i += 1
        if not status:
            continue
        kind = status[0]
        paths = 2 if kind in "RC" else 1
        if i + paths > len(fields):
            break
        names = fields[i : i + paths]
        i += paths
        change = _CHANGE_BY_STATUS.get(kind)
        if change is None or not all(_safe_ref_path(n) for n in names[-1:]):
            continue
        entry = {"path": names[-1], "change": change}
        if kind == "R":
            if not _safe_ref_path(names[0]):
                entry = {"path": names[-1], "change": "created"}
            else:
                entry["previous_path"] = names[0]
        entries.append(entry)
    return entries


async def changed_files(repo: Path, since: str) -> list[dict[str, str]]:
    """Files committed on HEAD since `since` (`git diff --name-status -M`), capped at REFS_LIST_MAX, each
    checked against `git ls-files` so a path that is not a tracked file of the repository never leaves it."""
    entries = parse_name_status(await _git(repo, "diff", "--name-status", "-M", "-z", since, "HEAD"))[:REFS_LIST_MAX]
    alive = [e["path"] for e in entries if e["change"] != "deleted"]
    tracked: set[str] = set()
    if alive:
        out = await _git(repo, "ls-files", "-z", "--", *alive)
        tracked = {p for p in out.split("\0") if p}
    return [e for e in entries if e["change"] == "deleted" or e["path"] in tracked]


async def commits_since(repo: Path, since: str) -> list[str]:
    """Full shas of the commits on HEAD after `since`, oldest first, capped at REFS_LIST_MAX."""
    out = await _git(repo, "rev-list", "--reverse", f"{since}..HEAD")
    return [sha for sha in out.split() if _SHA.match(sha)][:REFS_LIST_MAX]


async def tracked_files(repo: Path) -> set[str]:
    """Paths of the files git tracks in `repo` right now (`git ls-files`), for an exact-match existence check.

    Folders never appear, and submodules (mode 160000) are left out: a referenced path must be a file of this
    repository. Raises GitError when the listing fails."""
    out = await _git(repo, "--literal-pathspecs", "ls-files", "-z", "-s")
    tracked: set[str] = set()
    for line in out.split("\0"):
        meta, _, path = line.partition("\t")
        if path and not meta.startswith("160000"):
            tracked.add(path)
    return tracked
