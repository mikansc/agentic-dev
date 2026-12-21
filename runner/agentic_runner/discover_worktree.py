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

`DiscoverWorktree` is the single-repository worktree of protocol v8 to v15, kept until the executor moves to
the workspace.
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

from agentic_runner.ids import canonical_project_id, repository_worktrees_root
from agentic_runner.repos import same_path
from agentic_runner.tools import git
from agentic_runner.tools.process import run_capture

logger = logging.getLogger(__name__)

Log = Callable[[str, str], Awaitable[None]]

# A workspace folder is a plain child of the common folder: no separators, no leading dot, no `..` (D4).
FOLDER_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$")


class DiscoverWorktreeError(RuntimeError):
    pass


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
                await self._mount(repo, free, log)
                self.members[repo.folder] = repo

    async def _mount(self, repo: WorkspaceRepository, free: bool, log: Log) -> None:
        path = self.path / repo.folder
        exists = (path / ".git").exists()
        if exists and not same_path(await git.worktree_origin(path), repo.origin):
            if not free:
                await log("system", f"⚠ {path} pertence a outro clone; {repo.label} será lido como está\n")
                return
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


class DiscoverWorktree:
    def __init__(self, data_dir: Path, origin: Path, repository_id: str) -> None:
        # The repository's clone (`<root>/<repo>` or the renamed folder found by `origin`); one per repository link.
        self.origin = origin
        # The factory canonicalizes the id: an alias in another case names this repository's worktree.
        self.path = repository_worktrees_root(data_dir, repository_id) / "discover"
        self.active = 0
        self._lock = asyncio.Lock()

    async def prepare(self, base_branch: str, log: Log) -> None:
        """Creates the worktree if missing; otherwise refreshes it unless another turn is running."""
        async with self._lock:
            if not (self.path / ".git").exists():
                await self._fetch(base_branch, log)
                await self._create(base_branch, log)
            elif self.active == 0:
                if await self._fetch(base_branch, log):
                    await self._checkout(base_branch, log)
            else:
                await log("system", "Discover worktree in use by another turn; reading the current version\n")

    @contextlib.asynccontextmanager
    async def turn(self) -> AsyncIterator[None]:
        async with self._lock:
            self.active += 1
        try:
            yield
        finally:
            async with self._lock:
                self.active -= 1

    async def _fetch(self, base_branch: str, log: Log) -> bool:
        code, out = await run_capture(["git", "fetch", "--quiet", "origin", base_branch], self.origin)
        if code != 0:
            await log("system", f"⚠ git fetch origin {base_branch} failed; using the local version: {out}\n")
        return code == 0

    async def _start_point(self, base_branch: str) -> str | None:
        for start in (f"origin/{base_branch}", base_branch):
            code, _ = await run_capture(["git", "rev-parse", "--verify", "--quiet", f"{start}^{{commit}}"], self.origin)
            if code == 0:
                return start
        return None

    async def _create(self, base_branch: str, log: Log) -> None:
        start = await self._start_point(base_branch)
        if start is None:
            raise DiscoverWorktreeError(f"Cannot create the discover worktree: branch '{base_branch}' not found")
        # A worktree directory deleted by hand leaves a stale registration that blocks `worktree add`.
        await run_capture(["git", "worktree", "prune"], self.origin)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        code, out = await run_capture(["git", "worktree", "add", "--detach", str(self.path), start], self.origin)
        if code != 0:
            raise DiscoverWorktreeError(f"Cannot create the discover worktree at {self.path}: {out}")
        await log("system", f"Discover worktree created at {self.path} ({start})\n")

    async def _checkout(self, base_branch: str, log: Log) -> None:
        start = await self._start_point(base_branch)
        if start is None:
            await log("system", f"⚠ Branch '{base_branch}' not found; using the current version\n")
            return
        code, out = await run_capture(["git", "checkout", "--quiet", "--detach", "--force", start], self.path)
        if code != 0:
            await log("system", f"⚠ Could not update the discover worktree; using the current version: {out}\n")
