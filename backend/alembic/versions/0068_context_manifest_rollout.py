"""context_manifest_rollout: the single switch to per-agent manifests (epic 04edd5a0, D12; RF-18, RF-19, RNF-03)

Data migration, atomic with the deploy (runs at container start), on top of the additive schema of 0067. Its logic is
a frozen copy: this file never imports the app (same rule as 0063).

0. Window guard. The migration aborts with a clear message while a card is running (`task_cards.status = 'running'`
   or a `current_job_id`) or an agent run of a card is `running`. Queued cards (`queued`, `waiting_slot`,
   `waiting_clone`) do not block and are not touched: they dispatch on v23 after the deploy.
1. Manifest per use (agent, board, column, step), RF-18:
   (a) the last agent of a column that produces handoff delivers every default field;
   (b) agents of consuming columns read the card, the epic and the default fields of all producers;
   (c) a step with `chain_previous` reads `previous_step` and the agent right before it delivers every default field;
   (d) the agent named "PR writer" reads (card and handoff, no epic) and never delivers; (d) overrides (a) and (c),
       so a "PR writer" right before a `chain_previous` step keeps `produce = None`.
   A step no rule covers reads the card and the epic and no handoff field (`default_fields = []`).
   An agent with no column use gets the RF-02 default, only when its manifest is still NULL.
2. Agents with more than one distinct manifest across their uses keep the one with the most uses (tie: the oldest
   board, then column and step order). Every other manifest becomes a copy named `<name> — <board> / <column>` with
   the same scope (a global stays global), prompt, model, skills, actions, command, tags and flags, version 1. The
   pipeline steps of that use are repointed to the copy; chains keep working because they are those steps.
3. `agents.rollout_summary` of every converted or created agent receives the rollout note (`rollout = '0068'`); the
   0063 summary, when there is one, moves to `previous_summary`. When an agent with column uses already had a non-null
   `context_manifest`, the previous value is saved in `previous_manifest` for audit/manual rollback. The version goes
   up when the manifest changes.
4. `card_handoffs` (active and archived cards): `seq` follows `created_at` per card; authorship comes from the
   snapshot of the run (`agent_run_id`), remapped to the copy when its step was copied. Human versions and versions
   without a run go to the last agent of the column's pipeline, or to `agent_id = NULL` named "Coluna <key> (legado)".

Jobs already dispatched are not affected (the guard guarantees there are none). The legacy columns stay (0069 drops them).

Downgrade is best effort: it clears the handoff conversion, repoints the steps of the copies to their originals,
deletes the copies, resets the manifests of the converted agents to NULL and restores the previous summaries. The
official way back after 0069 is to adjust manifests (RNF-07).

Revision ID: 0068
Revises: 0067
Create Date: 2026-12-29
"""

import uuid
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any, NamedTuple

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0068"
down_revision: str | None = "0067"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

JSON_TYPE = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")

ROLLOUT_ID = "0068"
PR_WRITER_NAME = "PR writer"
NAME_MAX = 200
# Frozen copy of the default fields of `app.schemas.context_manifest` (RF-02).
DEFAULT_FIELDS: tuple[str, ...] = ("summary", "decisions", "pending", "risks", "refs")
USES_IN_SUMMARY = 20
LEGACY_AUTHOR = "Coluna {key} (legado)"

