"""Local Runner machines (epic 07dacfbb): token authentication, registration and the projects they serve.

A machine authenticates with its owner's runner-scoped personal access token (D3); one `runners` row per
token, reused on every reconnect so its `max_parallel` survives (D4). The projects it serves are the ones
whose repository the runner found under its root folder (`repos`, D17).
"""

import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Project, Runner, TokenScope
from app.models.mixins import utcnow
from app.schemas.ws_messages import RunnerRegister
from app.services import personal_tokens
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


async def served_projects(session: AsyncSession, repos: Iterable[str]) -> frozenset[uuid.UUID]:
    """Projects whose repository is among `repos`. Whether the owner may run them is checked at dispatch."""
    wanted = {slug for slug in map(repo_slug, repos) if slug is not None}
    if not wanted:
        return frozenset()
    rows = await session.execute(select(Project.id, Project.repo_url))
    return frozenset(project_id for project_id, url in rows if repo_slug(url) in wanted)


def _system_info(info: dict[str, Any], repos: Iterable[str], projects: Iterable[uuid.UUID]) -> dict[str, Any]:
    return {**info, "repos": sorted(set(repos)), "projects": sorted(str(p) for p in projects)}


async def register(
    session: AsyncSession, auth: RunnerAuth, msg: RunnerRegister, projects: frozenset[uuid.UUID]
) -> Runner:
    """Creates the machine's row on its first connection, or reuses it (keeping `max_parallel`); marks it online."""
    runner = await session.scalar(select(Runner).where(Runner.token_id == auth.token_id))
    if runner is None:
        runner = Runner(owner_id=auth.owner_id, token_id=auth.token_id, name=msg.runner_name)
        session.add(runner)
    runner.name = msg.runner_name
    runner.version = msg.version
    runner.system_info = _system_info(msg.system_info, msg.repos, projects)
    runner.online = True
    runner.last_seen_at = utcnow()
    await session.commit()
    return runner


async def set_repos(
    session: AsyncSession, runner_id: uuid.UUID, repos: list[str], projects: frozenset[uuid.UUID]
) -> None:
    """RUNNER_REPOS: keeps the reported repositories and served projects in `system_info`."""
    runner = await session.get(Runner, runner_id)
    if runner is None:
        return
    runner.system_info = _system_info(runner.system_info, repos, projects)
    runner.last_seen_at = utcnow()
    await session.commit()


async def mark_offline(session: AsyncSession, runner_id: uuid.UUID) -> None:
    runner = await session.get(Runner, runner_id)
    if runner is not None:
        runner.online = False
        runner.last_seen_at = utcnow()
        await session.commit()
