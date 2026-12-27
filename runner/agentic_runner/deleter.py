"""Deletes a project's clone and worktrees safely when the cloud asks for it (protocol v11, epic 2866c246, D4).

CLONE_DELETE names the project and, when known, the clone's `repo_url`; each deletion is answered with one
correlated CLONE_DELETE_RESULT. The rules, in order:

1. Strict confinement: the project id is canonicalized to a lowercase UUID before any comparison or path is
   built (an uppercase alias is the same inode on a case-insensitive filesystem); the clone is `<root>/<repo>`
   or, when that folder is absent, the renamed folder its `origin` identifies (D17, #256), and the worktrees
   are exactly `<data_dir>/worktrees/<project_id>` — a path that escapes its parent (symlink included) fails
   before anything is removed (RNF-02, RNF-03).
2. Active jobs block the deletion, with or without `force`: card, epic and discover jobs of the project, and
   any job, discover turn or clone in flight using the same clone folder whatever its project, since two
   projects may share a clone (RF-03, D5/D8/D9). A discover turn reading a planning workspace uses the clone
   of each of its repositories (epic 1e9a218d, D4). The result lists the jobs.
3. Without `force`, pending git state blocks it too (RF-04): a dirty clone or worktree, a branch whose commits
   are not on the remote, or a stash. `force` skips only this check (RF-05).
4. The folders are removed in a thread (`asyncio.to_thread`), so heartbeats keep flowing (RNF-04). The
   destination lock is the Cloner's, so a clone of the same folder never races the removal. The worktrees
   checked out from the clone in any planning workspace (`<data_dir>/workspaces`, D4) go with it: they are
   read-only, so they are not git-checked.

`repo_url` may be absent (D11): the clone is then resolved from the project's worktrees left on disk.
"""

import asyncio
import logging
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

from agentic_runner.executor import Executor
from agentic_runner.ids import canonical_repository_id, repository_worktrees_root
from agentic_runner.repos import clone_destination, locate_clone, normalize_remote, repo_name, same_path
from agentic_runner.repo_stats import SizeMeter
from agentic_runner.tools import git

logger = logging.getLogger(__name__)

# CLONE_DELETE_RESULT.status (v11, D1).
DELETED = "deleted"
NOT_FOUND = "not_found"
BLOCKED_ACTIVE_JOBS = "blocked_active_jobs"
BLOCKED_GIT_PENDING = "blocked_git_pending"
ERROR = "error"
# Folders of the project's worktrees inspected before the deletion: cards and epics have one folder per id,
# discover is a single worktree.
WORKTREE_FOLDERS = ("cards", "epics", "discover")


def _confined(path: Path, parent: Path) -> bool:
    """Whether `path` resolves to a direct child of `parent`; a symlink escaping the parent is refused."""
    try:
        return path.resolve().parent == parent.resolve()
    except OSError:
        return False