agents = sa.table(
    "agents",
    sa.column("id", sa.Uuid()),
    sa.column("project_id", sa.Uuid()),
    sa.column("name", sa.String()),
    sa.column("description", sa.Text()),
    sa.column("model_id", sa.Uuid()),
    sa.column("prompt", sa.Text()),
    sa.column("skills", JSON_TYPE),
    sa.column("actions", JSON_TYPE),
    sa.column("rollout_summary", JSON_TYPE),
    sa.column("command", sa.Text()),
    sa.column("can_write", sa.Boolean()),
    sa.column("effort", sa.String()),
    sa.column("fallback_model_id", sa.Uuid()),
    sa.column("fallback_effort", sa.String()),
    sa.column("context_manifest", JSON_TYPE),
    sa.column("version", sa.Integer()),
    sa.column("created_at", sa.DateTime(timezone=True)),
    sa.column("updated_at", sa.DateTime(timezone=True)),
)
agent_tag_links = sa.table("agent_tag_links", sa.column("agent_id", sa.Uuid()), sa.column("tag_id", sa.Uuid()))
pipeline_steps = sa.table(
    "pipeline_steps",
    sa.column("id", sa.Uuid()),
    sa.column("board_id", sa.Uuid()),
    sa.column("scope", sa.String()),
    sa.column("target", sa.String()),
    sa.column("position", sa.Integer()),
    sa.column("agent_id", sa.Uuid()),
    sa.column("chain_previous", sa.Boolean()),
)
kanban_boards = sa.table(
    "kanban_boards",
    sa.column("id", sa.Uuid()),
    sa.column("name", sa.String()),
    sa.column("created_at", sa.DateTime(timezone=True)),
)
board_columns = sa.table(
    "board_columns",
    sa.column("board_id", sa.Uuid()),
    sa.column("key", sa.String()),
    sa.column("name", sa.String()),
    sa.column("position", sa.Integer()),
    sa.column("handoff_produces", sa.Boolean()),
    sa.column("handoff_consumes", sa.Boolean()),
)
task_cards = sa.table(
    "task_cards",
    sa.column("id", sa.Uuid()),
    sa.column("status", sa.String()),
    sa.column("current_job_id", sa.Uuid()),
)
agent_runs = sa.table(
    "agent_runs",
    sa.column("id", sa.Uuid()),
    sa.column("card_id", sa.Uuid()),
    sa.column("status", sa.String()),
    sa.column("agent_id", sa.Uuid()),
    sa.column("agent_snapshot", JSON_TYPE),
    sa.column("step_index", sa.Integer()),
)
card_handoffs = sa.table(
    "card_handoffs",
    sa.column("id", sa.Uuid()),
    sa.column("card_id", sa.Uuid()),
    sa.column("board_id", sa.Uuid()),
    sa.column("column_key", sa.String()),
    sa.column("origin", sa.String()),
    sa.column("agent_run_id", sa.Uuid()),
    sa.column("created_at", sa.DateTime(timezone=True)),
    sa.column("seq", sa.Integer()),
    sa.column("agent_id", sa.Uuid()),
    sa.column("agent_version", sa.Integer()),
    sa.column("agent_name", sa.String()),
    sa.column("step_index", sa.Integer()),
)


class Spec(NamedTuple):
    """What an agent reads and delivers in one use; the hashable form of a manifest."""

    card: bool
    epic: bool
    source: str
    read_fields: tuple[str, ...]
    produces: bool


DEFAULT_SPEC = Spec(card=True, epic=True, source="all_producers", read_fields=DEFAULT_FIELDS, produces=False)


def manifest_of(spec: Spec) -> dict[str, Any]:
    """The stored manifest (schema_version 1) of a spec, in the shape of `ContextManifest.model_dump(mode="json")`."""
    return {
        "schema_version": 1,
        "read": {
            "card": spec.card,
            "epic": spec.epic,
            "scope": False,
            "source": spec.source,
            "default_fields": list(spec.read_fields),
            "extras": [],
        },
        "produce": {"default_fields": list(DEFAULT_FIELDS), "extras": []} if spec.produces else None,
    }


class Use(NamedTuple):
    """One pipeline step of a column, with the order keys used to break ties."""

    step_id: Any
    board_id: Any
    board_name: str
    board_created: Any
    column_key: str
    column_name: str
    column_position: int
    position: int
    spec: Spec

    @property
    def order(self) -> tuple[Any, ...]:
        return (self.board_created is None, self.board_created, str(self.board_id), self.column_position, self.position)


def window_blockers(conn: sa.Connection) -> list[str]:
    """What keeps the deploy from converting: cards running or with a job in flight, and running card runs."""
    problems = []
    cards = conn.execute(
        sa.select(task_cards.c.id).where(sa.or_(task_cards.c.status == "running", task_cards.c.current_job_id.is_not(None)))
    ).all()
    if cards:
        sample = ", ".join(str(row[0]) for row in cards[:10])
        problems.append(f"{len(cards)} card(s) em execução ou com job em andamento (ex.: {sample})")
    runs = conn.execute(
        sa.select(sa.func.count()).select_from(agent_runs).where(agent_runs.c.card_id.is_not(None), agent_runs.c.status == "running")
    ).scalar_one()
    if runs:
        problems.append(f"{runs} execução(ões) de agente de card em andamento")
    return problems


