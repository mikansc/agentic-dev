import uuid
from typing import Any, Literal
from datetime import datetime

from sqlalchemy import ColumnElement, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.agent_actions import get_catalog
from app.core.harnesses import get_harness
from app.models import (
    PROJECT_SCOPE_TARGETS,
    Agent,
    AgentRun,
    AgentTag,
    BoardColumn,
    KanbanBoard,
    ModelCatalogEntry,
    PipelineScope,
    PipelineStep,
    Project,
    agent_tag_links,
)
from app.models.agent import EXECUTION_FIELDS
from app.schemas.agent_tags import normalize_tag_name
from app.schemas.context_manifest import ContextManifest
from app.schemas.agents import AgentCreate, AgentDetail, AgentRead, AgentUpdate, Usage
from app.services.errors import ConflictError, ManifestBreaksChainError, NotFoundError, ValidationFailed

AgentScopeFilter = Literal["all", "project", "global"]
AgentTagMode = Literal["and", "or"]


def _agent_matches_query(agent: Agent, needle: str) -> bool:
    """Case- and accent-insensitive match restricted to name, description, model label and skills."""
    model_label = agent.model.title if agent.model is not None else "modelo padrão"
    fields = [agent.name, agent.description, model_label, *agent.skills]
    return any(needle in normalize_tag_name(field) for field in fields)


async def list_agents(
    session: AsyncSession,
    project_id: uuid.UUID,
    *,
    scope: AgentScopeFilter = "all",
    q: str | None = None,
    tag_ids: list[uuid.UUID] | None = None,
    tag_mode: AgentTagMode = "and",
    untagged: bool = False,
) -> list[AgentRead]:
    unique_tag_ids = list(dict.fromkeys(tag_ids or []))
    if untagged and unique_tag_ids:
        raise ValidationFailed(
            "Cannot combine untagged with tag_ids",
            errors=[{"loc": ["query", "untagged"], "msg": "cannot be combined with tag_ids"}],
        )

    counts = dict(
        (
            await session.execute(
                select(PipelineStep.agent_id, func.count())
                .where(PipelineStep.project_id == project_id)
                .group_by(PipelineStep.agent_id)
            )
        ).all()
    )

    conditions: list[ColumnElement[bool]] = []
    if scope == "project":
        conditions.append(Agent.project_id == project_id)
    elif scope == "global":
        conditions.append(Agent.project_id.is_(None))
    else:
        conditions.append(or_(Agent.project_id == project_id, Agent.project_id.is_(None)))

    if untagged:
        conditions.append(~Agent.tags.any())
    elif unique_tag_ids:
        if tag_mode == "or":
            conditions.append(Agent.tags.any(AgentTag.id.in_(unique_tag_ids)))
        else:
            matching_ids = (
                select(agent_tag_links.c.agent_id)
                .where(agent_tag_links.c.tag_id.in_(unique_tag_ids))
                .group_by(agent_tag_links.c.agent_id)
                .having(func.count(func.distinct(agent_tag_links.c.tag_id)) == len(unique_tag_ids))
            )
            conditions.append(Agent.id.in_(matching_ids))

    agents = (
        await session.scalars(
            select(Agent)
            .where(*conditions)
            .order_by(func.lower(Agent.name), Agent.name, Agent.project_id.is_not(None))
        )
    ).all()

    needle = normalize_tag_name(q) if q is not None else ""
    if needle:
        agents = [a for a in agents if _agent_matches_query(a, needle)]

    return [AgentRead.model_validate(a).model_copy(update={"usage_count": counts.get(a.id, 0)}) for a in agents]


# Display name of each project-level pipeline in an agent's usages.
PIPELINE_LABELS = {
    PipelineScope.DISCOVER: "Discover",
    PipelineScope.TECHNICAL: "Refinamento técnico",
    PipelineScope.CARD_GENERATION: "Geração de cards",
}


async def get_agent(session: AsyncSession, project_id: uuid.UUID, agent_id: uuid.UUID) -> Agent:
    agent = await session.get(Agent, agent_id)
    if agent is None or (agent.project_id is not None and agent.project_id != project_id):
        raise NotFoundError("Agent not found")
    return agent


