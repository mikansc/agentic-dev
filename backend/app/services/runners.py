"""Local Runner machines (epic 07dacfbb): token authentication, registration and the projects they serve.

A machine authenticates with its owner's runner-scoped personal access token (D3); one `runners` row per
token, reused on every reconnect so its `max_parallel` survives (D4). The projects it serves are the ones
whose repository the runner found under its root folder (`repos`, D17).
"""

import time
import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.harnesses import HARNESS_REGISTRY, cli_harnesses
from app.models import ModelCatalogEntry, Project, ProjectRepository, Runner, RunnerRepoStat, TokenScope
from app.models.enums import ModelHarness
from app.models.mixins import utcnow
from app.schemas.runner import (
    RunnerClone,
    RunnerCloneProject,
    RunnerProject,
    RunnerRead,
    RunnerRemovedClone,
    RunnerRemovedProject,
)
from app.schemas.ws_messages import RunnerRegister
from app.services import personal_tokens
from app.services.connection_manager import CLONE_DELETE_PROTOCOL_VERSION, RunnerConnection
from app.services.errors import NotFoundError
from app.services.repo_access import parse_repo_url


@dataclass(frozen=True)
class RunnerAuth:
    """Who a runner token belongs to."""

    owner_id: uuid.UUID
    token_id: uuid.UUID


async def authenticate(session: AsyncSession, raw: str) -> RunnerAuth | None:
    """The owner of an active runner-scoped token; None for any other token (read/write included)."""
    found = await personal_tokens.authenticate(session, raw)
    if found is None:
        return None
    token, owner = found
    if token.scope != TokenScope.RUNNER:
        return None
    await personal_tokens.touch_last_used(session, token)
    return RunnerAuth(owner_id=owner.id, token_id=token.id)


def repo_slug(value: str) -> str | None:
    """`owner/repo` in lower case, from a project URL or a slug the runner sent; None when unusable."""
    text = value.strip()
    if "://" in text or text.startswith("git@"):
        try:
            owner, repo = parse_repo_url(text)
        except ValueError:
            return None
    else:
        owner, _, repo = text.strip("/").partition("/")
        repo = repo.removesuffix(".git")
    if not owner or not repo or "/" in repo:
        return None
    return f"{owner}/{repo}".lower()


async def served_repositories(
    session: AsyncSession, repos: Iterable[str]
) -> tuple[frozenset[uuid.UUID], frozenset[uuid.UUID]]:
    """Active repository links and their projects matching `repos` (D3)."""
    wanted = {slug for slug in map(repo_slug, repos) if slug is not None}
    if not wanted:
        return frozenset(), frozenset()
    rows = await session.execute(
        select(ProjectRepository.id, ProjectRepository.project_id).where(
            ProjectRepository.unlinked_at.is_(None),
            ProjectRepository.repo_slug.in_(wanted),
        )
    )
    repo_ids: set[uuid.UUID] = set()
    project_ids: set[uuid.UUID] = set()
    for repo_id, project_id in rows:
        repo_ids.add(repo_id)
        project_ids.add(project_id)
    return frozenset(repo_ids), frozenset(project_ids)


async def served_projects(session: AsyncSession, repos: Iterable[str]) -> frozenset[uuid.UUID]:
    """Projects whose repository is among `repos`. Whether the owner may run them is checked at dispatch."""
    _, project_ids = await served_repositories(session, repos)
    return project_ids


def normalize_harnesses(raw: Iterable[str] | None, *, protocol_version: int) -> list[str]:
    """Normalize reported CLI harnesses: v9 (or omitted) defaults to `['claude']`; v10+ filters to CLI harnesses."""
    if protocol_version < 10 or raw is None:
        return [ModelHarness.CLAUDE.value]
    allowed = cli_harnesses()
    return sorted({str(item) for item in raw if str(item) in allowed})


def stored_harnesses(runner: Runner) -> list[str]:
    """CLI harnesses reported by the machine (kept in `system_info`, defaulting legacy rows to `['claude']`)."""
    if "harnesses" not in runner.system_info:
        return [ModelHarness.CLAUDE.value]
    raw = runner.system_info.get("harnesses")
    if raw is None:
        return [ModelHarness.CLAUDE.value]
    allowed = cli_harnesses()
    return sorted({str(item) for item in raw if str(item) in allowed})