def column_uses(conn: sa.Connection) -> list[Use]:
    """Every column step with the manifest spec RF-18 derives for it."""
    columns = {
        (row.board_id, row.key): row
        for row in conn.execute(
            sa.select(
                board_columns.c.board_id,
                board_columns.c.key,
                board_columns.c.name,
                board_columns.c.position,
                board_columns.c.handoff_produces,
                board_columns.c.handoff_consumes,
            )
        )
    }
    boards = {row.id: row for row in conn.execute(sa.select(kanban_boards.c.id, kanban_boards.c.name, kanban_boards.c.created_at))}
    names = dict(conn.execute(sa.select(agents.c.id, agents.c.name)).all())
    rows = conn.execute(
        sa.select(
            pipeline_steps.c.id,
            pipeline_steps.c.board_id,
            pipeline_steps.c.target,
            pipeline_steps.c.position,
            pipeline_steps.c.agent_id,
            pipeline_steps.c.chain_previous,
        )
        .where(pipeline_steps.c.scope == "column", pipeline_steps.c.board_id.is_not(None))
        .order_by(pipeline_steps.c.board_id, pipeline_steps.c.target, pipeline_steps.c.position)
    ).all()
    grouped: dict[tuple[Any, str], list[Any]] = {}
    for row in rows:
        grouped.setdefault((row.board_id, row.target), []).append(row)

    uses: list[Use] = []
    for (board_id, target), steps in grouped.items():
        column = columns.get((board_id, target))
        board = boards.get(board_id)
        produces_column = bool(column.handoff_produces) if column is not None else False
        consumes_column = bool(column.handoff_consumes) if column is not None else False
        for index, step in enumerate(steps):
            writer = names.get(step.agent_id) == PR_WRITER_NAME
            chained = bool(step.chain_previous)
            next_chains = index + 1 < len(steps) and bool(steps[index + 1].chain_previous)
            last_of_producer = index == len(steps) - 1 and produces_column
            produces = (last_of_producer or next_chains) and not writer
            if writer:
                spec = Spec(True, False, "previous_step" if chained else "all_producers", DEFAULT_FIELDS, False)
            elif chained:
                spec = Spec(True, True, "previous_step", DEFAULT_FIELDS, produces)
            elif consumes_column:
                spec = Spec(True, True, "all_producers", DEFAULT_FIELDS, produces)
            else:
                spec = Spec(True, True, "all_producers", (), produces)
            uses.append(
                Use(
                    step.id,
                    board_id,
                    board.name if board is not None else "",
                    board.created_at if board is not None else None,
                    target,
                    column.name if column is not None else target,
                    column.position if column is not None else 0,
                    step.position,
                    spec,
                )
            )
    return uses


def clone_name(base: str, use: Use, taken: set[tuple[Any, str]], project_id: Any) -> str:
    suffix = f" — {use.board_name} / {use.column_name}"
    candidate = base[: max(1, NAME_MAX - len(suffix))] + suffix
    candidate = candidate[:NAME_MAX]
    final, counter = candidate, 2
    while (project_id, final) in taken:
        tail = f" ({counter})"
        final = candidate[: NAME_MAX - len(tail)] + tail
        counter += 1
    taken.add((project_id, final))
    return final


def _note(kind: str, version: int, spec: Spec, previous: Any, uses: list[Use], **extra: Any) -> dict[str, Any]:
    previous_summary = previous if isinstance(previous, dict) and previous.get("rollout") != ROLLOUT_ID else None
    return {
        "rollout": ROLLOUT_ID,
        "version": version,
        "kind": kind,
        "manifest": manifest_of(spec),
        "uses": [
            {"board": u.board_name, "column": u.column_name, "column_key": u.column_key, "position": u.position}
            for u in uses[:USES_IN_SUMMARY]
        ],
        "previous_summary": previous_summary,
        **extra,
    }


