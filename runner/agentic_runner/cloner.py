"""Clones a project under the root folder when the cloud asks for it (protocol v9, epic 3a00a718, D6, D7).

CLONE_REQUEST names the project and its `repo_url`, never a credential (RNF-01): `git clone` runs with the
machine's own git and gh configuration. The clone goes to `<root>/<repo>`:

1. A lock per destination folder (RF-22): a second request for the same folder waits and then finds the
   clone already there. A `request_id` already running is ignored.
2. Pre-check (RF-13, RNF-08): a clone of the same `origin` ends with success without cloning; a clone of
   another `origin`, or a folder that is not empty, fails without touching the folder.
3. `git clone --filter=blob:none --progress` into a hidden sibling folder `.agentic-clone-<repo>-<request_id>`,
   renamed to `<root>/<repo>` once complete (D7). A failure or a cancellation removes that folder, and only it:
   the destination and any folder the clone did not create are never removed (RF-17, RNF-03). Before the folder
   is created, a marker `<runner home>/clones/<request_id>.json` records it, so a runner starting after a crash
   removes exactly the folder it had created (`cleanup_markers`, D7).
4. A failure is classified by `classify_failure` (RF-18); a network failure gets one new attempt, any other none
   (RF-19). Each attempt is logged (RNF-07).
5. CLONE_PROGRESS at most once per second (RF-14, RNF-06); `on_cloned` (RUNNER_REPOS right away, RF-15, and
   the size measurement) before CLONE_RESULT.

Clones run outside the SlotLimiter: they never take one of the machine's job slots (RNF-05).
"""

import asyncio
import collections
import contextlib
import json
import logging
import os
import re
import shutil
import tempfile
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from agentic_runner.ids import canonical_repository_id
from agentic_runner.repos import clone_destination, is_clone, normalize_remote, repo_name, same_path
from agentic_runner.tools import git
from agentic_runner.tools.process import terminate

logger = logging.getLogger(__name__)

# Prefix of the folders of clones in progress under the root; `repos.scan` skips them (hidden).
TEMP_PREFIX = ".agentic-clone-"
# A request id names the temporary folder and the marker file, so it must be a single safe path segment.
_REQUEST_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")
# Suffix of the marker files under `<home>/clones` (D7).
MARKER_SUFFIX = ".json"
PROGRESS_INTERVAL_SECONDS = 1.0
# Failure categories of CLONE_RESULT (RF-18).
AUTH_PERMISSION = "auth_permission"
REPO_NOT_FOUND = "repo_not_found"
NETWORK = "network"
NO_SPACE = "no_space"
DESTINATION_CONFLICT = "destination_conflict"
OTHER = "other"
# A network failure gets one new attempt, after this wait; any other failure, none (RF-19).
MAX_ATTEMPTS = 2
RETRY_DELAY_SECONDS = 2.0
# Lines of git's output kept for the failure message.
ERROR_TAIL_LINES = 8

# `Receiving objects:  45% (450/1000), 1.20 MiB | 2.00 MiB/s` and `remote: Counting objects: 10% (1/10)`.
_PROGRESS = re.compile(r"^(?:remote:\s*)?(?P<phase>[A-Za-z][A-Za-z ]*?):\s+(?P<percent>\d{1,3})%")
_LINE_BREAK = re.compile(r"[\r\n]")

# (category, what git or the OS prints for it, label, guidance), checked in order: the first match wins. Disk and
# credential errors come first because git often adds a generic "remote end hung up" after them.
_RULES: tuple[tuple[str, re.Pattern[str], str, str], ...] = (
    (
        NO_SPACE,
        re.compile(r"no space left on device|disk quota exceeded|not enough space|errno 28\b", re.IGNORECASE),
        "Falta de espaço em disco",
        "Libere espaço em disco na máquina e clone de novo.",
    ),
    (
        AUTH_PERMISSION,
        re.compile(
            r"permission denied \(publickey|authentication failed|could not read (?:username|password)"
            r"|terminal prompts disabled|invalid username or password|host key verification failed"
            r"|permission to \S+ denied|returned error: 40[13]\b",
            re.IGNORECASE,
        ),
        "Autenticação ou permissão",
        "Rode `gh auth login` ou configure sua chave SSH, confira se sua conta tem acesso ao repositório e clone de novo.",
    ),
    (
        REPO_NOT_FOUND,
        re.compile(r"repository not found|does not appear to be a git repository|returned error: 404\b", re.IGNORECASE),
        "Repositório inexistente",
        "Confira a URL do repositório nas propriedades do projeto e se ele ainda existe.",
    ),
    (
        NETWORK,
        re.compile(
            r"could not resolve host|temporary failure in name resolution|failed to connect|connection (?:timed out"
            r"|refused|reset)|operation timed out|network is unreachable|early eof|remote end hung up unexpectedly"
            r"|rpc failed|unexpected disconnect|ssl_error|gnutls|tls connection",
            re.IGNORECASE,
        ),
        "Rede",
        "Confira a conexão da máquina com a internet e clone de novo.",
    ),
)
_OTHER_LABEL = "Outro"
_OTHER_GUIDANCE = "Veja a saída do git acima e clone de novo depois de corrigir a causa."