def _system_info(
    info: dict[str, Any],
    repos: Iterable[str],
    projects: Iterable[uuid.UUID],
    harnesses: Iterable[str] | None = None,
    repositories: Iterable[uuid.UUID] | None = None,
) -> dict[str, Any]:
    updated = {**info, "repos": sorted(set(repos)), "projects": sorted(str(p) for p in projects)}
    if repositories is not None:
        updated["repositories"] = sorted(str(r) for r in repositories)
    if harnesses is not None:
        updated["harnesses"] = sorted(set(harnesses))
    return updated


async def register(
    session: AsyncSession,
    auth: RunnerAuth,
    msg: RunnerRegister,
    projects: frozenset[uuid.UUID],
    harnesses: Iterable[str] | None = None,
    *,
    repositories: frozenset[uuid.UUID] | None = None,
) -> Runner:
    """Creates the machine's row on its first connection, or reuses it (keeping `max_parallel`); marks it online."""
    runner = await session.scalar(select(Runner).where(Runner.token_id == auth.token_id))
    if runner is None:
        runner = Runner(owner_id=auth.owner_id, token_id=auth.token_id, name=msg.runner_name)
        session.add(runner)
    resolved_harnesses = (
        list(harnesses)
        if harnesses is not None
        else normalize_harnesses(msg.harnesses, protocol_version=msg.protocol_version)
    )
    resolved_repositories = (
        repositories
        if repositories is not None
        else (await served_repositories(session, msg.repos))[0]
    )
    runner.name = msg.runner_name
    runner.version = msg.version
    runner.system_info = _system_info(
        msg.system_info, msg.repos, projects, resolved_harnesses, repositories=resolved_repositories
    )
    runner.online = True
    runner.last_seen_at = utcnow()
    await session.commit()
    return runner


async def set_repos(
    session: AsyncSession,
    runner_id: uuid.UUID,
    repos: list[str],
    projects: frozenset[uuid.UUID],
    *,
    harnesses: Iterable[str] | None = None,
    repositories: frozenset[uuid.UUID] | None = None,
) -> None:
    """RUNNER_REPOS: keeps the reported repositories, served projects and optional harnesses in `system_info`."""
    runner = await session.get(Runner, runner_id)
    if runner is None:
        return
    runner.system_info = _system_info(
        runner.system_info, repos, projects, harnesses, repositories=repositories
    )
    runner.last_seen_at = utcnow()
    await session.commit()


async def mark_offline(session: AsyncSession, runner_id: uuid.UUID) -> None:
    runner = await session.get(Runner, runner_id)
    if runner is not None:
        runner.online = False
        runner.last_seen_at = utcnow()
        await session.commit()


# ---------- the owner's view (/runner, D12) ----------


async def owned(session: AsyncSession, owner_id: uuid.UUID, runner_id: uuid.UUID) -> Runner:
    """The owner's machine; another user's is reported as missing, so its existence does not leak (D8)."""
    runner = await session.get(Runner, runner_id)
    if runner is None or runner.owner_id != owner_id:
        raise NotFoundError("Runner not found")
    return runner


def stored_projects(runner: Runner) -> set[uuid.UUID]:
    """Projects the machine served when it last reported its clones (kept in `system_info`)."""
    found: set[uuid.UUID] = set()
    for value in runner.system_info.get("projects", []):
        try:
            found.add(uuid.UUID(str(value)))
        except ValueError:
            continue
    return found


def stored_repositories(runner: Runner) -> set[uuid.UUID]:
    """Repository links the machine served when it last reported its clones (kept in `system_info`)."""
    raw = runner.system_info.get("repositories")
    if raw is None:
        return stored_projects(runner)
    found: set[uuid.UUID] = set()
    for value in raw:
        try:
            found.add(uuid.UUID(str(value)))
        except ValueError:
            continue
    return found