def upgrade() -> None:
    conn = op.get_bind()
    problems = window_blockers(conn)
    if problems:
        raise RuntimeError(
            "Migração 0068 abortada: a virada dos manifestos exige a janela de deploy drenada, sem card em execução. "
            + "; ".join(problems)
            + ". Aguarde a conclusão (ou cancele) as execuções, confirme que os Runners estão na v23 e rode a migração de novo."
        )

    now = datetime.now(UTC)
    uses = column_uses(conn)
    by_agent: dict[Any, list[Use]] = {}
    step_agent = dict(conn.execute(sa.select(pipeline_steps.c.id, pipeline_steps.c.agent_id)).all())
    for use in uses:
        by_agent.setdefault(step_agent[use.step_id], []).append(use)

    all_agents = {row.id: row for row in conn.execute(sa.select(*agents.c))}
    taken = {(row.project_id, row.name) for row in all_agents.values()}
    # step_id -> agent that step points to after the conversion; filled for every step.
    new_agent_of_step: dict[Any, Any] = {}
    # (board_id, column_key, original_agent_id) -> unambiguous replacement in that column, or None when ambiguous.
    cloned_step_agent: dict[tuple[Any, str, Any], Any] = {}
    info: dict[Any, tuple[str, int]] = {agent_id: (row.name, row.version or 1) for agent_id, row in all_agents.items()}

    for agent_id, agent in all_agents.items():
        agent_uses = by_agent.get(agent_id)
        previous_version = agent.version or 1
        if not agent_uses:
            if agent.context_manifest is None:
                summary = _note("default", previous_version + 1, DEFAULT_SPEC, agent.rollout_summary, [])
                conn.execute(
                    agents.update()
                    .where(agents.c.id == agent_id)
                    .values(context_manifest=manifest_of(DEFAULT_SPEC), rollout_summary=summary, version=previous_version + 1)
                )
                info[agent_id] = (agent.name, previous_version + 1)
            continue

        by_spec: dict[Spec, list[Use]] = {}
        for use in agent_uses:
            by_spec.setdefault(use.spec, []).append(use)
        ranked = sorted(by_spec.items(), key=lambda item: (-len(item[1]), min(u.order for u in item[1])))
        keep_spec, keep_uses = ranked[0]
        clones: list[dict[str, Any]] = []
        for spec, spec_uses in ranked[1:]:
            first = min(spec_uses, key=lambda u: u.order)
            clone_id = uuid.uuid4()
            name = clone_name(agent.name, first, taken, agent.project_id)
            clones.append({"id": str(clone_id), "name": name, "board": first.board_name, "column": first.column_name})
            conn.execute(
                agents.insert().values(
                    id=clone_id,
                    project_id=agent.project_id,
                    name=name,
                    description=agent.description,
                    model_id=agent.model_id,
                    prompt=agent.prompt,
                    skills=list(agent.skills or []),
                    actions=list(agent.actions or []),
                    command=agent.command,
                    can_write=agent.can_write,
                    effort=agent.effort,
                    fallback_model_id=agent.fallback_model_id,
                    fallback_effort=agent.fallback_effort,
                    context_manifest=manifest_of(spec),
                    rollout_summary=_note(
                        "clone", 1, spec, None, spec_uses, cloned_from={"id": str(agent_id), "name": agent.name}
                    ),
                    version=1,
                    created_at=now,
                    updated_at=now,
                )
            )
            for tag_id in conn.execute(sa.select(agent_tag_links.c.tag_id).where(agent_tag_links.c.agent_id == agent_id)).scalars().all():
                conn.execute(agent_tag_links.insert().values(agent_id=clone_id, tag_id=tag_id))
            for use in spec_uses:
                conn.execute(pipeline_steps.update().where(pipeline_steps.c.id == use.step_id).values(agent_id=clone_id))
                new_agent_of_step[use.step_id] = clone_id
                key = (use.board_id, use.column_key, agent_id)
                if key in cloned_step_agent and cloned_step_agent[key] != clone_id:
                    cloned_step_agent[key] = None
                else:
                    cloned_step_agent[key] = clone_id
            info[clone_id] = (name, 1)

        for use in keep_uses:
            new_agent_of_step[use.step_id] = agent_id
            key = (use.board_id, use.column_key, agent_id)
            if key in cloned_step_agent and cloned_step_agent[key] != agent_id:
                cloned_step_agent[key] = None
            else:
                cloned_step_agent[key] = agent_id
        manifest_changed = agent.context_manifest != manifest_of(keep_spec)
        new_version = previous_version + 1 if manifest_changed else previous_version
        summary_extra: dict[str, Any] = {"clones": clones}
        if agent.context_manifest is not None:
            summary_extra["previous_manifest"] = agent.context_manifest
        summary = _note("converted", new_version, keep_spec, agent.rollout_summary, keep_uses, **summary_extra)
        conn.execute(
            agents.update()
            .where(agents.c.id == agent_id)
            .values(context_manifest=manifest_of(keep_spec), rollout_summary=summary, version=new_version)
        )
        info[agent_id] = (agent.name, new_version)

    _convert_handoffs(conn, uses, new_agent_of_step, cloned_step_agent, step_agent, info)


