"""Read-only planning workspace of a project, with one detached worktree per repository (epic 1e9a218d, D4).

`<data_dir>/workspaces/<project_id>/discover/` is a plain folder, not a git repository, holding one worktree
of each repository's clone at `<folder>/`, detached at `origin/<base_branch>`. Discover and technical
refinement turns run with their cwd in the common folder: its path is stable because Claude Code indexes
sessions by working directory, and `--resume` must find them again. A project of one repository uses the same
layout with a single child folder.

The epic's card generation will use the same builder at `<data_dir>/workspaces/<project_id>/epics/<epic_id>/`,
with the repositories at `origin/<feature_branch>` (D14); `epic_workspace_path` names that layout.

Turns do not take the executor's origin lock, so they never wait for a card job. A repository's worktree is
created whenever it is missing, but it is only refreshed (fetch and detached checkout), and a repository that
left the project only loses its worktree, when no other turn is reading the workspace. A failed fetch (offline,
ref lock held by a card job) only warns and the turn reads the local version. The first mount of a project
also removes the legacy `<data_dir>/worktrees/<id>/discover` worktree.
"""

import asyncio
import contextlib
import logging
import re
import shutil
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable, Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

from agentic_runner.ids import canonical_project_id
from agentic_runner.repos import same_path
from agentic_runner.tools import git
from agentic_runner.tools.process import run_capture

logger = logging.getLogger(__name__)

Log = Callable[[str, str], Awaitable[None]]

# A workspace folder is a plain child of the common folder: no separators, no leading dot, no `..` (D4).
FOLDER_MAX_LENGTH = 100
FOLDER_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$")
_FOLDER_UNSAFE = re.compile(r"[^a-z0-9._-]+")


def safe_folder(name: str, *, max_length: int = FOLDER_MAX_LENGTH) -> str:
    """`name` reduced to `[a-z0-9._-]`, without leading or trailing `._-`, capped at `max_length`."""
    sanitized = _FOLDER_UNSAFE.sub("-", name.lower()).strip("._-")
    return sanitized[:max_length].rstrip("._-") or "repo"


class WorkspaceError(RuntimeError):
    """The workspace could not be mounted; the message names the repository."""


def workspaces_root(data_dir: Path, project_id: object) -> Path:
    """`<data_dir>/workspaces/<project_id>`, with the id canonicalized first. ValueError when it is not a UUID."""
    return data_dir / "workspaces" / canonical_project_id(project_id)


def discover_workspace_path(data_dir: Path, project_id: object) -> Path:
    """The common folder of the project's discover and technical refinement turns."""
    return workspaces_root(data_dir, project_id) / "discover"


def epic_workspace_path(data_dir: Path, project_id: object, epic_id: object) -> Path:
    """The common folder of an epic's card generation (D14), not used by the runner yet."""
    try:
        epic = str(uuid.UUID(str(epic_id)))
    except (TypeError, ValueError) as exc:
        raise ValueError(f"epic_id inválido: {epic_id!r}") from exc
    return workspaces_root(data_dir, project_id) / "epics" / epic


def valid_folder(folder: str) -> bool:
    return bool(FOLDER_PATTERN.match(folder)) and folder not in (".", "..")


@dataclass(frozen=True)
class WorkspaceRepository:
    """A repository of the workspace: its clone (`origin`), checked out detached at `origin/<ref>` in `<folder>/`."""

    repository_id: str
    repo_url: str
    ref: str
    label: str
    folder: str
    origin: Path


async def _local_log(stream: str, chunk: str) -> None:
    logger.info("%s", chunk.rstrip())