@dataclass(frozen=True)
class Failure:
    """A classified clone failure: the CLONE_RESULT category and the message the user reads (RF-18)."""

    category: str
    message: str

    @property
    def retryable(self) -> bool:
        """Only a network failure gets the automatic new attempt (RF-19)."""
        return self.category == NETWORK


def classify_failure(returncode: int | None, output: str) -> Failure:
    """Classifies a failed clone from git's exit code and output (or an OS error's text, `returncode` None).

    The single point of the classification (RF-18): the message carries the category's label, the guidance and the
    relevant output, and anything unrecognized is `other`, with the output.
    """
    category, label, guidance = OTHER, _OTHER_LABEL, _OTHER_GUIDANCE
    for rule_category, pattern, rule_label, rule_guidance in _RULES:
        if pattern.search(output):
            category, label, guidance = rule_category, rule_label, rule_guidance
            break
    origin = "Erro" if returncode is None else f"Saída do git (código {returncode})"
    return Failure(category, f"{label}. {guidance}\n{origin}: {output.strip() or 'sem saída'}")

Send = Callable[[dict[str, Any]], Awaitable[None]]
# (project_id, clone path), called once the clone is in place (or already was).
OnCloned = Callable[[str, Path], Awaitable[None]]


def parse_progress(line: str) -> tuple[str, int] | None:
    """(phase, percent) of one line of `git clone --progress`; None for any other line."""
    match = _PROGRESS.match(line.strip())
    if match is None:
        return None
    return match.group("phase").strip(), min(100, int(match.group("percent")))


class ProgressThrottle:
    """Lets one progress update through per interval (RNF-06)."""

    def __init__(self, interval: float = PROGRESS_INTERVAL_SECONDS, clock: Callable[[], float] = time.monotonic) -> None:
        self.interval = interval
        self.clock = clock
        self._last: float | None = None

    def ready(self) -> bool:
        now = self.clock()
        if self._last is not None and now - self._last < self.interval:
            return False
        self._last = now
        return True


