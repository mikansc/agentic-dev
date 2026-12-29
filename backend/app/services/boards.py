"""Kanban boards of a project and their columns (feature 026, ADR-0016).

A column is identified by its board and its immutable key. Every board keeps the initial column
(`INITIAL_KEY`) first and the final column (`FINAL_KEY`) last; the others are free.
"""

import secrets
import uuid
from collections.abc import Mapping, Sequence
from typing import Any

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    DEFAULT_COLUMNS,
    FINAL_KEY,
    INITIAL_KEY,
    Agent,
    AgentRun,
    AgentRunLog,
    BoardColumn,
    ColumnRole,
    Epic,
    KanbanBoard,
    PipelineScope,
    PipelineStep,
    Project,
    TaskCard,
)
from app.models.enums import BOARD_DESCRIPTION_MAX, BOARD_NAME_MAX, COLUMN_DESCRIPTION_MAX, COLUMN_NAME_MAX, MAX_COLUMNS
from app.models.mixins import utcnow
from app.schemas.agents import AgentSummary, StepRead, StepWrite
from app.schemas.board import (
    BoardColumnRead,
    BoardColumnsRead,
    BoardColumnsUpdate,
    BoardCreate,
    BoardPipelineRead,
    BoardPipelineUpdate,
    BoardRead,
    BoardUpdate,
    HandoffUpdate,
)
from app.schemas.context_validation import ManifestWarning
from app.schemas.ws_messages import AgentsChanged, BoardsUpdatedEvent
from app.services import app_settings
from app.services import context_validation
from app.services.board_prefix import normalize_prefix, suggest_prefix
from app.services.connection_manager import manager
from app.services.errors import (
    BoardDescriptionTooLongError,
    BoardHasCardsError,
    BoardIsDefaultError,
    BoardNameInvalidError,
    BoardNameTakenError,
    BoardNotFoundError,
    ChainInvalidError,
    ColumnHasCardsError,
    ColumnNotInBoardError,
    ColumnsChangedError,
    ColumnsInvalidError,
    PrefixTakenError,
    ValidationFailed,
)


def _active_cards() -> object:
    """Non-archived cards that are standalone or of an active epic (use with an outer join on Epic)."""
    return (TaskCard.is_archived.is_(False)) & or_(TaskCard.epic_id.is_(None), Epic.archived_at.is_(None))


# ---------- reads ----------


async def list_boards(session: AsyncSession, project_id: uuid.UUID) -> list[KanbanBoard]:
    """The default board first, then the others by creation."""
    return list(
        (
            await session.scalars(
                select(KanbanBoard)
                .where(KanbanBoard.project_id == project_id)
                .order_by(KanbanBoard.is_default.desc(), KanbanBoard.created_at, KanbanBoard.id)
            )
        ).all()
    )


async def active_card_counts(session: AsyncSession, project_id: uuid.UUID) -> dict[uuid.UUID, int]:
    rows = await session.execute(
        select(TaskCard.board_id, func.count())
        .outerjoin(Epic, Epic.id == TaskCard.epic_id)
        .where(TaskCard.project_id == project_id, _active_cards())  # type: ignore[arg-type]
        .group_by(TaskCard.board_id)
    )
    return {board_id: count for board_id, count in rows.all()}


async def column_card_counts(session: AsyncSession, board_id: uuid.UUID) -> dict[str, int]:
    rows = await session.execute(
        select(TaskCard.column, func.count())
        .outerjoin(Epic, Epic.id == TaskCard.epic_id)
        .where(TaskCard.board_id == board_id, _active_cards())  # type: ignore[arg-type]
        .group_by(TaskCard.column)
    )
    return {column: count for column, count in rows.all()}


def to_read(board: KanbanBoard, counts: dict[uuid.UUID, int]) -> BoardRead:
    return BoardRead.model_validate(board).model_copy(update={"active_cards": counts.get(board.id, 0)})


async def read_boards(session: AsyncSession, project_id: uuid.UUID) -> list[BoardRead]:
    counts = await active_card_counts(session, project_id)
    return [to_read(board, counts) for board in await list_boards(session, project_id)]


async def read_board(session: AsyncSession, board: KanbanBoard) -> BoardRead:
    return to_read(board, await active_card_counts(session, board.project_id))


async def get_board(session: AsyncSession, board_id: uuid.UUID) -> KanbanBoard:
    board = await session.get(KanbanBoard, board_id)
    if board is None:
        raise BoardNotFoundError("Quadro não encontrado")
    return board


