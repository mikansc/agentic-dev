"""Keeps read-only agents from leaving changes in the repository.

`snapshot` records HEAD, the index (as a tree object) and the content of every path that differs
from it (tracked changes and untracked, non-ignored files) as blobs in the git object store.
`restore` undoes whatever changed since: commits/branch switches, the index, and working-tree
files, while preserving changes the developer already had before the agent ran.

Paths ignored by .gitignore are out of scope (see ADR-0001).
"""

import asyncio
import os
import stat
from dataclasses import dataclass, field
from pathlib import Path


class GuardError(RuntimeError):
    pass


class NotAGitRepository(GuardError):
    pass


@dataclass(frozen=True)
class FileState:
    blob: str
    mode: int


@dataclass
class Snapshot:
    head: str | None
    branch: str | None
    index_tree: str
    # Path -> content before the agent ran; None means the path did not exist.
    dirty: dict[str, FileState | None] = field(default_factory=dict)


async def _run(repo: Path, *args: str, stdin: bytes | None = None, check: bool = True) -> tuple[int, bytes]:
    process = await asyncio.create_subprocess_exec(
        "git",
        *args,
        cwd=repo,
        stdin=asyncio.subprocess.PIPE if stdin is not None else asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    out, err = await process.communicate(stdin)
    code = process.returncode or 0
    if check and code != 0:
        raise GuardError(f"git {' '.join(args)} failed: {err.decode(errors='replace').strip()}")
    return code, out


async def _text(repo: Path, *args: str) -> str | None:
    code, out = await _run(repo, *args, check=False)
    return out.decode().strip() if code == 0 else None


async def _changed_paths(repo: Path) -> list[str]:
    _, out = await _run(repo, "status", "--porcelain=v1", "-z", "--untracked-files=all", "--no-renames")
    entries = [e for e in out.decode(errors="surrogateescape").split("\0") if e]
    return sorted({e[3:] for e in entries})


def _is_file(path: Path) -> bool:
    return path.is_symlink() or path.is_file()


async def _hash(repo: Path, paths: list[str], *, write: bool) -> dict[str, str]:
    """Blob ids of the raw bytes (no clean filters) of existing files."""
    files = [p for p in paths if _is_file(repo / p)]
    if not files:
        return {}
    args = ["hash-object", "--no-filters", "--stdin-paths"] + (["-w"] if write else [])
    _, out = await _run(repo, *args, stdin="\n".join(files).encode(errors="surrogateescape") + b"\n")
    return dict(zip(files, out.decode().split(), strict=True))


async def snapshot(repo: Path) -> Snapshot:
    if await _text(repo, "rev-parse", "--git-dir") is None:
        raise NotAGitRepository(f"{repo} is not a git repository")
    head = await _text(repo, "rev-parse", "--verify", "--quiet", "HEAD")
    branch = await _text(repo, "symbolic-ref", "--quiet", "--short", "HEAD")
    code, tree = await _run(repo, "write-tree", check=False)
    if code != 0:
        raise GuardError("Cannot snapshot the repository: the index has unresolved conflicts")
    paths = await _changed_paths(repo)
    blobs = await _hash(repo, paths, write=True)
    dirty: dict[str, FileState | None] = {
        p: FileState(blobs[p], os.lstat(repo / p).st_mode) if p in blobs else None for p in paths
    }
    return Snapshot(head=head, branch=branch, index_tree=tree.decode().strip(), dirty=dirty)


async def _write(repo: Path, path: str, state: FileState) -> None:
    _, content = await _run(repo, "cat-file", "blob", state.blob)
    target = repo / path
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.is_symlink() or target.exists():
        target.unlink()
    if stat.S_ISLNK(state.mode):
        target.symlink_to(content.decode(errors="surrogateescape"))
    else:
        target.write_bytes(content)
        target.chmod(stat.S_IMODE(state.mode))


def _remove(repo: Path, path: str) -> None:
    target = repo / path
    if target.is_symlink() or target.is_file():
        target.unlink()
    # Drop directories the agent created and left empty.
    parent = target.parent
    while parent != repo and parent.is_dir() and not any(parent.iterdir()):
        parent.rmdir()
        parent = parent.parent


async def restore(repo: Path, snap: Snapshot) -> list[str]:
    """Reverts every change made since `snap`; returns what was reverted (paths, plus HEAD moves)."""
    reverted: list[str] = []

    head = await _text(repo, "rev-parse", "--verify", "--quiet", "HEAD")
    branch = await _text(repo, "symbolic-ref", "--quiet", "--short", "HEAD")
    if branch != snap.branch or head != snap.head:
        reverted.append("HEAD")
        if snap.branch is not None:
            if snap.head is not None:
                # Drops commits the agent added to the branch (they stay reachable in the reflog).
                await _run(repo, "update-ref", f"refs/heads/{snap.branch}", snap.head)
            await _run(repo, "symbolic-ref", "HEAD", f"refs/heads/{snap.branch}")
        elif snap.head is not None:
            await _run(repo, "update-ref", "--no-deref", "HEAD", snap.head)

    await _run(repo, "read-tree", snap.index_tree)

    current = await _changed_paths(repo)
    candidates = sorted(set(current) | set(snap.dirty))
    now = await _hash(repo, candidates, write=False)
    clean_paths = [p for p in current if p not in snap.dirty]
    for path in candidates:
        if path in snap.dirty:
            before = snap.dirty[path]
            if before is None:
                if path in now:
                    _remove(repo, path)
                    reverted.append(path)
            elif now.get(path) != before.blob or os.lstat(repo / path).st_mode != before.mode:
                await _write(repo, path, before)
                reverted.append(path)
    if clean_paths:
        # Paths that were clean before: tracked ones come back from the (restored) index, new ones go away.
        _, out = await _run(repo, "ls-files", "-z", "--", *clean_paths)
        tracked = {p for p in out.decode(errors="surrogateescape").split("\0") if p}
        if tracked:
            await _run(repo, "checkout-index", "--force", "--", *sorted(tracked))
        for path in clean_paths:
            if path not in tracked:
                _remove(repo, path)
        reverted.extend(clean_paths)
    return sorted(set(reverted), key=lambda p: (p != "HEAD", p))