class PlanningWorkspace:
    """A detached workspace of repository checkouts a planning agent reads (Discover turns, epic card generation).

    Contract (issue #456): every agent step run in it is read-only with `workspace_guard`, whatever the step's
    `can_write` says; the `Executor` enforces it in `_run_step`/`_attempt`/`_run_fallback`/`_discover_attempt`.
    Its entry in `Executor._workspaces` is created only by `Executor._cached_workspace`."""

    def __init__(self, path: Path, legacy: Iterable[Path] = ()) -> None:
        self.path = path
        # Single-repository discover worktrees of older runners, removed on the first free mount.
        self.legacy = list(legacy)
        # Turns reading the workspace now; the repositories of each one, for the deletion checks.
        self.active = 0
        self._claims: list[tuple[WorkspaceRepository, ...]] = []
        # What is checked out in each folder, as of the last mount.
        self.members: dict[str, WorkspaceRepository] = {}
        self._lock = asyncio.Lock()

    @contextlib.asynccontextmanager
    async def turn(self, repositories: Sequence[WorkspaceRepository] = ()) -> AsyncIterator[None]:
        """Marks a turn reading the workspace. It claims its repositories' clones at once, with no await before
        the yield, so a deletion of any of them sees the turn before the mount starts."""
        claim = tuple(repositories)
        self._claims.append(claim)
        self.active += 1
        try:
            yield
        finally:
            self.active -= 1
            self._claims.remove(claim)

    def uses_repository(self, repository_id: str) -> bool:
        return any(repo.repository_id == repository_id for claim in self._claims for repo in claim)

    def uses_clone(self, clone: Path | None) -> bool:
        return any(same_path(repo.origin, clone) for claim in self._claims for repo in claim)

    def folders(self) -> set[str]:
        """The folders that belong to the workspace: anything else in the common folder is a stray file."""
        return set(self.members)

    def worktrees_of(self, clone: Path) -> list[Path]:
        """The worktrees of the workspace checked out from `clone`."""
        return [self.path / folder for folder, repo in self.members.items() if same_path(repo.origin, clone)]

    def forget_repository(self, repository_id: str) -> None:
        """Drops a repository whose clone was deleted; its folder is mounted again on the next turn."""
        self.members = {f: r for f, r in self.members.items() if r.repository_id != repository_id}

    def forget_clone(self, clone: Path) -> None:
        """Drops every repository whose worktree came from `clone`, whatever its repository_id."""
        self.members = {f: r for f, r in self.members.items() if not same_path(r.origin, clone)}

    async def prepare(self, repositories: Sequence[WorkspaceRepository], log: Log) -> None:
        """Mounts the workspace for a turn, from inside that turn (`turn()`): every repository gets its worktree;
        when no other turn is reading it, the worktrees are refreshed, the ones of repositories that left the
        list are removed and the legacy worktree goes away."""
        async with self._lock:
            free = self.active <= 1
            self.path.mkdir(parents=True, exist_ok=True)
            wanted = {repo.folder for repo in repositories}
            if free:
                for legacy in self.legacy:
                    if legacy.exists():
                        await self._remove(legacy, log)
                        await log("system", f"Worktree de discover legada removida: {legacy}\n")
                for entry in sorted(self.path.iterdir()):
                    if entry.name not in wanted:
                        await self._remove(entry, log)
                        self.members.pop(entry.name, None)
                        await log("system", f"Pasta {entry.name}/ removida do workspace\n")
            else:
                await log("system", "Workspace em uso por outro turno; lendo a versão atual\n")
            for repo in repositories:
                if await self._mount(repo, free, log):
                    self.members[repo.folder] = repo

    async def _mount(self, repo: WorkspaceRepository, free: bool, log: Log) -> bool:
        path = self.path / repo.folder
        exists = (path / ".git").exists()
        if exists and not same_path(await git.worktree_origin(path), repo.origin):
            if not free:
                await log("system", f"⚠ {path} pertence a outro clone; {repo.label} será lido como está\n")
                return False
            await self._remove(path, log)
            exists = False
        if not exists:
            if path.exists() or path.is_symlink():
                # A folder left without its `.git` (an interrupted mount) blocks `worktree add`.
                await self._remove(path, log)
            await self._fetch(repo, log)
            await self._create(repo, path, log)
        elif free and await self._fetch(repo, log):
            await self._checkout(repo, path, log)
        return True

    async def _fetch(self, repo: WorkspaceRepository, log: Log) -> bool:
        code, out = await run_capture(["git", "fetch", "--quiet", "origin", repo.ref], repo.origin)
        if code != 0:
            await log("system", f"⚠ git fetch origin {repo.ref} de {repo.label} falhou; usando a versão local: {out}\n")
        return code == 0

    @staticmethod
    async def _start_point(repo: WorkspaceRepository) -> str | None:
        for start in (f"origin/{repo.ref}", repo.ref):
            code, _ = await run_capture(["git", "rev-parse", "--verify", "--quiet", f"{start}^{{commit}}"], repo.origin)
            if code == 0:
                return start
        return None

    async def _create(self, repo: WorkspaceRepository, path: Path, log: Log) -> None:
        start = await self._start_point(repo)
        if start is None:
            raise WorkspaceError(f"Repositório {repo.label}: branch '{repo.ref}' não encontrada no clone {repo.origin}")
        # A worktree directory deleted by hand leaves a stale registration that blocks `worktree add`.
        await run_capture(["git", "worktree", "prune"], repo.origin)
        code, out = await run_capture(["git", "worktree", "add", "--detach", str(path), start], repo.origin)
        if code != 0:
            raise WorkspaceError(f"Repositório {repo.label}: não foi possível criar a worktree em {path}: {out}")
        await log("system", f"Worktree de {repo.label} criada em {path} ({start})\n")

    async def _checkout(self, repo: WorkspaceRepository, path: Path, log: Log) -> None:
        start = await self._start_point(repo)
        if start is None:
            await log("system", f"⚠ Branch '{repo.ref}' de {repo.label} não encontrada; usando a versão atual\n")
            return
        code, out = await run_capture(["git", "checkout", "--quiet", "--detach", "--force", start], path)
        if code != 0:
            await log("system", f"⚠ Não foi possível atualizar {repo.label}; usando a versão atual: {out}\n")

    async def remove_all(self, log: Log = _local_log) -> bool:
        """Removes the workspace folder and its child worktrees when no turn is active."""
        if self.active > 0:
            return False
        async with self._lock:
            if self.active > 0:
                return False
            await self.remove_directory(self.path, log)
            self.members.clear()
            return True

    @classmethod
    async def remove_directory(cls, path: Path, log: Log = _local_log) -> None:
        """Removes a workspace folder, unregistering every child worktree from its clone first."""
        if not path.exists() and not path.is_symlink():
            return
        if path.is_symlink() or path.is_file():
            path.unlink()
            return
        for entry in sorted(path.iterdir()):
            await cls._remove(entry, log)
        await asyncio.to_thread(shutil.rmtree, path, True)

    @staticmethod
    async def _remove(path: Path, log: Log = _local_log) -> None:
        """Removes a worktree (unregistering it from its clone) or any other entry of the workspace."""
        if path.is_symlink() or path.is_file():
            path.unlink()
            return
        origin = await git.worktree_origin(path) if (path / ".git").exists() else None
        if origin is not None:
            code, out = await run_capture(["git", "worktree", "remove", "--force", str(path)], origin)
            if code != 0:
                await log("system", f"⚠ git worktree remove {path} falhou: {out}\n")
        if path.exists():
            await asyncio.to_thread(shutil.rmtree, path, True)
        if origin is not None:
            await run_capture(["git", "worktree", "prune"], origin)