async def get_default_board(session: AsyncSession, project_id: uuid.UUID) -> KanbanBoard:
    board = await session.scalar(
        select(KanbanBoard).where(KanbanBoard.project_id == project_id, KanbanBoard.is_default.is_(True))
    )
    if board is None:
        raise BoardNotFoundError("O projeto não tem quadro padrão")
    return board


async def get_board_by_prefix(session: AsyncSession, project_id: uuid.UUID, prefix: str) -> KanbanBoard:
    board = await session.scalar(
        select(KanbanBoard).where(KanbanBoard.project_id == project_id, KanbanBoard.prefix == prefix.strip().upper())
    )
    if board is None:
        raise BoardNotFoundError("Quadro não encontrado")
    return board


async def resolve_board(session: AsyncSession, project_id: uuid.UUID, board_id: uuid.UUID | None) -> KanbanBoard:
    """The given board of the project, or its default board when None."""
    if board_id is None:
        return await get_default_board(session, project_id)
    board = await get_board(session, board_id)
    if board.project_id != project_id:
        raise BoardNotFoundError("Quadro não encontrado")
    return board


async def active_columns(session: AsyncSession, board_id: uuid.UUID) -> list[BoardColumn]:
    return list(
        (
            await session.scalars(
                select(BoardColumn)
                .where(BoardColumn.board_id == board_id, BoardColumn.removed_at.is_(None))
                .order_by(BoardColumn.position)
            )
        ).all()
    )


async def find_column(session: AsyncSession, board_id: uuid.UUID, key: str) -> BoardColumn | None:
    """The column with `key` on the board, removed ones included (they keep their last name)."""
    return await session.scalar(select(BoardColumn).where(BoardColumn.board_id == board_id, BoardColumn.key == key))


async def get_active_column(session: AsyncSession, board_id: uuid.UUID, key: str) -> BoardColumn:
    column = await find_column(session, board_id, key)
    if column is None or column.removed_at is not None:
        raise ColumnNotInBoardError(
            f"A coluna '{key}' não existe neste quadro", errors=[{"loc": ["column"], "msg": "column_not_in_board"}]
        )
    return column


async def column_name(session: AsyncSession, board_id: uuid.UUID, key: str) -> str:
    column = await find_column(session, board_id, key)
    return column.name if column is not None else key


async def next_column(session: AsyncSession, board_id: uuid.UUID, key: str) -> BoardColumn | None:
    """The column after `key` by position on the same board, if any."""
    columns = await active_columns(session, board_id)
    keys = [c.key for c in columns]
    if key not in keys:
        return None
    index = keys.index(key)
    return columns[index + 1] if index + 1 < len(columns) else None


async def get_column_steps(session: AsyncSession, board_id: uuid.UUID, key: str) -> list[PipelineStep]:
    """Ordered steps of one column of a board, with their agent loaded."""
    return list(
        (
            await session.scalars(
                select(PipelineStep)
                .where(
                    PipelineStep.board_id == board_id,
                    PipelineStep.scope == PipelineScope.COLUMN,
                    PipelineStep.target == key,
                )
                .order_by(PipelineStep.position)
            )
        ).all()
    )


# ---------- card numbers ----------


async def allocate_card_numbers(session: AsyncSession, board: KanbanBoard, count: int = 1) -> int:
    """Reserves `count` consecutive card numbers of the board and returns the first one.

    A single UPDATE ... RETURNING, so concurrent creations never get the same number (research R5).
    """
    last = await session.scalar(
        update(KanbanBoard)
        .where(KanbanBoard.id == board.id)
        .values(next_card_number=KanbanBoard.next_card_number + count)
        .returning(KanbanBoard.next_card_number)
        .execution_options(synchronize_session=False)
    )
    assert last is not None
    return int(last) - count


# ---------- creation ----------


def _new_columns(auto_advance: dict[str, bool]) -> list[BoardColumn]:
    last = len(DEFAULT_COLUMNS) - 1
    columns = []
    for position, (key, name) in enumerate(DEFAULT_COLUMNS):
        role = ColumnRole.INITIAL if position == 0 else ColumnRole.FINAL if position == last else ColumnRole.FREE
        columns.append(
            BoardColumn(
                key=key,
                name=name,
                position=position,
                role=role,
                auto_advance=role != ColumnRole.FINAL and auto_advance.get(key, False),
            )
        )
    return columns


