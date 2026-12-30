"""Single validation of manifest chains and alerts (epic 04edd5a0, D10).

The same rules serve the board pipeline API, the agent API and the MCP tools (which go through the API):

* Blocking: a step that reads only the previous step (`read.source = previous_step`) needs the agent right
  before it in the column to deliver a handoff (`produce`). The first step has no previous one.
* Alerts, never blocking: (a) a subscribed extra no agent of the board produces, (b) an action that reads a
  section the manifest excludes, (c) an agent outside the Kanban or with a fixed command without `{prompt}`.

The rules are pure functions over `ChainAgent`; the async helpers only load what they need.
"""

import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.agent_actions import get_catalog
from app.models import Agent, KanbanBoard, PipelineScope, PipelineStep
from app.schemas.agents import Usage
from app.schemas.context_manifest import ContextManifest, default_manifest
from app.schemas.context_validation import ManifestWarning
from app.services import agents as agent_service

PROMPT_PLACEHOLDER = "{prompt}"


@dataclass(frozen=True)
class ChainAgent:
    """What the rules need from an agent of a chain."""

    id: uuid.UUID
    name: str
    manifest: ContextManifest
    actions: tuple[str, ...] = ()
    command: str | None = None

    @classmethod
    def of(cls, agent: Agent, manifest: ContextManifest | None = None) -> "ChainAgent":
        return cls(
            id=agent.id,
            name=agent.name,
            manifest=manifest if manifest is not None else manifest_of(agent.context_manifest),
            actions=tuple(agent.actions or ()),
            command=agent.command,
        )


@dataclass(frozen=True)
class ChainError:
    column: str
    step_index: int
    agent_name: str
    message: str

    def as_error(self) -> dict[str, object]:
        return {"loc": ["columns", self.column, self.step_index], "msg": self.message}


@dataclass
class ChainReport:
    errors: list[ChainError]
    # Alerts by column key and step index.
    warnings: dict[tuple[str, int], list[ManifestWarning]]

    def for_step(self, column: str, index: int) -> list[ManifestWarning]:
        return self.warnings.get((column, index), [])


def manifest_of(stored: dict[str, Any] | None) -> ContextManifest:
    """The manifest as stored; a NULL (agent saved before the manifest existed) or no longer valid one reads as
    the RF-02 default, so validating a chain never fails on legacy data."""
    try:
        return ContextManifest.model_validate(stored if stored is not None else default_manifest())
    except ValidationError:
        return ContextManifest()


# ---------- pure rules ----------


def chain_errors(column: str, steps: Sequence[ChainAgent]) -> list[ChainError]:
    errors: list[ChainError] = []
    for i, step in enumerate(steps):
        if step.manifest.read.source != "previous_step":
            continue
        if i == 0:
            cause = "ele é o primeiro passo da coluna e não tem passo anterior"
            fix = "Mova outro agente para antes dele ou mude a origem da leitura do manifesto para todos os produtores."
        elif steps[i - 1].manifest.produce is None:
            previous = steps[i - 1].name
            cause = f'o agente anterior, "{previous}", não entrega handoff'
            fix = f'Configure "{previous}" para entregar handoff, troque a ordem ou mude a origem da leitura.'
        else:
            continue
        errors.append(
            ChainError(
                column,
                i,
                step.name,
                f'O agente "{step.name}" lê só o passo anterior, mas {cause}. {fix}',
            )
        )
    return errors


def _excluded_sections(manifest: ContextManifest) -> dict[str, str]:
    # Mirrored by `excludedSections` in frontend/src/components/agents/agentActionGroups.ts: keep both in sync.
    read = manifest.read
    excluded = {}
    if not read.card:
        excluded["card"] = "o card"
    if not read.epic:
        excluded["epic"] = "o épico"
    if not read.scope:
        excluded["scope"] = "o escopo"
    if not read.default_fields and not read.extras:
        excluded["handoff"] = "o handoff"
    return excluded


def agent_warnings(
    agent: ChainAgent,
    *,
    board_extras: frozenset[str] | None = None,
    outside_kanban: bool = False,
    column: str | None = None,
) -> list[ManifestWarning]:
    """Alerts of one agent. `board_extras` are the extras some agent of the board produces; None skips (a)."""
    warnings: list[ManifestWarning] = []
    name = agent.name
    if board_extras is not None:
        for key in agent.manifest.read.extras:
            if key not in board_extras:
                warnings.append(
                    ManifestWarning(
                        code="extra_without_producer",
                        message=(
                            f'O agente "{name}" assina o extra "{key}", mas nenhum agente do quadro o produz. '
                            "Adicione um agente que entregue esse extra ou remova a assinatura."
                        ),
                        column=column,
                    )
                )
    reads = get_catalog().reads
    excluded = _excluded_sections(agent.manifest)
    for action in agent.actions:
        for section in reads.get(action, ()):
            if section in excluded:
                warnings.append(
                    ManifestWarning(
                        code="action_reads_excluded_section",
                        message=(
                            f'A ação "{action}" do agente "{name}" lê {excluded[section]}, que o manifesto exclui '
                            "do contexto. Inclua a seção no manifesto ou remova a ação."
                        ),
                        column=column,
                    )
                )
    command = (agent.command or "").strip()
    if command and PROMPT_PLACEHOLDER not in command:
        warnings.append(
            ManifestWarning(
                code="command_without_prompt",
                message=(
                    f'O comando fixo do agente "{name}" não usa {PROMPT_PLACEHOLDER}, então ele não recebe o '
                    f"contexto do card. Inclua {PROMPT_PLACEHOLDER} no comando ou remova o comando."
                ),
                column=column,
            )
        )
    if outside_kanban:
        warnings.append(
            ManifestWarning(
                code="outside_kanban",
                message=(
                    f'O agente "{name}" tem um manifesto personalizado, mas não está em nenhuma cadeia de coluna '
                    "do Kanban, onde o manifesto vale. Adicione-o a uma coluna ou volte ao manifesto padrão."
                ),
                column=column,
            )
        )
    return warnings