async def usages_for(
    session: AsyncSession,
    agent_id: uuid.UUID,
    *,
    current_project_id: uuid.UUID | None = None,
) -> list[Usage]:
    steps = (await session.scalars(select(PipelineStep).where(PipelineStep.agent_id == agent_id))).all()
    if not steps:
        return []
    project_ids = list({s.project_id for s in steps})
    projects = {
        p.id: p
        for p in (await session.scalars(select(Project).where(Project.id.in_(project_ids)))).all()
    }
    boards = {
        b.id: b
        for b in (
            await session.scalars(
                select(KanbanBoard)
                .where(KanbanBoard.project_id.in_(project_ids))
                .order_by(KanbanBoard.is_default.desc(), KanbanBoard.created_at, KanbanBoard.id)
            )
        ).all()
    }
    columns = (
        {
            (c.board_id, c.key): c
            for c in (
                await session.scalars(select(BoardColumn).where(BoardColumn.board_id.in_(list(boards))))
            ).all()
        }
        if boards
        else {}
    )
    board_rank = {board_id: i for i, board_id in enumerate(boards)}
    scope_rank = {scope: i for i, scope in enumerate(PROJECT_SCOPE_TARGETS)}

    def project_name_of(project_id: uuid.UUID) -> str:
        project = projects.get(project_id)
        return project.name if project is not None else str(project_id)

    def usage(s: PipelineStep) -> Usage:
        pname = project_name_of(s.project_id)
        if s.scope != PipelineScope.COLUMN or s.board_id is None:
            return Usage(
                project_id=s.project_id,
                project_name=pname,
                scope=s.scope,
                target=s.target,
                target_name=PIPELINE_LABELS.get(s.scope, s.target),
                position=s.position,
            )
        board = boards[s.board_id]
        column = columns.get((s.board_id, s.target))
        return Usage(
            project_id=s.project_id,
            project_name=pname,
            scope=s.scope,
            target=s.target,
            target_name=column.name if column is not None else s.target,
            position=s.position,
            board_id=board.id,
            board_prefix=board.prefix,
            board_name=board.name,
        )

    def order(s: PipelineStep) -> tuple[int, str, str, str, int, int, int, int]:
        # Current project first (when provided), then alphabetically by project name, then lifecycle order.
        pname = project_name_of(s.project_id)
        project_priority = 0 if current_project_id is not None and s.project_id == current_project_id else 1
        project_key = (project_priority, pname.lower(), pname, str(s.project_id))
        if s.scope != PipelineScope.COLUMN or s.board_id is None:
            return (*project_key, 0, scope_rank.get(s.scope, len(scope_rank)), 0, s.position)
        column = columns.get((s.board_id, s.target))
        return (*project_key, 1, board_rank.get(s.board_id, len(board_rank)), column.position if column else 0, s.position)

    return [usage(s) for s in sorted(steps, key=order)]


# Runs scanned, newest first, to find the latest one of the agent's current version.
SKILLS_NOT_FOUND_SCAN = 20


async def skills_not_found_for(session: AsyncSession, agent: Agent, project_id: uuid.UUID) -> list[str]:
    """Skills the latest run of `agent` (current version, in `project_id`) warned as `skill_not_found`.

    The version is compared in Python, as a JSON filter on `agent_snapshot` is not portable between SQLite and
    PostgreSQL. A newer run without the warning clears it; a run of an older version never counts (D11).
    """
    runs = await session.scalars(
        select(AgentRun)
        .where(AgentRun.agent_id == agent.id, AgentRun.project_id == project_id)
        .order_by(AgentRun.created_at.desc(), AgentRun.id.desc())
        .limit(SKILLS_NOT_FOUND_SCAN)
    )
    for run in runs:
        if (run.agent_snapshot or {}).get("version") != agent.version:
            continue
        names = [w.get("detail", "") for w in run.warnings or [] if w.get("code") == "skill_not_found"]
        return list(dict.fromkeys(n for n in names if n))
    return []


async def to_detail(session: AsyncSession, agent: Agent, project_id: uuid.UUID) -> AgentDetail:
    usages = await usages_for(session, agent.id, current_project_id=project_id)
    usage_count = sum(1 for u in usages if u.project_id == project_id)
    missing = await skills_not_found_for(session, agent, project_id)
    from app.services import context_validation  # late: it uses `usages_for` from here

    warnings = await context_validation.warnings_for_agent(session, agent, usages)
    return AgentDetail.model_validate(agent).model_copy(
        update={"usages": usages, "usage_count": usage_count, "skills_not_found": missing, "warnings": warnings}
    )