async def new_default_board(session: AsyncSession, project: Project) -> KanbanBoard:
    """The board a new project starts with: "Kanban - <name>", prefix from the project name (FR-044)."""
    auto = (await app_settings.effective_for(session)).new_project_auto_advance
    return KanbanBoard(
        prefix=suggest_prefix(project.name, set()),
        name=f"Kanban - {project.name}"[:BOARD_NAME_MAX],
        is_default=True,
        next_card_number=1,
        columns_version=0,
        columns=_new_columns(auto),
    )


def _clean_name(name: str) -> str:
    cleaned = name.strip()
    if not cleaned or len(cleaned) > BOARD_NAME_MAX:
        raise BoardNameInvalidError(
            f"Informe um nome de até {BOARD_NAME_MAX} caracteres",
            errors=[{"loc": ["name"], "msg": "board_name_invalid"}],
        )
    return cleaned


def _clean_description(description: str | None) -> str | None:
    cleaned = (description or "").strip() or None
    if cleaned is not None and len(cleaned) > BOARD_DESCRIPTION_MAX:
        raise BoardDescriptionTooLongError(
            f"Use no máximo {BOARD_DESCRIPTION_MAX} caracteres",
            errors=[{"loc": ["description"], "msg": "board_description_too_long"}],
        )
    return cleaned


async def _ensure_name_free(
    session: AsyncSession, project_id: uuid.UUID, name: str, exclude: uuid.UUID | None = None
) -> None:
    names = (
        await session.scalars(
            select(KanbanBoard.name).where(KanbanBoard.project_id == project_id, KanbanBoard.id != exclude)
        )
    ).all()
    if name.casefold() in {n.casefold() for n in names}:
        raise BoardNameTakenError(
            "Já existe um quadro com esse nome", errors=[{"loc": ["name"], "msg": "board_name_taken"}]
        )


async def _broadcast(project_id: uuid.UUID) -> None:
    await manager.broadcast(project_id, BoardsUpdatedEvent(project_id=project_id))


async def create_board(session: AsyncSession, project_id: uuid.UUID, data: BoardCreate) -> KanbanBoard:
    """A non-default board with the six default columns, no agents, auto-advance from the global map (FR-004)."""
    name = _clean_name(data.name)
    prefix = normalize_prefix(data.prefix)
    description = _clean_description(data.description)
    await _ensure_name_free(session, project_id, name)
    taken = await session.scalar(
        select(KanbanBoard.id).where(KanbanBoard.project_id == project_id, KanbanBoard.prefix == prefix)
    )
    if taken is not None:
        raise PrefixTakenError("Já existe um quadro com esse prefixo", errors=[{"loc": ["prefix"], "msg": "prefix_taken"}])
    auto = (await app_settings.effective_for(session)).new_project_auto_advance
    board = KanbanBoard(
        project_id=project_id,
        prefix=prefix,
        name=name,
        description=description,
        is_default=False,
        next_card_number=1,
        columns_version=0,
        columns=_new_columns(auto),
        default_repository_id=await _default_repository(session, project_id, data.default_repository_id),
    )
    session.add(board)
    await session.commit()
    await _broadcast(project_id)
    return board


async def _default_repository(
    session: AsyncSession, project_id: uuid.UUID, repository_id: uuid.UUID | None
) -> uuid.UUID | None:
    """A board's default repository is an active link of its project (D7): 404 for another project's or an
    unknown link, `repository_unlinked` for an unlinked one."""
    if repository_id is None:
        return None
    from app.services import project_repositories as repository_service

    link = await repository_service.get_repository(session, project_id, repository_id)
    return repository_service.ensure_active_link(link).id


async def update_board(session: AsyncSession, board: KanbanBoard, data: BoardUpdate) -> KanbanBoard:
    fields = data.model_dump(exclude_unset=True)
    if "name" in fields:
        name = _clean_name(fields["name"] or "")
        await _ensure_name_free(session, board.project_id, name, exclude=board.id)
        board.name = name
    if "description" in fields:
        board.description = _clean_description(fields["description"])
    if "default_repository_id" in fields:
        board.default_repository_id = await _default_repository(
            session, board.project_id, fields["default_repository_id"]
        )
    if "is_default" in fields:
        if fields["is_default"] is not True:
            raise ValidationFailed(
                "Para trocar o padrão, marque outro quadro como padrão",
                errors=[{"loc": ["is_default"], "msg": "only true is accepted"}],
            )
        await _make_default(session, board)
    await session.commit()
    await _broadcast(board.project_id)
    return board