class CloneDeleter:
    def __init__(
        self,
        root_dir: Path,
        data_dir: Path,
        executor: Executor,
        is_cloning: Callable[[str], bool],
        destination_lock: Callable[[Path], asyncio.Lock],
        is_cloning_at: Callable[[Path | None], bool] | None = None,
        sizes: SizeMeter | None = None,
    ) -> None:
        self.root_dir = root_dir
        self.data_dir = data_dir
        self.executor = executor
        # Whether a clone of the project is still in flight (Cloner.is_active, v11).
        self.is_cloning = is_cloning
        # Whether a clone into the same destination is in flight, whatever the project (Cloner.is_active_at,
        # v11, D8): two projects may share `<root>/<repo>`.
        self.is_cloning_at = is_cloning_at or (lambda _clone: False)
        # The Cloner's lock per destination folder (RF-22): a removal waits for a clone of the same folder.
        self.destination_lock = destination_lock
        # A measurement of the clone is dropped before it is removed (v11, D4); None keeps the caller's.
        self.sizes = sizes

    async def delete(self, message: dict[str, Any]) -> dict[str, Any]:
        """Carries out a CLONE_DELETE and returns its CLONE_DELETE_RESULT (sent by the client after RUNNER_REPOS)."""
        request_id = str(message.get("request_id") or "")
        repository_id = str(message.get("repository_id") or message.get("project_id") or "")
        base: dict[str, Any] = {
            "type": "CLONE_DELETE_RESULT",
            "request_id": request_id,
            "repository_id": repository_id,
        }
        if message.get("project_id"):
            base["project_id"] = str(message["project_id"])
        if not request_id or not repository_id:
            return self._result(base, ERROR, message="CLONE_DELETE sem request_id ou repository_id")
        # The repository id is a UUID: canonicalize it before any comparison or path is built, so an alias in
        # another case (the same inode on a case-insensitive filesystem) cannot bypass the active-job checks.
        try:
            repository_id = canonical_repository_id(repository_id)
        except ValueError:
            return self._result(base, ERROR, message=f"repository_id inválido: {repository_id!r}")
        base["repository_id"] = repository_id

        repo_url = message.get("repo_url")
        clone, error = await self._resolve_clone(
            repository_id, repo_url if isinstance(repo_url, str) and repo_url else None
        )
        if error is not None:
            return self._result(base, ERROR, message=error)
        # The dispatch destination, still kept when the deletion uses a renamed clone: a job that has not
        # resolved its clone yet is registered there, not at the real folder (M1).
        dispatch = clone_destination(self.root_dir, repo_url) if repo_url else None
        worktrees = self._worktrees_path(repository_id)
        if worktrees is None:
            return self._result(
                base, ERROR, message=f"Worktrees fora de {self.data_dir / 'worktrees'}: {repository_id!r} recusado"
            )

        # `repository_id` and `repo_url` come from the same message, but the clone folder is not unique per
        # repository link: jobs, discover turns and clones in flight of any project using the same clone folder
        # block the deletion too (v11/v16, D5/D9). They block even with `force`. A job dispatched before it
        # resolved its clone is still registered under `<root>/<repo>`, so that destination is checked too.
        destinations = [clone] if dispatch is None else [clone, dispatch]
        jobs = self.executor.active_jobs_of(repository_id)
        cloning = self.is_active(repository_id) if hasattr(self, "is_active") else self.is_cloning(repository_id)
        discover = self.executor.discover_turn_active(repository_id)
        for destination in destinations:
            jobs = self._merge_jobs(jobs, self.executor.active_jobs_at(destination))
            cloning = cloning or self.is_cloning_at(destination)
            discover = discover or self.executor.discover_turn_at(destination)
        if jobs or cloning or discover:
            return self._result(
                base,
                BLOCKED_ACTIVE_JOBS,
                active_jobs=jobs,
                message=self._busy_message(jobs, cloning),
            )

        if not message.get("force"):
            issues = await self._git_issues(clone, worktrees)
            if issues:
                return self._result(
                    base,
                    BLOCKED_GIT_PENDING,
                    git_issues=issues,
                    message=(
                        "Há alterações git não enviadas no clone ou nas worktrees: faça commit e push, "
                        "remova o stash ou use Forçar para descartá-las."
                    ),
                )

        # Nothing of the repository should be measured while it is removed (v11/v16): a late REPO_STATS would
        # resurrect a size for a clone the cloud already considers deleted.
        if self.sizes is not None:
            self.sizes.cancel(repository_id)
        removed = await self._remove(clone, worktrees)
        self.executor.forget_repository(repository_id, clone)
        logger.info(
            "Clone of repository %s %s: clone=%s worktrees=%s",
            repository_id,
            "deleted" if removed else "not found",
            clone,
            worktrees,
        )
        if removed:
            return self._result(base, DELETED, message=None)
        return self._result(base, NOT_FOUND, message="O clone e as worktrees do repositório não existem nesta máquina")

    async def _resolve_clone(self, project_id: str, repo_url: str | None) -> tuple[Path | None, str | None]:
        """The clone to delete, or the reason its path is refused (D10, D11).

        With `repo_url`, `<root>/<repo>` is preferred; when that folder is absent, the first-level clone whose
        `origin` matches is used, so a clone renamed outside the platform is deleted too (#256). The expected
        path is returned even when neither folder exists (D7): the active-job checks by destination must see a
        job about to use that folder, and a missing folder is not an error. Only without `repo_url` can the
        clone be unknown (None)."""
        if repo_url is not None:
            expected, name = normalize_remote(repo_url), repo_name(repo_url)
            if expected is None or name is None:
                return None, f"URL de repositório inválida: {repo_url!r}"
            path = clone_destination(self.root_dir, repo_url)
            assert path is not None
            if not path.exists():
                location = await locate_clone(self.root_dir, repo_url)
                if location.usable and location.path is not None:
                    path = location.path
            if not _confined(path, self.root_dir):
                return None, f"Caminho fora da pasta raiz recusado: {path}"
            if path.is_symlink():
                return None, f"O caminho {path} é um link simbólico e não será removido"
            if not path.exists():
                return path, None
            if not path.is_dir() or not (path / ".git").exists():
                return None, f"{path} não é um clone do git; nada foi removido"
            remote = await git.remote_url(path)
            if normalize_remote(remote or "") != expected:
                return None, f"O clone em {path} aponta para {remote or 'nenhum origin'}, esperado {expected}"
            return path, None

        # No repo_url (D11): fall back to the clone a previous job or a worktree left on disk.
        known = await self.executor.known_clone(project_id)
        if known is None:
            return None, None
        if not _confined(known, self.root_dir):
            return None, f"Caminho fora da pasta raiz recusado: {known}"
        if known.is_symlink():
            return None, f"O caminho {known} é um link simbólico e não será removido"
        return known, None

    def _worktrees_path(self, repository_id: str) -> Path | None:
        """`<data_dir>/worktrees/<repository_id>`, or None when it would resolve outside `<data_dir>/worktrees`."""
        parent = self.data_dir / "worktrees"
        path = repository_worktrees_root(self.data_dir, repository_id)
        if not _confined(path, parent) or path.is_symlink():
            return None
        return path

    @staticmethod
    def _merge_jobs(*groups: list[dict[str, str]]) -> list[dict[str, str]]:
        """The jobs of every group, once each: the project's and those of another project using the clone."""
        merged: dict[str, dict[str, str]] = {}
        for group in groups:
            for job in group:
                merged.setdefault(job["job_id"], job)
        return list(merged.values())

    def _busy_message(self, jobs: list[dict[str, str]], cloning: bool) -> str:
        if jobs:
            return "Há jobs ativos neste projeto ou usando o mesmo clone: " + "; ".join(
                job["label"] for job in jobs
            )
        if cloning:
            return "Um clone deste projeto ou deste caminho está em andamento; aguarde o fim e tente de novo."
        # The turn may belong to another project using the same clone (discover_turn_at): do not attribute it
        # to the project named in the message.
        return (
            "Um turno de discover está lendo uma worktree deste projeto ou deste clone; "
            "aguarde o fim e tente de novo."
        )

    async def _git_issues(self, clone: Path | None, worktrees: Path) -> list[dict[str, Any]]:
        """Pending git state of the clone and of every worktree, in the CLONE_GIT_ISSUE shape (RF-04)."""
        issues: list[dict[str, Any]] = []
        paths: list[tuple[Path, str]] = []
        if clone is not None and clone.is_dir():
            paths.append((clone, "clone"))
        paths += [(path, "worktree") for path in self._worktree_paths(worktrees)]
        for path, scope in paths:
            issue = await self._git_issue(path, scope)
            if issue is not None:
                issues.append(issue)
        return issues

    @staticmethod
    def _worktree_paths(worktrees: Path) -> list[Path]:
        """The existing worktrees of cards, epics and discover; other leftovers are not git-checked."""
        if not worktrees.is_dir():
            return []
        found: list[Path] = []
        for folder in WORKTREE_FOLDERS:
            base = worktrees / folder
            if base.is_symlink():
                continue
            if folder == "discover":
                if base.is_dir():
                    found.append(base)
                continue
            if not base.is_dir():
                continue
            for entry in sorted(base.iterdir()):
                if entry.is_dir() and not entry.is_symlink() and (entry / ".git").exists():
                    found.append(entry)
        return found

    @staticmethod
    async def _git_issue(path: Path, scope: str) -> dict[str, Any] | None:
        """The pending state of one folder; None when there is nothing to lose or git cannot read it."""
        try:
            dirty = not await git.is_clean(path)
            branches = await git.unpushed_branches(path)
            stashes = await git.stash_count(path)
        except (git.GitError, OSError) as exc:
            logger.warning("Pending state of %s not read: %s", path, exc)
            return None
        if not (dirty or branches or stashes):
            return None
        return {
            "path": str(path),
            "scope": scope,
            "dirty": dirty,
            "unpushed_branches": branches,
            "stash_count": stashes,
        }

    def _workspace_worktrees(self, clone: Path | None) -> list[Path]:
        """The worktrees of `clone` in every planning workspace (D4): `workspaces/<project>/discover/<folder>` and
        `workspaces/<project>/epics/<epic>/<folder>`. The clone is read from each worktree's `.git` file, so
        worktrees left by a clone already gone are found too; symlinks are never followed."""
        if clone is None:
            return []
        root = self.data_dir / "workspaces"
        commons: list[Path] = []
        for project in self._children(root):
            commons += self._children(project / "discover", parent=project)
            for epic in self._children(project / "epics", parent=project):
                commons += self._children(epic)
        found: list[Path] = []
        for common in commons:
            for entry in self._children(common):
                if same_path(self._worktree_clone(entry), clone):
                    found.append(entry)
        return found

    @staticmethod
    def _children(path: Path, *, parent: Path | None = None) -> list[Path]:
        """Real (not symlinked) folders under `path`; with `parent`, `path` itself is the only child."""
        if parent is not None:
            return [path] if path.is_dir() and not path.is_symlink() else []
        if not path.is_dir() or path.is_symlink():
            return []
        return [entry for entry in sorted(path.iterdir()) if entry.is_dir() and not entry.is_symlink()]

    @staticmethod
    def _worktree_clone(path: Path) -> Path | None:
        """The clone a linked worktree belongs to, from its `.git` file (`gitdir: <clone>/.git/worktrees/<n>`)."""
        try:
            lines = (path / ".git").read_text().splitlines()
        except OSError:
            return None
        if not lines or not lines[0].startswith("gitdir:"):
            return None
        raw = lines[0].removeprefix("gitdir:").strip()
        if not raw:
            return None
        gitdir = Path(raw)
        if not gitdir.is_absolute():
            gitdir = (path / gitdir).resolve()
        if gitdir.parent.name != "worktrees" or gitdir.parent.parent.name != ".git":
            return None
        return gitdir.parent.parent.parent

    async def _remove(self, clone: Path | None, worktrees: Path) -> bool:
        """Removes the clone, the project's worktrees and the clone's workspace worktrees, in a thread; returns
        whether anything was removed."""
        removed = False
        for worktree in self._workspace_worktrees(clone):
            await asyncio.to_thread(shutil.rmtree, worktree)
            removed = True
        if clone is not None and clone.exists():
            async with self.destination_lock(clone):
                await asyncio.to_thread(shutil.rmtree, clone)
            removed = True
        if worktrees.exists():
            await asyncio.to_thread(shutil.rmtree, worktrees)
            removed = True
        return removed

    @staticmethod
    def _result(base: dict[str, Any], status: str, **fields: Any) -> dict[str, Any]:
        return {**base, "status": status, **fields}