async def _ensure_name_free(
    session: AsyncSession, project_id: uuid.UUID | None, name: str, exclude: uuid.UUID | None = None
) -> None:
    scope_filter = Agent.project_id.is_(None) if project_id is None else Agent.project_id == project_id
    query = select(Agent.id).where(scope_filter, Agent.name == name)
    if exclude is not None:
        query = query.where(Agent.id != exclude)
    if await session.scalar(query) is not None:
        raise ConflictError("Agent name already in use")


async def _commit_or_conflict(session: AsyncSession) -> None:
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise ConflictError("Agent name already in use") from exc


def _normalize_command(value: str | None) -> str | None:
    if value is None:
        return None
    return value if value.strip() else None


async def _find_model(
    session: AsyncSession, model_id: uuid.UUID | None, *, field: str = "model_id"
) -> ModelCatalogEntry | None:
    """The catalog entry an agent write references; `None` (the default model) needs no lookup."""
    if model_id is None:
        return None
    entry = await session.get(ModelCatalogEntry, model_id)
    if entry is None:
        raise ValidationFailed("Unknown model", errors=[{"loc": ["body", field], "msg": "model not found"}])
    if get_harness(entry.harness).kind != "cli":
        raise ValidationFailed(
            "Incompatible model harness",
            errors=[{"loc": ["body", field], "msg": "model harness is not compatible with CLI agents"}],
        )
    return entry


def _validate_effort(entry: ModelCatalogEntry | None, effort: str | None, *, field: str = "effort") -> None:
    """The effort is valid only among the model's levels: an agent without a model has no effort (D10/D13)."""
    if effort is None:
        return
    if entry is None:
        raise ValidationFailed(
            "Effort requires a model",
            errors=[{"loc": ["body", field], "msg": "effort requires a model"}],
        )
    if effort not in (entry.available_efforts or []):
        raise ValidationFailed(
            "Unsupported effort level",
            errors=[{"loc": ["body", field], "msg": f"unsupported effort level: {effort}"}],
        )


def _validate_fallback_against_primary(
    model_id: uuid.UUID | None, fallback_model_id: uuid.UUID | None
) -> None:
    if model_id is not None and fallback_model_id is not None and model_id == fallback_model_id:
        raise ValidationFailed(
            "Fallback model must differ from primary model",
            errors=[{"loc": ["body", "fallback_model_id"], "msg": "fallback model must differ from primary model"}],
        )


def _validate_actions(actions: list[str]) -> None:
    """Each name must be a selectable action of the catalog: one error per name, located at its index (D10)."""
    catalog = get_catalog()
    selectable, blocked = catalog.selectable, catalog.blocked_names
    errors = []
    for index, name in enumerate(actions):
        if name in selectable:
            continue
        kind = "blocked" if name in blocked else "unknown"
        errors.append({"loc": ["body", "actions", index], "msg": f"{kind} action: {name}"})
    if errors:
        raise ValidationFailed("Invalid actions", errors=errors)


def _normalize_declined(declined: list[str], actions: list[str]) -> list[str]:
    """Declined actions as stored: selectable names only, none already selected, no repeats, sorted (D1).

    Never an error: a stale or hand-edited list is cleaned silently."""
    selectable = get_catalog().selectable
    return sorted({n for n in declined if n in selectable} - set(actions))


def _execution_field_changed(agent: Agent, key: str, value: Any) -> bool:
    """Whether setting `key` to `value` alters what the runner executes; `actions` is compared as a set (D3)."""
    if key not in EXECUTION_FIELDS:
        return False
    current = getattr(agent, key)
    if key == "actions":
        return set(current) != set(value)
    return bool(current != value)