async def _make_default(session: AsyncSession, board: KanbanBoard) -> None:
    """Unmarks the current default and marks `board`, in the caller's transaction (R6).

    The project row is locked so two concurrent switches cannot both see the old default.
    """
    if board.is_default:
        return
    await session.execute(select(Project.id).where(Project.id == board.project_id).with_for_update())
    await session.execute(
        update(KanbanBoard)
        .where(KanbanBoard.project_id == board.project_id, KanbanBoard.is_default.is_(True))
        .values(is_default=False)
        .execution_options(synchronize_session="fetch")
    )
    # Flush the unmark first: the partial unique index allows one default per project.
    await session.flush()
    board.is_default = True


async def delete_board(session: AsyncSession, board: KanbanBoard) -> None:
    """Only a non-default board without active cards; its archived cards go with it (FR-006)."""
    if board.is_default:
        raise BoardIsDefaultError("Torne outro quadro padrão antes de excluir este")
    active = (await active_card_counts(session, board.project_id)).get(board.id, 0)
    if active:
        raise BoardHasCardsError(f"Há {active} cards ativos neste quadro", active_cards=active)
    project_id, board_id = board.project_id, board.id
    # Explicit bulk deletes, child rows first: SQLite (tests) does not enforce the FK cascades.
    cards = select(TaskCard.id).where(TaskCard.board_id == board_id)
    await session.execute(delete(AgentRunLog).where(AgentRunLog.board_id == board_id))
    await session.execute(delete(AgentRun).where(AgentRun.card_id.in_(cards)))
    await session.execute(delete(TaskCard).where(TaskCard.board_id == board_id))
    await session.execute(delete(PipelineStep).where(PipelineStep.board_id == board_id))
    await session.execute(delete(BoardColumn).where(BoardColumn.board_id == board_id))
    await session.execute(delete(KanbanBoard).where(KanbanBoard.id == board_id))
    session.expunge(board)
    await session.commit()
    await _broadcast(project_id)
    await manager.broadcast(project_id, AgentsChanged(project_id=project_id))


# ---------- columns ----------


async def get_columns(session: AsyncSession, board: KanbanBoard) -> BoardColumnsRead:
    counts = await column_card_counts(session, board.id)
    return BoardColumnsRead(
        columns_version=board.columns_version,
        columns=[
            BoardColumnRead.model_validate(c).model_copy(update={"active_cards": counts.get(c.key, 0)})
            for c in await active_columns(session, board.id)
        ],
    )


def _column_errors(
    data: BoardColumnsUpdate, current: dict[str, BoardColumn], step_counts: Mapping[str, int]
) -> list[dict[str, object]]:
    """Checks of research R9: fixed columns in place, unknown keys, names, length; and the handoff
    flags of feature 027 (R11): none on the initial column, producing needs agents."""
    errors: list[dict[str, object]] = []
    items = data.columns
    if not 2 <= len(items) <= MAX_COLUMNS:
        errors.append({"loc": ["columns"], "msg": f"a board has from 2 to {MAX_COLUMNS} columns"})
    if not items or items[0].key != INITIAL_KEY:
        errors.append({"loc": ["columns", 0], "msg": f"the initial column '{INITIAL_KEY}' must come first"})
    if not items or items[-1].key != FINAL_KEY:
        errors.append({"loc": ["columns", len(items) - 1], "msg": f"the final column '{FINAL_KEY}' must come last"})
    seen_keys: set[str] = set()
    seen_names: set[str] = set()
    for i, item in enumerate(items):
        if item.key is not None:
            if item.key not in current:
                errors.append({"loc": ["columns", i, "key"], "msg": "column not found in board"})
            elif item.key in seen_keys:
                errors.append({"loc": ["columns", i, "key"], "msg": "duplicated column"})
            seen_keys.add(item.key)
        name = item.name.strip()
        if not name or len(name) > COLUMN_NAME_MAX:
            errors.append({"loc": ["columns", i, "name"], "msg": f"1 to {COLUMN_NAME_MAX} characters"})
        elif name.casefold() in seen_names:
            errors.append({"loc": ["columns", i, "name"], "msg": "Já existe uma coluna com esse nome."})
        seen_names.add(name.casefold())
        if item.description is not None and len(item.description.strip()) > COLUMN_DESCRIPTION_MAX:
            errors.append({"loc": ["columns", i, "description"], "msg": f"at most {COLUMN_DESCRIPTION_MAX} characters"})
        # A new column has no agents yet: it can produce only after its agents are saved.
        handoff = _handoff_error(
            initial=i == 0,
            produces=item.handoff_produces,
            consumes=item.handoff_consumes,
            has_agents=bool(step_counts.get(item.key or "")),
        )
        if handoff is not None:
            errors.append({"loc": ["columns", i, *handoff["loc"]], "msg": handoff["msg"]})
    return errors