def _convert_handoffs(
    conn: sa.Connection,
    uses: list[Use],
    new_agent_of_step: dict[Any, Any],
    cloned_step_agent: dict[tuple[Any, str, Any], Any],
    step_original: dict[Any, Any],
    info: dict[Any, tuple[str, int]],
) -> None:
    """`seq` per card by `created_at` and the author of every version, active and archived cards alike."""
    steps_by_column: dict[tuple[Any, str], list[Use]] = {}
    for use in sorted(uses, key=lambda u: u.position):
        steps_by_column.setdefault((use.board_id, use.column_key), []).append(use)

    rows = conn.execute(
        sa.select(
            card_handoffs.c.id,
            card_handoffs.c.card_id,
            card_handoffs.c.board_id,
            card_handoffs.c.column_key,
            card_handoffs.c.origin,
            card_handoffs.c.agent_run_id,
            agent_runs.c.agent_id.label("run_agent_id"),
            agent_runs.c.agent_snapshot,
            agent_runs.c.step_index,
        )
        .select_from(card_handoffs.outerjoin(agent_runs, agent_runs.c.id == card_handoffs.c.agent_run_id))
        .where(card_handoffs.c.seq.is_(None))
        .order_by(card_handoffs.c.card_id, card_handoffs.c.created_at, card_handoffs.c.id)
    ).all()
    next_seq: dict[Any, int] = {
        card_id: top
        for card_id, top in conn.execute(
            sa.select(card_handoffs.c.card_id, sa.func.max(card_handoffs.c.seq)).group_by(card_handoffs.c.card_id)
        )
        if top is not None
    }

    updates: list[dict[str, Any]] = []
    for row in rows:
        seq = next_seq.get(row.card_id, 0) + 1
        next_seq[row.card_id] = seq
        steps = steps_by_column.get((row.board_id, row.column_key), [])
        agent_id: Any = None
        name: str | None = None
        version: int | None = None
        step_index: int | None = None

        snapshot = row.agent_snapshot if isinstance(row.agent_snapshot, dict) else {}
        if row.origin == "agent" and row.agent_run_id is not None:
            step_index = row.step_index
            original = row.run_agent_id
            replacement = None
            if original is not None:
                at_index = steps[step_index] if step_index is not None and 0 <= step_index < len(steps) else None
                if at_index is not None and step_original.get(at_index.step_id) == original:
                    # The step the run executed: when it was copied, the copy is the author now.
                    replacement = new_agent_of_step.get(at_index.step_id)
                else:
                    replacement = cloned_step_agent.get((row.board_id, row.column_key, original))
                if replacement == original:
                    replacement = None
            if replacement is not None:
                agent_id = replacement
                name, version = info[replacement]
            else:
                agent_id = original
                snap_version = snapshot.get("version")
                name = snapshot.get("name") or (info[original][0] if original in info else None)
                version = snap_version if isinstance(snap_version, int) else (info[original][1] if original in info else None)
        elif steps:
            last = steps[-1]
            agent_id = new_agent_of_step.get(last.step_id)
            if agent_id is not None and agent_id in info:
                name, version = info[agent_id]
                step_index = len(steps) - 1
        if name is None:
            name = LEGACY_AUTHOR.format(key=row.column_key)
        updates.append(
            {"b_id": row.id, "b_seq": seq, "b_agent": agent_id, "b_version": version, "b_name": name[:200], "b_step": step_index}
        )

    if updates:
        conn.execute(
            card_handoffs.update()
            .where(card_handoffs.c.id == sa.bindparam("b_id"))
            .values(
                seq=sa.bindparam("b_seq"),
                agent_id=sa.bindparam("b_agent"),
                agent_version=sa.bindparam("b_version"),
                agent_name=sa.bindparam("b_name"),
                step_index=sa.bindparam("b_step"),
            ),
            updates,
        )


def downgrade() -> None:
    conn = op.get_bind()
    conn.execute(
        card_handoffs.update().values(seq=None, agent_id=None, agent_version=None, agent_name=None, step_index=None)
    )
    for agent_id, summary in conn.execute(sa.select(agents.c.id, agents.c.rollout_summary)).all():
        if not isinstance(summary, dict) or summary.get("rollout") != ROLLOUT_ID:
            continue
        previous = summary.get("previous_summary")
        if summary.get("kind") == "clone":
            original = (summary.get("cloned_from") or {}).get("id")
            if original:
                conn.execute(
                    pipeline_steps.update().where(pipeline_steps.c.agent_id == agent_id).values(agent_id=uuid.UUID(str(original)))
                )
            conn.execute(agent_tag_links.delete().where(agent_tag_links.c.agent_id == agent_id))
            conn.execute(agents.delete().where(agents.c.id == agent_id))
            continue
        conn.execute(
            agents.update().where(agents.c.id == agent_id).values(context_manifest=sa.null(), rollout_summary=previous if previous else sa.null()),
        )