# ---------- loading ----------


async def _board_columns(session: AsyncSession, board_id: uuid.UUID) -> dict[str, list[uuid.UUID]]:
    steps = (
        await session.scalars(
            select(PipelineStep)
            .where(PipelineStep.board_id == board_id, PipelineStep.scope == PipelineScope.COLUMN)
            .order_by(PipelineStep.target, PipelineStep.position)
        )
    ).all()
    columns: dict[str, list[uuid.UUID]] = {}
    for step in steps:
        columns.setdefault(step.target, []).append(step.agent_id)
    return columns


async def _agents_by_id(session: AsyncSession, ids: set[uuid.UUID]) -> dict[uuid.UUID, Agent]:
    if not ids:
        return {}
    return {a.id: a for a in (await session.scalars(select(Agent).where(Agent.id.in_(ids)))).all()}


def _extras_of(agents: Sequence[ChainAgent]) -> frozenset[str]:
    return frozenset(e.key for a in agents if a.manifest.produce is not None for e in a.manifest.produce.extras)


async def validate_chain(
    session: AsyncSession,
    board: KanbanBoard,
    columns: Mapping[str, Sequence[uuid.UUID]] | None = None,
    *,
    overrides: Mapping[uuid.UUID, ContextManifest] | None = None,
) -> ChainReport:
    """Errors and alerts of the board's chains. `columns` replaces the stored steps of the columns it names (the
    pipeline PUT validates what it is about to save); `overrides` swaps the manifest of some agents (an edit)."""
    effective = await _board_columns(session, board.id)
    for key, ids in (columns or {}).items():
        effective[key] = list(ids)
    agents = await _agents_by_id(session, {i for ids in effective.values() for i in ids})
    views: dict[str, list[ChainAgent]] = {
        key: [ChainAgent.of(agents[i], (overrides or {}).get(i)) for i in ids if i in agents]
        for key, ids in effective.items()
    }
    board_extras = _extras_of([a for steps in views.values() for a in steps])
    errors: list[ChainError] = []
    warnings: dict[tuple[str, int], list[ManifestWarning]] = {}
    for key, steps in views.items():
        errors += chain_errors(key, steps)
        for i, step in enumerate(steps):
            found = agent_warnings(step, board_extras=board_extras, column=key)
            if found:
                warnings[(key, i)] = found
    return ChainReport(errors=errors, warnings=warnings)


async def chains_broken_by(session: AsyncSession, agent: Agent, new_manifest: ContextManifest) -> list[Usage]:
    """Column usages of `agent` (in every project: a global agent is shared) whose chain turns invalid when its
    manifest becomes `new_manifest`. A chain already invalid before the edit does not count."""
    usages = [u for u in await agent_service.usages_for(session, agent.id) if u.board_id is not None]
    broken: list[Usage] = []
    reports: dict[uuid.UUID, tuple[set[tuple[str, int]], set[tuple[str, int]]]] = {}
    for usage in usages:
        assert usage.board_id is not None
        if usage.board_id not in reports:
            board = await session.get(KanbanBoard, usage.board_id)
            if board is None:
                continue
            before = await validate_chain(session, board)
            after = await validate_chain(session, board, overrides={agent.id: new_manifest})
            reports[usage.board_id] = (
                {(e.column, e.step_index) for e in before.errors},
                {(e.column, e.step_index) for e in after.errors},
            )
        before_keys, after_keys = reports[usage.board_id]
        if any(col == usage.target and (col, i) not in before_keys for col, i in after_keys):
            broken.append(usage)
    return broken


async def outside_kanban(session: AsyncSession, agent: Agent, usages: Sequence[Usage]) -> bool:
    """D19: only an agent with a non-default manifest and no column usage is flagged."""
    if any(u.board_id is not None for u in usages):
        return False
    return manifest_of(agent.context_manifest) != ContextManifest()


async def warnings_for_agent(session: AsyncSession, agent: Agent, usages: Sequence[Usage]) -> list[ManifestWarning]:
    """Alerts shown on an agent: its own and, when it runs in boards, check (a) against each of them (an extra
    counts as served only when every board where the agent runs has a producer for it)."""
    view = ChainAgent.of(agent)
    served: frozenset[str] | None = None
    for board_id in {u.board_id for u in usages if u.board_id is not None}:
        columns = await _board_columns(session, board_id)
        ids = {i for ids in columns.values() for i in ids}
        produced = _extras_of([ChainAgent.of(a) for a in (await _agents_by_id(session, ids)).values()])
        served = produced if served is None else served & produced
    return agent_warnings(view, board_extras=served, outside_kanban=await outside_kanban(session, agent, usages))