def _handoff_error(*, initial: bool, produces: bool, consumes: bool, has_agents: bool) -> dict[str, Any] | None:
    """Handoff rules of feature 027 (R11), shared by the columns PUT and the per-column route (D5):
    the initial column takes no handoff, and producing needs agents."""
    if initial and (produces or consumes):
        return {"loc": ["handoff"], "msg": "column_handoff_initial"}
    if produces and not has_agents:
        return {"loc": ["handoff_produces"], "msg": "column_handoff_requires_agents"}
    return None


async def _step_counts(session: AsyncSession, board_id: uuid.UUID) -> dict[str, int]:
    rows = await session.execute(
        select(PipelineStep.target, func.count()).where(PipelineStep.board_id == board_id).group_by(PipelineStep.target)
    )
    return {target: count for target, count in rows.all()}


async def replace_columns(session: AsyncSession, board: KanbanBoard, data: BoardColumnsUpdate) -> BoardColumnsRead:
    """Replaces the active columns, in order (R9). A free column left out is removed if it has no
    active cards: it only gets `removed_at` (R10) and loses its agents."""
    if data.expected_version != board.columns_version:
        raise ColumnsChangedError("As colunas mudaram desde a última leitura; recarregue e tente de novo")
    current = {c.key: c for c in await active_columns(session, board.id)}
    errors = _column_errors(data, current, await _step_counts(session, board.id))
    if errors:
        raise ColumnsInvalidError("Colunas inválidas", errors=errors)
    kept = {item.key for item in data.columns if item.key is not None}
    removed = [c for key, c in current.items() if key not in kept]
    counts = await column_card_counts(session, board.id)
    for column in removed:
        if counts.get(column.key):
            raise ColumnHasCardsError(
                f"Há {counts[column.key]} cards ativos nesta coluna. Mova-os antes de remover.",
                active_cards=counts[column.key],
                column=column.key,
            )
    now = utcnow()
    for column in removed:
        column.removed_at = now
        column.position = -1 - len(removed)  # out of the way of the active positions
    if removed:
        await session.execute(
            delete(PipelineStep).where(
                PipelineStep.board_id == board.id, PipelineStep.target.in_([c.key for c in removed])
            )
        )
    last = len(data.columns) - 1
    for position, item in enumerate(data.columns):
        if item.key is not None:
            column = current[item.key]
        else:
            column = BoardColumn(board_id=board.id, key=f"c_{secrets.token_hex(4)}", role=ColumnRole.FREE)
            session.add(column)
        column.name = item.name.strip()
        column.description = (item.description or "").strip() or None
        column.position = position
        # The final column has no next column, so it never auto-advances.
        column.auto_advance = item.auto_advance and position != last
        column.handoff_produces = item.handoff_produces
        column.handoff_consumes = item.handoff_consumes
    board.columns_version += 1
    await session.commit()
    await _broadcast(board.project_id)
    if removed:
        await manager.broadcast(board.project_id, AgentsChanged(project_id=board.project_id))
    return await get_columns(session, board)


async def set_column_auto_advance(
    session: AsyncSession, board: KanbanBoard, key: str, auto_advance: bool
) -> BoardColumnsRead:
    column = await get_active_column(session, board.id, key)
    column.auto_advance = auto_advance and column.role != ColumnRole.FINAL
    board.columns_version += 1
    await session.commit()
    await _broadcast(board.project_id)
    return await get_columns(session, board)


