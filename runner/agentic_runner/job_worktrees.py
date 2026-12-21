"""Dedicated git worktrees where card and epic jobs run, so the user's clone stays untouched (research R12–R16).

- a card job runs in `<data_dir>/worktrees/<project_id>/cards/<card_id>`, on the card's branch;
- an epic job runs in `<data_dir>/worktrees/<project_id>/epics/<epic_id>`, on the epic's feature branch
  (feature 029).

There is one instance per project (protocol v8): its origin is the project's clone at `<root>/<repo>`
(D10), only the origin of these worktrees. Git calls on it (`fetch`, `worktree add/remove/prune`,
`checkout --detach`) run under one `origin_lock`, and each worktree has its own lock, held by its job
for the whole run and by release/sync, so a removal waits for the job.

Each worktree has a setup marker `<id>.state.json` next to it (outside the worktree, R16): the project's
setup command runs again when the worktree is not prepared or the command changed (R1).

The discover worktree (`DiscoverWorktree`) is separate and does not take the `origin_lock`.
"""

import asyncio
import hashlib
import json
import logging
import shutil
from collections.abc import Awaitable, Callable, Iterable
from pathlib import Path
from typing import Any, Literal

from agentic_runner.ids import canonical_repository_id, repository_worktrees_root
from agentic_runner.tools import git
from agentic_runner.tools.process import run_capture, run_streaming

logger = logging.getLogger(__name__)

Log = Callable[[str, str], Awaitable[None]]
WorktreeKind = Literal["card", "epic"]
# Folder of each kind under the project's worktrees.
FOLDERS: dict[WorktreeKind, str] = {"card": "cards", "epic": "epics"}

# Longest a setup command may run before the job fails (R6). Read at call time, so tests can patch it.
SETUP_TIMEOUT_SECONDS: float = 1800
STATE_SUFFIX = ".state.json"


def setup_hash(command: str) -> str:
    return hashlib.sha256(command.encode()).hexdigest()


async def _local_log(stream: str, chunk: str) -> None:
    """Release/sync have no job to stream to: their lines only go to the runner's own log."""
    logger.info("%s", chunk.rstrip())


class JobWorktreeError(RuntimeError):
    """The job's worktree could not be prepared; the message is shown on the card (FR-009)."""