async def _find_tags(session: AsyncSession, tag_ids: list[uuid.UUID]) -> list[AgentTag]:
    """The catalog tags of `tag_ids`; each unknown id is an error located at its index (epic b88e5fc2, D4)."""
    if not tag_ids:
        return []
    found = {t.id: t for t in (await session.scalars(select(AgentTag).where(AgentTag.id.in_(tag_ids)))).all()}
    errors = [
        {"loc": ["body", "tag_ids", index], "msg": f"tag not found: {tag_id}"}
        for index, tag_id in enumerate(tag_ids)
        if tag_id not in found
    ]
    if errors:
        raise ValidationFailed("Unknown tags", errors=errors)
    # Alphabetical like the relationship's order_by, as the loaded collection keeps the assigned order.
    return sorted(found.values(), key=lambda t: (t.name_key, t.name, t.id))


async def create_agent(session: AsyncSession, project_id: uuid.UUID, data: AgentCreate) -> Agent:
    target_project_id = None if data.is_global else project_id
    await _ensure_name_free(session, target_project_id, data.name)
    command = _normalize_command(data.command)
    _validate_actions(data.actions)
    entry = await _find_model(session, data.model_id)
    _validate_effort(entry, data.effort)
    if command is not None:
        if data.fallback_model_id is not None:
            raise ValidationFailed(
                "Fallback model cannot be used with a custom command",
                errors=[
                    {"loc": ["body", "fallback_model_id"], "msg": "fallback model cannot be used with a custom command"}
                ],
            )
        if data.fallback_effort is not None:
            raise ValidationFailed(
                "Fallback effort cannot be used with a custom command",
                errors=[
                    {"loc": ["body", "fallback_effort"], "msg": "fallback effort cannot be used with a custom command"}
                ],
            )
    fallback_entry = await _find_model(session, data.fallback_model_id, field="fallback_model_id")
    _validate_effort(fallback_entry, data.fallback_effort, field="fallback_effort")
    _validate_fallback_against_primary(data.model_id, data.fallback_model_id)
    tags = await _find_tags(session, data.tag_ids)
    payload = data.model_dump(exclude={"is_global", "tag_ids", "context_manifest"})
    payload["command"] = command
    payload["declined_actions"] = _normalize_declined(data.declined_actions, data.actions)
    payload["context_manifest"] = (data.context_manifest or ContextManifest()).model_dump(mode="json")
    agent = Agent(
        project_id=target_project_id, version=1, model=entry, fallback_model=fallback_entry, tags=tags, **payload
    )
    session.add(agent)
    await _commit_or_conflict(session)
    return agent