async def touch_last_used(session: AsyncSession, runner_id: uuid.UUID, repository_id: uuid.UUID) -> None:
    """Records that a job of the repository finished on the machine (D7): the activity in /runners/me."""
    now = utcnow()
    insert = postgresql.insert if session.get_bind().dialect.name == "postgresql" else sqlite.insert
    await session.execute(
        insert(RunnerRepoStat)
        .values(runner_id=runner_id, repository_id=repository_id, last_used_at=now)
        .on_conflict_do_update(index_elements=["runner_id", "repository_id"], set_={"last_used_at": now})
    )


def _repo_name(url: str) -> str | None:
    """`owner/repo` of the project's repository; None when the stored URL cannot be parsed."""
    try:
        owner, repo = parse_repo_url(url)
    except ValueError:
        return None
    return f"{owner}/{repo}"


def _last_activity(stat: RunnerRepoStat | None, project: Project) -> datetime:
    """When the project was last used on the machine (D7): the last finished job, then the project's own
    activity, then the last measurement."""
    if stat is not None and stat.last_used_at is not None:
        return stat.last_used_at
    if project.updated_at is not None:
        return project.updated_at
    if stat is not None and stat.measured_at is not None:
        return stat.measured_at
    return project.created_at


def unsupported_harnesses(protocol_version: int | None, catalog_harnesses: Iterable[str]) -> list[str]:
    """CLI tools with a catalog model that a machine at `protocol_version` cannot run yet (D16).

    Empty while the protocol is unknown (an offline machine), so only a live session is flagged."""
    if protocol_version is None:
        return []
    in_catalog = frozenset(catalog_harnesses)
    return [
        spec.id.value
        for spec in HARNESS_REGISTRY.values()
        if spec.kind == "cli" and spec.id.value in in_catalog and spec.min_protocol > protocol_version
    ]