class JobWorktrees:
    def __init__(
        self,
        data_dir: Path,
        origin_repo: Path,
        repository_id: str,
        *,
        origin_lock: asyncio.Lock | None = None,
    ) -> None:
        # The repository's clone; the executor points it at `<root>/<repo>` each time it resolves a job.
        self.origin = origin_repo
        # The canonical id names the repository link and its folder: an alias in another case is the same link.
        self.repository_id = canonical_repository_id(repository_id)
        self.project_id = self.repository_id
        self.root = repository_worktrees_root(data_dir, self.repository_id)
        # Serializes git calls on the clone: shared across repository_ids pointing to the same physical clone.
        self.origin_lock = origin_lock if origin_lock is not None else asyncio.Lock()
        self._locks: dict[Path, asyncio.Lock] = {}

    def card_path(self, card_id: str) -> Path:
        return self.root / "cards" / card_id

    def epic_path(self, epic_id: str) -> Path:
        return self.root / "epics" / epic_id

    def path_of(self, kind: WorktreeKind, worktree_id: str) -> Path:
        return self.root / FOLDERS[kind] / worktree_id

    @staticmethod
    def state_path(path: Path) -> Path:
        """The worktree's setup marker, next to it and outside it (R16)."""
        return path.with_name(path.name + STATE_SUFFIX)

    def lock(self, path: Path) -> asyncio.Lock:
        """The worktree's own lock: held by its job for the whole run (and later by release/sync)."""
        return self._locks.setdefault(path, asyncio.Lock())

    async def prune(self) -> None:
        """Forgets worktrees whose directory no longer exists."""
        async with self.origin_lock:
            await git.worktree_prune(self.origin)

    # ---------- card and epic worktrees ----------

    async def ensure_card_worktree(self, card_id: str, branch: str, base: str, log: Log) -> Path:
        """Returns the card's worktree with `branch` checked out, creating it if needed (R13, R14).

        The caller holds `lock(card_path(card_id))`.
        """
        return await self._ensure_branch_worktree(self.card_path(card_id), branch, base, log, "do card")

    async def ensure_epic_worktree(self, epic_id: str, branch: str, base: str, log: Log) -> Path:
        """Returns the epic's worktree with its feature branch checked out, creating the branch from
        `origin/<base>` (or reusing `origin/<branch>`) if needed (feature 029).

        The caller holds `lock(epic_path(epic_id))`.
        """
        return await self._ensure_branch_worktree(self.epic_path(epic_id), branch, base, log, "do épico")

    async def _ensure_branch_worktree(self, path: Path, branch: str, base: str, log: Log, what: str) -> Path:
        await log("system", f"Worktree {what}: {path}\n")
        if (path / ".git").exists():
            current = await git.current_branch(path)
            if current == branch:
                await log("system", f"Reaproveitando a worktree no branch {branch}\n")
                return path
            async with self.origin_lock:
                await self._switch_existing(path, branch, current)
            return path
        await self._clear_leftover(path, log)
        async with self.origin_lock:
            await self._fetch(log)
            # A worktree directory deleted by hand leaves a registration that blocks `worktree add` (FR-006).
            await git.worktree_prune(self.origin)
            path.parent.mkdir(parents=True, exist_ok=True)
            if await git.branch_exists(self.origin, f"refs/heads/{branch}"):
                await self._add_existing_branch(path, branch, base, log, what)
                detail = f"branch existente {branch}"
            else:
                remote = f"refs/remotes/origin/{branch}"
                start = f"origin/{branch}" if await git.branch_exists(self.origin, remote) else await self._start_point(base, head=True)
                if start is None:  # pragma: no cover - HEAD always resolves in a repository with commits
                    raise JobWorktreeError(f"Não foi possível criar o branch {branch}: nenhum ponto de partida encontrado")
                await self._add(path, branch, start, what)
                detail = f"branch {branch} criado a partir de {start}"
        await log("system", f"Worktree criada ({detail})\n")
        return path

    async def _switch_existing(self, path: Path, branch: str, current: str | None) -> None:
        """A worktree left on another branch (or detached) goes back to its branch, keeping its changes."""
        code, out = await run_capture(["git", "checkout", "--quiet", branch], path)
        if code != 0:
            raise JobWorktreeError(
                f"A worktree {path} está em {current or 'detached HEAD'}, não no branch {branch}, e a troca falhou: {out}. "
                f"Remova-a (git worktree remove --force {path}) para que seja recriada."
            )

    async def _add_existing_branch(self, path: Path, branch: str, base: str, log: Log, what: str) -> None:
        try:
            await git.worktree_add(self.origin, path, branch)
            return
        except git.GitError as exc:
            where = git.checked_out_at(exc.output)
            if where is None:
                raise JobWorktreeError(f"Não foi possível criar a worktree {what} em {path}: {exc.output}") from exc
        if where.resolve() != self.origin.resolve():
            raise JobWorktreeError(
                f"O branch {branch} está em checkout em {where}. Troque de branch nessa worktree"
                f" (ex.: git switch {base}) ou remova-a e tente de novo."
            )
        if not await git.is_clean(self.origin):
            raise JobWorktreeError(
                f"O branch {branch} está em checkout em {self.origin} com mudanças pendentes."
                f" Faça commit ou stash e troque de branch (ex.: git switch {base}) e tente de novo."
            )
        # FR-007: the old runner left the clone on the last card's branch; free it without touching files.
        await git.detach(self.origin)
        await log(
            "system",
            f"⚠ Clone {self.origin} estava no branch {branch}; foi desanexado (detached HEAD) para criar a worktree {what}\n",
        )
        await self._add(path, branch, None, what)

    async def _add(self, path: Path, branch: str, start: str | None, what: str) -> None:
        try:
            if start is None:
                await git.worktree_add(self.origin, path, branch)
            else:
                await git.worktree_add(self.origin, path, branch, new_branch=True, start=start)
        except git.GitError as exc:
            raise JobWorktreeError(f"Não foi possível criar a worktree {what} em {path}: {exc.output}") from exc

    # ---------- helpers ----------

    async def _fetch(self, log: Log, *refs: str) -> bool | None:
        """`git fetch origin [refs]`; None when the clone has no `origin`, False (with a warning) when it fails."""
        if not await git.has_remote(self.origin):
            return None
        code, out = await run_capture(["git", "fetch", "--quiet", "origin", *refs], self.origin)
        if code != 0:
            target = " ".join(("origin", *refs))
            await log("system", f"⚠ git fetch {target} falhou; usando a versão local: {out}\n")
        return code == 0

    async def _start_point(self, base: str, *, head: bool = False) -> str | None:
        candidates = [f"origin/{base}", base, *(["HEAD"] if head else [])]
        for start in candidates:
            if await git.branch_exists(self.origin, f"{start}^{{commit}}"):
                return start
        return None

    async def _clear_leftover(self, path: Path, log: Log) -> None:
        """A directory without `.git` at a worktree path is a leftover (e.g. an interrupted add)."""
        if path.exists():
            await log("system", f"Removendo {path}, que não é uma worktree, para recriá-la\n")
            await asyncio.to_thread(shutil.rmtree, path)

    # ---------- setup (US4) ----------

    def read_state(self, path: Path) -> dict[str, Any]:
        """`{"prepared", "setup_hash"}` of the worktree; a missing or unreadable marker means not prepared."""
        try:
            data = json.loads(self.state_path(path).read_text())
        except (OSError, ValueError):
            return {"prepared": False, "setup_hash": None}
        if not isinstance(data, dict):
            return {"prepared": False, "setup_hash": None}
        hash_value = data.get("setup_hash")
        return {"prepared": data.get("prepared") is True, "setup_hash": hash_value if isinstance(hash_value, str) else None}

    def write_state(self, path: Path, *, prepared: bool, setup_hash: str | None) -> None:
        state = self.state_path(path)
        state.parent.mkdir(parents=True, exist_ok=True)
        state.write_text(json.dumps({"prepared": prepared, "setup_hash": setup_hash}))

    async def prepare(self, path: Path, setup_command: str | None, log: Log) -> None:
        """Runs the project's setup command in the worktree when it is not prepared or the command changed.

        The caller holds `lock(path)` (not the `origin_lock`). A failure or timeout leaves the worktree
        not prepared and raises JobWorktreeError; cancelling the job kills the command and propagates.
        """
        command = (setup_command or "").strip()
        state = self.read_state(path)
        if not command:
            if not state["prepared"] or state["setup_hash"] is not None:
                self.write_state(path, prepared=True, setup_hash=None)
            return
        digest = setup_hash(command)
        if state["prepared"] and state["setup_hash"] == digest:
            await log("system", "Setup da worktree já executado com o comando atual\n")
            return
        # Not prepared until the command succeeds: a crash or cancellation midway runs it again next time.
        self.write_state(path, prepared=False, setup_hash=None)
        await log("system", f"▶ Setup da worktree: {command}\n")
        env = {"AGENTIC_WORKTREE": str(path), "AGENTIC_ORIGIN_REPO": str(self.origin)}
        try:
            code = await asyncio.wait_for(run_streaming(command, path, log, env=env), SETUP_TIMEOUT_SECONDS)
        except TimeoutError as exc:
            raise JobWorktreeError("Setup da worktree excedeu 30 minutos") from exc
        if code != 0:
            raise JobWorktreeError(f"Setup da worktree falhou (código {code}); veja o log")
        self.write_state(path, prepared=True, setup_hash=digest)
        await log("system", "✔ Setup da worktree concluído\n")

    # ---------- release and sync (US5) ----------

    async def release(self, kind: WorktreeKind, worktree_id: str, log: Log = _local_log) -> None:
        """Removes a card or epic worktree and its marker once its job (if any) ends; keeps the branch.

        A missing worktree is a no-op. Failures are only logged locally: nobody waits for an answer.
        """
        path = self.path_of(kind, worktree_id)
        try:
            async with self.lock(path):
                await self._remove(path, log)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Could not release worktree %s", path)

    async def sync(self, cards: Iterable[str], epics: Iterable[str], log: Log = _local_log) -> None:
        """Removes the card and epic worktrees whose id is not listed and that have no running job (R2).

        `discover/` is never touched; ends with `git worktree prune`.
        """
        # `deliveries/` held the phase jobs before feature 029: nothing there is kept.
        for sub, keep in (("cards", set(cards)), ("epics", set(epics)), ("deliveries", set[str]())):
            folder = self.root / sub
            if not folder.is_dir():
                continue
            ids = {entry.name.removesuffix(STATE_SUFFIX) for entry in folder.iterdir()}
            for worktree_id in sorted(ids - keep):
                path = folder / worktree_id
                lock = self.lock(path)
                if lock.locked():
                    await log("system", f"Worktree {path} tem um job em andamento; mantida\n")
                    continue
                try:
                    async with lock:
                        await self._remove(path, log)
                except asyncio.CancelledError:
                    raise
                except Exception:
                    logger.exception("Could not remove worktree %s", path)
        try:
            await self.prune()
        except git.GitError:
            logger.exception("git worktree prune failed in %s", self.origin)

    async def _remove(self, path: Path, log: Log) -> None:
        """`git worktree remove --force` under the `origin_lock`, then the marker. The caller holds `lock(path)`."""
        if (path / ".git").exists():
            async with self.origin_lock:
                await git.worktree_remove(self.origin, path)
            await log("system", f"Worktree removida: {path}\n")
        elif path.exists():
            await asyncio.to_thread(shutil.rmtree, path)
            await log("system", f"Pasta removida (não era uma worktree): {path}\n")
        self.state_path(path).unlink(missing_ok=True)
