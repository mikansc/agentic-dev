"""Clones under the runner's root folder (D10, D17): each project normally lives at `<root>/<repo>`.

The runner reports the `owner/repo` of every first-level clone (RUNNER_REGISTER `repos`, RUNNER_REPOS) and
resolves a job's clone from its `repo_url`. A folder renamed outside the platform (`design-system/` for
`mikansc/mika-ui`) is still the project's clone when its `origin` matches, so it is found by `origin` when
`<root>/<repo>` does not exist. Remote URLs are compared as `owner/repo` in lower case, so HTTPS and SSH
forms, with or without `.git`, match.

Nothing is scanned on a timer: the root is read on RUNNER_REGISTER and when the cloud asks for it
(RUNNER_RESCAN, after a clone or deletion), so an idle runner keeps no disk I/O in the background
(epic 2866c246, D5).
"""

import logging
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Literal
from urllib.parse import urlparse

from agentic_runner.tools import git

logger = logging.getLogger(__name__)

# Why a project's clone cannot be used (CLONE_MISSING, v11, D1/D5).
CloneMissingReason = Literal["missing", "invalid_git", "origin_mismatch"]

# `user@host:owner/repo` (scp-like SSH syntax, no scheme).
_SCP_LIKE = re.compile(r"^[^@/\s]+@[^:/\s]+:(?P<path>.+)$")
_NAME = re.compile(r"^[A-Za-z0-9_.-]+$")


def _owner_repo(url: str) -> tuple[str, str] | None:
    """(owner, repo) as written in the URL, without `.git`; None when the URL has no `owner/repo` path."""
    text = url.strip()
    if "://" in text:
        path = urlparse(text).path
    elif match := _SCP_LIKE.match(text):
        path = match.group("path")
    else:
        return None
    parts = [p for p in path.strip("/").split("/") if p]
    if len(parts) != 2:
        return None
    owner, repo = parts[0], parts[1].removesuffix(".git")
    if not all(_NAME.match(p) and p not in (".", "..") for p in (owner, repo)):
        return None
    return owner, repo


def normalize_remote(url: str) -> str | None:
    """`owner/repo` in lower case of an HTTPS or SSH remote; None when it is not one."""
    parsed = _owner_repo(url)
    return f"{parsed[0]}/{parsed[1]}".lower() if parsed else None


def repo_name(url: str) -> str | None:
    """Folder of the project's clone under the root (`<root>/<repo>`), as `git clone` names it."""
    parsed = _owner_repo(url)
    return parsed[1] if parsed else None


def clone_destination(root: Path, repo_url: str) -> Path | None:
    """The `<root>/<repo>` folder `repo_url` names; None when the URL has no `owner/repo` (D10)."""
    name = repo_name(repo_url)
    return None if name is None else root / name


def same_path(left: Path | None, right: Path | None) -> bool:
    """Whether both paths name the same folder, even when the folder does not exist yet.

    `resolve()` keeps the spelling of the path: on a case-insensitive filesystem (macOS, Windows)
    `<root>/Repo` and `<root>/repo` are the same folder but resolve to different strings, so an existing
    folder is compared by its inode. A destination that does not exist yet is compared without case: a false
    positive only blocks a deletion (D4/D9), while missing it would let the deletion race the clone.
    """
    if left is None or right is None:
        return False
    try:
        if left.exists() and right.exists():
            return os.path.samefile(left, right)
        return left.resolve().as_posix().casefold() == right.resolve().as_posix().casefold()
    except OSError:
        return False


def is_clone(path: Path) -> bool:
    """A folder with its own `.git` (directory or file): `git rev-parse` would also accept a folder inside
    another repository, e.g. a root that is itself in a clone."""
    return path.is_dir() and (path / ".git").exists()


@dataclass(frozen=True)
class CloneLocation:
    """Where the project's clone is and, when it cannot be used, why (CLONE_MISSING, v11).

    `path` is the clone's real folder: `<root>/<repo>` or the renamed folder found by `origin`. `remote` is the
    clone's `origin` when it was read, so callers can tell the user what it points to."""

    path: Path | None
    reason: CloneMissingReason | None = None
    remote: str | None = None

    @property
    def usable(self) -> bool:
        return self.reason is None


async def _first_level_clones(root: Path) -> list[tuple[str, Path]]:
    """`(owner/repo, folder)` of the first-level clones of `root` with a recognizable `origin`.

    Hidden folders are skipped, among them the clones in progress (`.agentic-clone-*`, epic 3a00a718, D7).
    Both `scan()` and the fallback by `origin` read the root through this helper, so they agree on what a
    clone under the root is."""
    if not root.is_dir():
        return []
    clones: list[tuple[str, Path]] = []
    for entry in root.iterdir():
        if entry.name.startswith(".") or not is_clone(entry):
            continue
        url = await git.remote_url(entry)
        slug = normalize_remote(url) if url else None
        if slug:
            clones.append((slug, entry))
    return clones


async def _clone_by_origin(root: Path, expected: str) -> Path | None:
    """The first-level clone whose `origin` is `expected` (D17), or None.

    More than one folder may point to the same repository: the choice is the same on every run — the name in
    case-insensitive order, then the lexical one — and it is logged, since only the user knows which copy
    the project should use."""
    matches = sorted(
        (path for slug, path in await _first_level_clones(root) if slug == expected),
        key=lambda path: (path.name.casefold(), path.name),
    )
    if not matches:
        return None
    if len(matches) > 1:
        logger.warning(
            "More than one clone of %s under %s (%s); using %s",
            expected,
            root,
            ", ".join(path.name for path in matches),
            matches[0],
        )
    return matches[0]


async def locate_clone(root: Path, repo_url: str) -> CloneLocation:
    """The usable clone of `repo_url` under `root`, or the reason it is not usable (RUNNER_RESCAN, v11, D1/D5).

    `<root>/<repo>` is tried first; when it does not exist, a first-level folder whose `origin` is the same
    `owner/repo` is used, so a clone renamed outside the platform keeps working (a folder that is there but
    unusable is not skipped: `invalid_git`/`origin_mismatch` still describe it). `missing` when no folder
    matches, `invalid_git` when it is not a clone or git cannot read it, and `origin_mismatch` when its
    `origin` is another repository. A `repo_url` without `owner/repo` has no expected folder: it is reported
    as missing, with no path.
    """
    expected, name = normalize_remote(repo_url), repo_name(repo_url)
    if expected is None or name is None:
        return CloneLocation(None, "missing")
    path = root / name
    if not path.exists():
        renamed = await _clone_by_origin(root, expected)
        if renamed is not None:
            return CloneLocation(renamed)
        return CloneLocation(path, "missing")
    if not is_clone(path):
        return CloneLocation(path, "invalid_git")
    remote = await git.remote_url(path)
    if remote is None:
        return CloneLocation(path, "invalid_git")
    if normalize_remote(remote) != expected:
        return CloneLocation(path, "origin_mismatch", remote)
    return CloneLocation(path, remote=remote)


async def scan(root: Path) -> list[str]:
    """`owner/repo` of the first-level clones of `root` with a recognizable `origin`, sorted and unique."""
    return sorted({slug for slug, _ in await _first_level_clones(root)})