class Cloner:
    def __init__(
        self,
        root_dir: Path,
        send: Send,
        on_cloned: OnCloned | None = None,
        retry_delay: float = RETRY_DELAY_SECONDS,
        markers_dir: Path | None = None,
    ) -> None:
        self.root_dir = root_dir
        self.send = send
        self.on_cloned = on_cloned
        # Wait before the new attempt of a network failure (RF-19); tests pass 0.
        self.retry_delay = retry_delay
        # Markers of the clones in progress (D7); None keeps no marker (standalone tests).
        self.markers_dir = markers_dir
        # One clone at a time per destination folder (RF-22).
        self._locks: dict[Path, asyncio.Lock] = {}
        self._tasks: dict[str, asyncio.Task[None]] = {}
        # Repository of each clone in flight (v16): a CLONE_DELETE of it must wait for the clone to end.
        self._repo_of: dict[str, str] = {}
        # Destination folder of each clone in flight (v11, D8): two projects may share the same clone, so a
        # deletion is blocked by a clone into the same `<root>/<repo>`, whatever the project in the message.
        self._dest_of: dict[str, Path] = {}
        # Project of each clone in flight (if sent by cloud), for optional echo in CLONE_PROGRESS/CLONE_RESULT.
        self._project_for_request: dict[str, str] = {}
        # Startup and reconnections may clean at the same time: one cleanup at a time (D14).
        self._cleanup_lock = asyncio.Lock()

    @property
    def active(self) -> list[str]:
        return list(self._tasks)

    def is_active(self, repository_id: str) -> bool:
        """Whether a clone of the repository is in flight (v16): deleting the folder now would race it."""
        try:
            repository_id = canonical_repository_id(repository_id)
        except ValueError:
            return False
        return repository_id in self._repo_of.values()

    def is_active_at(self, dest: Path | None) -> bool:
        """Whether a clone into `dest` is in flight, whatever its project (v11, D8)."""
        if dest is None:
            return False
        return any(same_path(path, dest) for path in self._dest_of.values())

    def destination_lock(self, dest: Path) -> asyncio.Lock:
        """The lock of a destination folder, shared with the CloneDeleter (RF-22)."""
        return self._locks.setdefault(dest, asyncio.Lock())

    def submit(self, message: dict[str, Any]) -> asyncio.Task[None] | None:
        """Starts a CLONE_REQUEST in the background; None when malformed or already running."""
        request_id = str(message.get("request_id") or "")
        raw_repo_id = message.get("repository_id") or message.get("project_id") or ""
        raw_project_id = message.get("project_id")
        project_id = str(raw_project_id) if raw_project_id else None
        if not request_id or not raw_repo_id:
            logger.warning("Ignoring CLONE_REQUEST without request_id or repository_id")
            return None
        try:
            repository_id = canonical_repository_id(raw_repo_id)
        except ValueError:
            logger.warning("Ignoring CLONE_REQUEST for repository with invalid repository_id %r", raw_repo_id)
            return None
        if request_id in self._tasks:
            logger.info("Clone %s already running: ignoring the repeated request", request_id)
            return None
        repo_url = str(message.get("repo_url") or "")
        if project_id is not None:
            self._project_for_request[request_id] = project_id
        task = asyncio.create_task(
            self._run(request_id, repository_id, repo_url), name=f"clone-{request_id}"
        )
        self._tasks[request_id] = task
        self._repo_of[request_id] = repository_id
        dest = clone_destination(self.root_dir, repo_url)
        if dest is not None:
            self._dest_of[request_id] = dest
        task.add_done_callback(lambda _: self._finished(request_id))
        return task

    def _finished(self, request_id: str) -> None:
        self._tasks.pop(request_id, None)
        self._repo_of.pop(request_id, None)
        self._dest_of.pop(request_id, None)
        self._project_for_request.pop(request_id, None)

    async def shutdown(self) -> None:
        tasks = list(self._tasks.values())
        for task in tasks:
            task.cancel()
        for task in tasks:
            with contextlib.suppress(asyncio.CancelledError):
                await task

    async def cleanup_markers(self) -> None:
        """Removes the temporary folders and markers a previous run left behind (D7).

        Only a well-formed marker naming an absolute folder directly under the current root, with the prefix
        and the request id of the clone's folder, is acted on: a symlink there is unlinked and a directory is
        removed, never a regular file or anything else (RF-17, RNF-03). A request still running here is left
        alone, and the marker is removed only after its folder is gone, so a failed removal is retried on the
        next start. Markers that are not ours are kept untouched."""
        directory = self.markers_dir
        if directory is None:
            return
        async with self._cleanup_lock:
            await self._cleanup_once(directory)

    async def _cleanup_once(self, directory: Path) -> None:
        try:
            markers = sorted(directory.iterdir())
        except FileNotFoundError:
            return
        except OSError as exc:
            logger.warning("Clone cleanup: could not read %s: %s", directory, exc)
            return
        for marker in markers:
            try:
                await self._cleanup_marker(marker)
            except OSError as exc:
                logger.warning("Clone cleanup: could not handle %s: %s", marker, exc)

    async def _cleanup_marker(self, marker: Path) -> None:
        if marker.suffix != MARKER_SUFFIX or marker.is_symlink() or not marker.is_file():
            return
        try:
            data = json.loads(marker.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            logger.warning("Clone cleanup: invalid marker %s kept for inspection", marker)
            return
        if not isinstance(data, dict):
            logger.warning("Clone cleanup: invalid marker %s kept for inspection", marker)
            return
        request_id, path = data.get("request_id"), data.get("path")
        if not isinstance(request_id, str) or not _REQUEST_ID.fullmatch(request_id) or marker.stem != request_id:
            logger.warning("Clone cleanup: marker %s does not match its request; kept for inspection", marker)
            return
        if request_id in self._tasks or not isinstance(path, str):
            return
        temp = Path(path)
        root = self.root_dir.resolve()
        # The parent is resolved, not the entry: a symlink directly under the root is ours to unlink.
        if not temp.is_absolute() or temp.parent.resolve() != root:
            logger.warning("Clone cleanup: %s points outside the current root; marker %s kept", temp, marker)
            return
        if not temp.name.startswith(TEMP_PREFIX) or not temp.name.endswith(f"-{request_id}"):
            logger.warning("Clone cleanup: %s is not a temporary folder of %s; marker kept", temp, request_id)
            return
        if temp.is_symlink():
            temp.unlink()
        elif temp.is_dir():
            await asyncio.to_thread(shutil.rmtree, temp, True)
        else:
            # A regular file (or anything else) is not a folder this clone created: never removed.
            return
        if temp.exists() or temp.is_symlink():
            return  # the removal failed: the marker stays for the next start
        marker.unlink(missing_ok=True)
        logger.info("Clone cleanup: removed the temporary folder %s left by %s", temp, request_id)

    def _marker_path(self, request_id: str) -> Path | None:
        return None if self.markers_dir is None else self.markers_dir / f"{request_id}{MARKER_SUFFIX}"

    @staticmethod
    def _write_marker(marker: Path, request_id: str, repository_id: str, temp: Path) -> None:
        """Records the temporary folder atomically, before it exists, so a crash leaves a trail (D7)."""
        marker.parent.mkdir(parents=True, exist_ok=True)
        data = {
            "request_id": request_id,
            "repository_id": repository_id,
            "path": str(temp),
            "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
        }
        fd, tmp = tempfile.mkstemp(dir=marker.parent, prefix=f".{marker.name}.", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as file:
                json.dump(data, file, ensure_ascii=False)
                file.flush()
                os.fsync(file.fileno())
            os.replace(tmp, marker)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise

    @staticmethod
    def _remove_marker(marker: Path | None, temp: Path) -> None:
        """Removes the marker once its folder is gone; while the folder is there the marker stays."""
        if marker is None or temp.exists() or temp.is_symlink():
            return
        try:
            marker.unlink(missing_ok=True)
        except OSError as exc:
            logger.warning("Clone: could not remove %s: %s", marker, exc)

    async def _run(self, request_id: str, repository_id: str, repo_url: str) -> None:
        base: dict[str, Any] = {"request_id": request_id, "repository_id": repository_id}
        if (project_id := self._project_for_request.get(request_id)) is not None:
            base["project_id"] = project_id
        if not _REQUEST_ID.fullmatch(request_id):
            # It would name the temporary folder and the marker: never let it change the path.
            logger.warning("Clone of repository %s: invalid request_id %r", repository_id, request_id)
            await self.send({"type": "CLONE_RESULT", **base, "status": "failed", "category": OTHER,
                             "message": f"Identificador de clone inválido: {request_id!r}"})
            return
        expected, name = normalize_remote(repo_url), repo_name(repo_url)
        if expected is None or name is None:
            logger.warning("Clone %s of repository %s: invalid repo_url %r", request_id, repository_id, repo_url)
            await self.send({"type": "CLONE_RESULT", **base, "status": "failed", "category": OTHER,
                             "message": f"URL de repositório inválida: {repo_url!r}"})
            return
        dest = self.root_dir / name
        logger.info("Clone %s of repository %s requested: %s -> %s", request_id, repository_id, repo_url, dest)
        async with self.destination_lock(dest):
            result = await self._clone(base, repo_url, expected, dest)
        if result["status"] == "success" and self.on_cloned is not None:
            try:
                await self.on_cloned(repository_id, dest)
            except Exception:  # noqa: BLE001 - the clone is done: a failed rescan must not turn it into a failure
                logger.exception("Clone %s: reporting the new clone failed", request_id)
        logger.info(
            "Clone %s of repository %s: %s%s", request_id, repository_id, result["status"],
            f" ({result.get('category')}: {result.get('message')})" if result["status"] != "success" else "",
        )
        await self.send(result)

    async def _clone(self, base: dict[str, Any], repo_url: str, expected: str, dest: Path) -> dict[str, Any]:
        conflict = await self._precheck(dest, expected)
        if conflict is not None:
            return {"type": "CLONE_RESULT", **base, "status": "failed", "path": str(dest),
                    "category": DESTINATION_CONFLICT, "message": conflict}
        if is_clone(dest):
            logger.info("Clone %s: %s already is a clone of %s", base["request_id"], dest, expected)
            return {"type": "CLONE_RESULT", **base, "status": "success", "cloned": False, "path": str(dest)}

        temp = self.root_dir / f"{TEMP_PREFIX}{dest.name}-{base['request_id']}"
        if temp.exists() or temp.is_symlink():
            # Not created by this clone: never removed here (RNF-03).
            return self._failed(base, dest, Failure(
                DESTINATION_CONFLICT,
                f"A pasta temporária {temp} já existe e não foi criada por este clone. Remova-a e clone de novo.",
            ))
        # From here on, whatever is at `temp` was created by this clone, and only it is removed on a failure (RF-17).
        # The marker goes first, so even a crash right after the mkdir leaves the trail for the next start (D7).
        marker = self._marker_path(base["request_id"])
        if marker is not None:
            try:
                self._write_marker(marker, base["request_id"], base["repository_id"], temp)
            except OSError as exc:
                return self._failed(base, dest, Failure(
                    OTHER, f"Não foi possível registrar o clone em andamento em {marker}: {exc}. Nenhuma pasta foi criada."
                ))
        try:
            self.root_dir.mkdir(parents=True, exist_ok=True)
            for attempt in range(1, MAX_ATTEMPTS + 1):
                logger.info("Clone %s: attempt %d of %d", base["request_id"], attempt, MAX_ATTEMPTS)
                code, tail = await self._git_clone(base, repo_url, temp)
                if code == 0:
                    break
                failure = classify_failure(code, "\n".join(tail))
                logger.warning(
                    "Clone %s: attempt %d failed (%s, git exit code %d)", base["request_id"], attempt, failure.category, code
                )
                await self._remove(temp)
                if not failure.retryable or attempt == MAX_ATTEMPTS:
                    return self._failed(base, dest, failure)
                logger.info("Clone %s: network failure, trying again in %.0f s", base["request_id"], self.retry_delay)
                await asyncio.sleep(self.retry_delay)
            self._move(temp, dest)
        except OSError as exc:
            return self._failed(base, dest, classify_failure(None, f"Não foi possível concluir o clone em {dest}: {exc}"))
        finally:
            await self._remove(temp)
            self._remove_marker(marker, temp)
        return {"type": "CLONE_RESULT", **base, "status": "success", "cloned": True, "path": str(dest)}

    @staticmethod
    def _move(temp: Path, dest: Path) -> None:
        """Puts the complete clone in place; an empty `dest` the user had is given back if the rename fails."""
        emptied = dest.is_dir()
        if emptied:
            dest.rmdir()  # empty, as the pre-check found it; os.rename would refuse it on some systems
        try:
            os.rename(temp, dest)
        except OSError:
            if emptied and not dest.exists():
                with contextlib.suppress(OSError):
                    dest.mkdir()
            raise

    @staticmethod
    async def _remove(temp: Path) -> None:
        if temp.exists() or temp.is_symlink():
            await asyncio.to_thread(shutil.rmtree, temp, True)

    @staticmethod
    def _failed(base: dict[str, Any], dest: Path, failure: Failure) -> dict[str, Any]:
        return {"type": "CLONE_RESULT", **base, "status": "failed", "path": str(dest),
                "category": failure.category, "message": failure.message}

    @staticmethod
    async def _precheck(dest: Path, expected: str) -> str | None:
        """Why the destination cannot take the clone, telling the user what to do; None when it can (or
        already is the clone). The folder is never changed here (RF-13)."""
        if is_clone(dest):
            remote = await git.remote_url(dest)
            if remote is not None and normalize_remote(remote) == expected:
                return None
            return (
                f"A pasta {dest} já existe e é um clone de {remote or 'nenhum origin'}, não de {expected}. "
                "Renomeie ou mova essa pasta e clone de novo."
            )
        if dest.is_dir() and not any(dest.iterdir()):
            return None
        if dest.exists() or dest.is_symlink():
            return (
                f"A pasta {dest} já existe, não está vazia e não é um clone do git (origin: nenhum). "
                "Renomeie ou mova essa pasta e clone de novo."
            )
        return None

    async def _git_clone(self, base: dict[str, Any], repo_url: str, temp: Path) -> tuple[int, list[str]]:
        """Runs git clone into `temp`, sending its progress; returns the exit code and the last lines."""
        process = await asyncio.create_subprocess_exec(
            "git", "clone", "--filter=blob:none", "--progress", repo_url, str(temp),
            cwd=self.root_dir,
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.PIPE,
            # Never wait for a password on a terminal nobody watches: a missing credential fails the clone.
            env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
            start_new_session=True,
        )
        assert process.stderr is not None
        tail: collections.deque[str] = collections.deque(maxlen=ERROR_TAIL_LINES)
        throttle = ProgressThrottle()
        pending = ""
        try:
            while chunk := await process.stderr.read(4096):
                *lines, pending = _LINE_BREAK.split(pending + chunk.decode(errors="replace"))
                for line in lines:
                    await self._line(base, line, tail, throttle)
            if pending:
                await self._line(base, pending, tail, throttle)
            return await process.wait(), list(tail)
        except asyncio.CancelledError:
            await terminate(process)
            raise

    async def _line(
        self, base: dict[str, Any], line: str, tail: collections.deque[str], throttle: ProgressThrottle
    ) -> None:
        progress = parse_progress(line)
        if progress is None:
            if line.strip():
                tail.append(line.strip())
            return
        if throttle.ready():
            phase, percent = progress
            await self.send({"type": "CLONE_PROGRESS", **base, "phase": phase, "percent": percent})
