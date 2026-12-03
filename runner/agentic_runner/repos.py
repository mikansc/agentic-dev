"""Clones under the runner's root folder (D10, D17): each project lives at `<root>/<repo>`.

The runner reports the `owner/repo` of every first-level clone (RUNNER_REGISTER `repos`, RUNNER_REPOS) and
resolves a job's clone from its `repo_url`. Remote URLs are compared as `owner/repo` in lower case, so
HTTPS and SSH forms, with or without `.git`, match.

Nothing is scanned on a timer: the root is read on RUNNER_REGISTER and when the cloud asks for it
(RUNNER_RESCAN, after a clone or deletion), so an idle runner keeps no disk I/O in the background
(epic 2866c246, D5).
"""

import re
from pathlib import Path
from urllib.parse import urlparse

from agentic_runner.tools import git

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


def is_clone(path: Path) -> bool:
    """A folder with its own `.git` (directory or file): `git rev-parse` would also accept a folder inside
    another repository, e.g. a root that is itself in a clone."""
    return path.is_dir() and (path / ".git").exists()


async def scan(root: Path) -> list[str]:
    """`owner/repo` of the first-level clones of `root` with a recognizable `origin`, sorted and unique.

    Hidden folders are skipped, among them the clones in progress (`.agentic-clone-*`, epic 3a00a718, D7)."""
    if not root.is_dir():
        return []
    slugs: set[str] = set()
    for entry in root.iterdir():
        if entry.name.startswith(".") or not is_clone(entry):
            continue
        url = await git.remote_url(entry)
        slug = normalize_remote(url) if url else None
        if slug:
            slugs.add(slug)
    return sorted(slugs)