async def set_column_handoff(
    session: AsyncSession, board: KanbanBoard, key: str, data: HandoffUpdate
) -> BoardColumnsRead:
    """Changes only the flags sent and checks the resulting state with the rules of the columns PUT (D5)."""
    column = await get_active_column(session, board.id, key)
    produces = column.handoff_produces if data.handoff_produces is None else data.handoff_produces
    consumes = column.handoff_consumes if data.handoff_consumes is None else data.handoff_consumes
    error = _handoff_error(
        initial=column.role == ColumnRole.INITIAL,
        produces=produces,
        consumes=consumes,
        has_agents=bool((await _step_counts(session, board.id)).get(key)),
    )
    if error is not None:
        raise ColumnsInvalidError("Handoff inválido", errors=[error])
    column.handoff_produces = produces
    column.handoff_consumes = consumes
    board.columns_version += 1
    await session.commit()
    await _broadcast(board.project_id)
    return await get_columns(session, board)


# ---------- column pipelines ----------


def _step_read(step: PipelineStep, warnings: list[ManifestWarning] | None = None) -> StepRead:
    return StepRead(
        agent_id=step.agent_id,
        chain_previous=step.chain_previous,
        agent=AgentSummary.model_validate(step.agent),
        warnings=warnings or [],
    )


async def get_board_pipeline(session: AsyncSession, board: KanbanBoard) -> BoardPipelineRead:
    columns = await active_columns(session, board.id)
    steps = (
        await session.scalars(
            select(PipelineStep).where(PipelineStep.board_id == board.id).order_by(PipelineStep.position)
        )
    ).all()
    report = await context_validation.validate_chain(session, board)
    grouped: dict[str, list[StepRead]] = {}
    for step in steps:
        rows = grouped.setdefault(step.target, [])
        rows.append(_step_read(step, report.for_step(step.target, len(rows))))
    return BoardPipelineRead(columns={c.key: grouped.get(c.key, []) for c in columns})


async def _validate_steps(
    session: AsyncSession, board: KanbanBoard, columns: Mapping[str, Sequence[StepWrite]]
) -> None:
    keys = {c.key for c in await active_columns(session, board.id)}
    known = set(
        (
            await session.scalars(
                select(Agent.id).where(or_(Agent.project_id == board.project_id, Agent.project_id.is_(None)))
            )
        ).all()
    )
    errors: list[dict[str, object]] = []
    for key, steps in columns.items():
        if key not in keys:
            errors.append({"loc": ["columns", key], "msg": "Column not found in board"})
        errors += [
            {"loc": ["columns", key, i, "agent_id"], "msg": "Agent not found in project"}
            for i, s in enumerate(steps)
            if s.agent_id not in known
        ]
    if errors:
        raise ValidationFailed("Pipeline references unknown columns or agents", errors=errors)


async def update_board_pipeline(
    session: AsyncSession, board: KanbanBoard, data: BoardPipelineUpdate
) -> BoardPipelineRead:
    await _validate_steps(session, board, data.columns)
    producing = {c.key for c in await active_columns(session, board.id) if c.handoff_produces}
    emptied = [
        {"loc": ["columns", key], "msg": "column_handoff_requires_agents"}
        for key, steps in data.columns.items()
        if key in producing and not steps
    ]
    if emptied:
        raise ValidationFailed("Uma coluna que produz handoff precisa de ao menos um agente", errors=emptied)
    report = await context_validation.validate_chain(
        session, board, {key: [s.agent_id for s in steps] for key, steps in data.columns.items()}
    )
    # Only the columns being saved block: a chain already invalid in another column must not stop this save.
    blocking = [e for e in report.errors if e.column in data.columns]
    if blocking:
        raise ChainInvalidError("Cadeia inválida", errors=[e.as_error() for e in blocking])
    for key, steps in data.columns.items():
        await session.execute(
            delete(PipelineStep).where(PipelineStep.board_id == board.id, PipelineStep.target == key)
        )
        # Flush the delete first so the (board, target, position) unique key is free again.
        await session.flush()
        session.add_all(
            PipelineStep(
                project_id=board.project_id,
                board_id=board.id,
                scope=PipelineScope.COLUMN,
                target=key,
                position=i,
                agent_id=s.agent_id,
                chain_previous=s.chain_previous and i > 0,
            )
            for i, s in enumerate(steps)
        )
    await session.commit()
    session.expire_all()
    await session.refresh(board)
    # Agent usages and the column chains shown in open cards changed (feature 016).
    await manager.broadcast(board.project_id, AgentsChanged(project_id=board.project_id))
    return await get_board_pipeline(session, board)