async def read_runners(
    session: AsyncSession, owner_id: uuid.UUID, live: dict[uuid.UUID, RunnerConnection]
) -> list[RunnerRead]:
    """The owner's machines by name, with `live` (their sessions online, by runner id) for what only the
    session knows: the last heartbeat, the projects served now and the jobs running there.

    The disk and activity view comes from `runner_repo_stats`, loaded for every machine in a single query
    (D7). Online means a live session heard from within the heartbeat timeout (30 s by default, D14): the
    heartbeat monitor drops a silent one on its next tick, this keeps the answer right in between."""
    # Deferred: clones imports this module for the served projects, so a top-level import would cycle.
    from app.services.clones import known_clone_path, off_default_branch

    # CLI tools with at least one catalog model: the only ones an outdated machine is flagged for (D16).
    catalog_harnesses = set(await session.scalars(select(ModelCatalogEntry.harness).distinct()))
    runners = list(
        (await session.scalars(select(Runner).where(Runner.owner_id == owner_id).order_by(Runner.name, Runner.id))).all()
    )
    served = {r.id: live[r.id].repositories if r.id in live else stored_repositories(r) for r in runners}
    stats_by_repo: dict[tuple[uuid.UUID, uuid.UUID], RunnerRepoStat] = {}
    if runners:
        stat_rows = await session.scalars(
            select(RunnerRepoStat).where(RunnerRepoStat.runner_id.in_([r.id for r in runners]))
        )
        stats_by_repo = {(row.runner_id, row.repository_id): row for row in stat_rows}
    wanted_repos = (set().union(*served.values()) if served else set()) | {
        repo_id for _, repo_id in stats_by_repo
    }
    repos_by_id: dict[uuid.UUID, ProjectRepository] = {}
    projects_by_id: dict[uuid.UUID, Project] = {}
    if wanted_repos:
        link_rows = await session.scalars(
            select(ProjectRepository).where(ProjectRepository.id.in_(wanted_repos))
        )
        repos_by_id = {link.id: link for link in link_rows}
        wanted_projects = {link.project_id for link in repos_by_id.values()}
        if wanted_projects:
            project_rows = await session.scalars(select(Project).where(Project.id.in_(wanted_projects)))
            projects_by_id = {project.id: project for project in project_rows}
    stats: dict[tuple[uuid.UUID, uuid.UUID], RunnerRepoStat] = {}
    repositories_by_project: dict[uuid.UUID, ProjectRepository] = {}
    for (rid, repo_id), row in stats_by_repo.items():
        link = repos_by_id.get(repo_id)
        if link is None:
            continue
        stats.setdefault((rid, link.project_id), row)
        repositories_by_project.setdefault(link.project_id, link)
    for rid, repo_ids in served.items():
        for repo_id in repo_ids:
            link = repos_by_id.get(repo_id)
            if link is not None:
                repositories_by_project.setdefault(link.project_id, link)
    removed = {
        (runner_id, repos_by_id[repo_id].project_id)
        for (runner_id, repo_id), stat in stats_by_repo.items()
        if stat.removed_externally_at is not None and repo_id in repos_by_id
    }
    served_projects_map = {
        rid: {repos_by_id[repo_id].project_id for repo_id in repo_ids if repo_id in repos_by_id}
        for rid, repo_ids in served.items()
    }
    timeout = get_settings().heartbeat_timeout_seconds
    now = time.monotonic()
    result = []
    for runner in runners:
        conn = live.get(runner.id)
        silent = now - conn.last_seen if conn is not None else None
        online = silent is not None and silent <= timeout
        protocol_version = conn.protocol_version if conn is not None else None
        # A clone removed outside the platform is no longer cloned: it is listed apart (D6, D7).
        removed_ids = {pid for rid, pid in removed if rid == runner.id}
        cloned_ids = {pid for pid in served_projects_map[runner.id] if pid in projects_by_id} - removed_ids
        projects = sorted(
            (
                RunnerProject(
                    id=pid,
                    name=projects_by_id[pid].name,
                    repo_name=(
                        _repo_name(repositories_by_project[pid].repo_url)
                        if pid in repositories_by_project
                        else None
                    ),
                    path=known_clone_path(
                        runner, projects_by_id[pid], stats.get((runner.id, pid)), repositories_by_project.get(pid)
                    ),
                    size_bytes=stats[(runner.id, pid)].size_bytes if (runner.id, pid) in stats else None,
                    worktrees_size_bytes=(
                        stats[(runner.id, pid)].worktrees_size_bytes if (runner.id, pid) in stats else None
                    ),
                    measured_at=stats[(runner.id, pid)].measured_at if (runner.id, pid) in stats else None,
                    last_activity_at=_last_activity(stats.get((runner.id, pid)), projects_by_id[pid]),
                    dirty=stats[(runner.id, pid)].dirty if (runner.id, pid) in stats else None,
                    branch=stats[(runner.id, pid)].branch if (runner.id, pid) in stats else None,
                    off_default_branch=off_default_branch(
                        stats.get((runner.id, pid)), projects_by_id[pid], repositories_by_project.get(pid)
                    ),
                    can_delete=(
                        online
                        and protocol_version is not None
                        and protocol_version >= CLONE_DELETE_PROTOCOL_VERSION
                    ),
                )
                for pid in cloned_ids
            ),
            key=lambda p: (p.name.lower(), p.id),
        )
        removed_projects: list[RunnerRemovedProject] = []
        for pid in removed_ids:
            project = projects_by_id.get(pid)
            stat = stats.get((runner.id, pid))
            if project is None or stat is None or stat.removed_externally_at is None:
                continue
            removed_projects.append(
                RunnerRemovedProject(
                    id=pid,
                    name=project.name,
                    path=known_clone_path(
                        runner, project, stat, repositories_by_project.get(pid)
                    ),
                    removed_externally_at=stat.removed_externally_at,
                    removal_reason=stat.removal_reason,
                )
            )
        removed_projects.sort(key=lambda p: (p.name.lower(), p.id))
        clones_by_slug: dict[str, RunnerClone] = {}
        removed_by_slug: dict[str, RunnerRemovedClone] = {}
        seen_slug_sizes: dict[str, int] = {}
        for repo_id in sorted(served[runner.id]):
            link = repos_by_id.get(repo_id)
            if link is None:
                continue
            project = projects_by_id.get(link.project_id)
            if project is None:
                continue
            stat = stats_by_repo.get((runner.id, repo_id))
            if stat is not None and stat.removed_externally_at is not None:
                continue
            slug = link.repo_slug
            item_project = RunnerCloneProject(
                id=project.id,
                name=project.name,
                repository_id=link.id,
                label=link.label,
                unlinked=link.unlinked_at is not None,
                off_default_branch=off_default_branch(stat, project, link),
            )
            if slug not in clones_by_slug:
                clones_by_slug[slug] = RunnerClone(
                    repo_name=_repo_name(link.repo_url) or slug,
                    path=known_clone_path(runner, project, stat, link),
                    size_bytes=stat.size_bytes if stat is not None else None,
                    worktrees_size_bytes=stat.worktrees_size_bytes if stat is not None else None,
                    measured_at=stat.measured_at if stat is not None else None,
                    last_activity_at=_last_activity(stat, project),
                    dirty=stat.dirty if stat is not None else None,
                    branch=stat.branch if stat is not None else None,
                    off_default_branch=item_project.off_default_branch,
                    can_delete=(
                        online
                        and protocol_version is not None
                        and protocol_version >= CLONE_DELETE_PROTOCOL_VERSION
                    ),
                    projects=[item_project],
                )
            else:
                existing_clone = clones_by_slug[slug]
                existing_clone.projects.append(item_project)
                if item_project.off_default_branch:
                    existing_clone.off_default_branch = True
                if existing_clone.size_bytes is None and stat is not None and stat.size_bytes is not None:
                    existing_clone.size_bytes = stat.size_bytes
            if stat is not None and stat.size_bytes is not None:
                seen_slug_sizes.setdefault(slug, stat.size_bytes)

        for (rid, repo_id), stat in stats_by_repo.items():
            if rid != runner.id or stat.removed_externally_at is None:
                continue
            link = repos_by_id.get(repo_id)
            project = projects_by_id.get(link.project_id) if link is not None else None
            if link is None or project is None:
                continue
            slug = link.repo_slug
            item_project = RunnerCloneProject(
                id=project.id,
                name=project.name,
                repository_id=link.id,
                label=link.label,
                unlinked=link.unlinked_at is not None,
            )
            if slug not in removed_by_slug:
                removed_by_slug[slug] = RunnerRemovedClone(
                    repo_name=_repo_name(link.repo_url) or slug,
                    path=known_clone_path(runner, project, stat, link),
                    removed_externally_at=stat.removed_externally_at,
                    removal_reason=stat.removal_reason,
                    projects=[item_project],
                )
            else:
                removed_by_slug[slug].projects.append(item_project)

        total_size_bytes = sum(seen_slug_sizes.values())
        clones = sorted(clones_by_slug.values(), key=lambda c: c.repo_name.lower())
        removed_clones = sorted(removed_by_slug.values(), key=lambda c: c.repo_name.lower())
        result.append(
            RunnerRead(
                id=runner.id,
                name=runner.name,
                online=online,
                version=runner.version,
                last_seen_at=utcnow() - timedelta(seconds=silent) if silent is not None else runner.last_seen_at,
                projects=projects,
                clones=clones,
                max_parallel=conn.max_parallel if conn is not None else runner.max_parallel,
                active_jobs=conn.slot_jobs if conn is not None else 0,
                harnesses=sorted(conn.harnesses) if conn is not None else stored_harnesses(runner),
                total_size_bytes=total_size_bytes,
                protocol_version=protocol_version,
                unsupported_harnesses=unsupported_harnesses(protocol_version, catalog_harnesses),
                removed_projects=removed_projects,
                removed_clones=removed_clones,
            )
        )
    return result


async def set_max_parallel(session: AsyncSession, owner_id: uuid.UUID, runner_id: uuid.UUID, value: int) -> Runner:
    """Keeps the owner's new limit for the machine (1..8, D6); the caller applies it to the live session."""
    runner = await owned(session, owner_id, runner_id)
    runner.max_parallel = value
    await session.commit()
    return runner