async def update_agent(session: AsyncSession, agent: Agent, data: AgentUpdate) -> Agent:
    changes = data.model_dump(exclude_unset=True)
    is_global = changes.pop("is_global", None)
    tag_ids = changes.pop("tag_ids", None)
    new_tags = await _find_tags(session, tag_ids) if tag_ids is not None else None
    if is_global is False and agent.is_global:
        raise ValidationFailed(
            "Global agents cannot be demoted to project-scoped",
            errors=[{"loc": ["body", "is_global"], "msg": "global agents cannot be demoted to project-scoped"}],
        )
    promoting = is_global is True and not agent.is_global
    # `None` is meaningful only for the nullable fields; ignore it for the required ones.
    nullable = ("model_id", "command", "effort", "fallback_model_id", "fallback_effort")
    changes = {k: v for k, v in changes.items() if v is not None or k in nullable}
    if "command" in changes:
        changes["command"] = _normalize_command(changes["command"])
    if "actions" in changes:
        _validate_actions(changes["actions"])
    if "actions" in changes or "declined_actions" in changes:
        # Renormalized against the effective selection, so a new selection never keeps a declined action (D1).
        changes["declined_actions"] = _normalize_declined(
            changes.get("declined_actions", agent.declined_actions or []), changes.get("actions", agent.actions)
        )
    if "context_manifest" in changes:
        # Compared as stored JSON (defaults filled in), so an equivalent manifest does not bump the version (D16).
        manifest = ContextManifest.model_validate(changes["context_manifest"])
        changes["context_manifest"] = manifest.model_dump(mode="json")
        if changes["context_manifest"] != agent.context_manifest:
            from app.services import context_validation  # late: it uses `usages_for` from here

            broken = await context_validation.chains_broken_by(session, agent, manifest)
            if broken:
                raise ManifestBreaksChainError(
                    "O manifesto quebraria cadeias em uso. Ajuste ou remova o agente dessas colunas antes de editar.",
                    usages=[u.model_dump(mode="json") for u in broken],
                )
    target_project_id = None if promoting else agent.project_id
    final_name = changes.get("name", agent.name)
    if promoting or ("name" in changes and changes["name"] != agent.name):
        await _ensure_name_free(session, target_project_id, final_name, exclude=agent.id)

    effective_command = changes["command"] if "command" in changes else _normalize_command(agent.command)
    if effective_command is not None:
        if changes.get("fallback_model_id") is not None:
            raise ValidationFailed(
                "Fallback model cannot be used with a custom command",
                errors=[
                    {"loc": ["body", "fallback_model_id"], "msg": "fallback model cannot be used with a custom command"}
                ],
            )
        if changes.get("fallback_effort") is not None:
            raise ValidationFailed(
                "Fallback effort cannot be used with a custom command",
                errors=[
                    {"loc": ["body", "fallback_effort"], "msg": "fallback effort cannot be used with a custom command"}
                ],
            )
        if agent.fallback_model_id is not None:
            changes["fallback_model_id"] = None
        if agent.fallback_effort is not None:
            changes["fallback_effort"] = None

    model_changed = "model_id" in changes and changes["model_id"] != agent.model_id
    new_model = await _find_model(session, changes["model_id"]) if "model_id" in changes else agent.model
    if "effort" in changes:
        # An explicit effort must be valid for the (possibly new) model; an invalid one is rejected (D12).
        _validate_effort(new_model, changes["effort"])
    elif model_changed and agent.effort is not None and (
        new_model is None or agent.effort not in (new_model.available_efforts or [])
    ):
        # Switching models drops an effort the new list no longer offers (a derived-field change, D12).
        changes["effort"] = None

    fallback_model_changed = "fallback_model_id" in changes and changes["fallback_model_id"] != agent.fallback_model_id
    new_fallback_model = (
        await _find_model(session, changes["fallback_model_id"], field="fallback_model_id")
        if "fallback_model_id" in changes
        else agent.fallback_model
    )
    if "fallback_effort" in changes:
        _validate_effort(new_fallback_model, changes["fallback_effort"], field="fallback_effort")
    elif fallback_model_changed and agent.fallback_effort is not None and (
        new_fallback_model is None or agent.fallback_effort not in (new_fallback_model.available_efforts or [])
    ):
        changes["fallback_effort"] = None

    effective_model_id = changes["model_id"] if "model_id" in changes else agent.model_id
    effective_fallback_model_id = (
        changes["fallback_model_id"] if "fallback_model_id" in changes else agent.fallback_model_id
    )
    _validate_fallback_against_primary(effective_model_id, effective_fallback_model_id)

    if any(_execution_field_changed(agent, k, v) for k, v in changes.items()):
        agent.version += 1
    # Assigning the relations too: the session does not expire on commit, so they would otherwise stay stale.
    if "model_id" in changes:
        agent.model = new_model
    if "fallback_model_id" in changes:
        agent.fallback_model = new_fallback_model
    for key, value in changes.items():
        setattr(agent, key, value)
    if new_tags is not None:
        agent.tags = new_tags
    if promoting:
        agent.project_id = None
        agent.project = None
    await _commit_or_conflict(session)
    return agent


async def delete_agent(session: AsyncSession, agent: Agent) -> None:
    usages = await usages_for(session, agent.id)
    if usages:
        raise ConflictError("Agent is used by pipelines", usages=[u.model_dump(mode="json") for u in usages])
    await session.delete(agent)
    await session.commit()


async def list_runs(session: AsyncSession, *conditions: ColumnElement[bool]) -> list[AgentRun]:
    """Runs grouped by job (most recent job first), steps in pipeline order within each job."""
    query = (
        select(AgentRun)
        .where(*conditions)
        .options(
            selectinload(AgentRun.usages),
            selectinload(AgentRun.consumed_handoff),
            # The context registry without its text (deferred), so the listing stays light (epic 04edd5a0, D9).
            selectinload(AgentRun.context),
        )
    )
    runs = (await session.scalars(query)).all()
    job_started: dict[uuid.UUID, datetime] = {}
    for run in runs:
        job_started[run.job_id] = min(job_started.get(run.job_id, run.created_at), run.created_at)
    return sorted(runs, key=lambda r: (-job_started[r.job_id].timestamp(), str(r.job_id), r.step_index))
