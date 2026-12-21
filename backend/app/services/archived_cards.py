"""Finalized cards listing: server-side filters, total and deterministic pagination (D2, D3, D5, D13)."""

import uuid
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any, Literal, cast
from zoneinfo import ZoneInfo

from sqlalchemy import ColumnElement, and_, case, exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Epic, KanbanBoard, TaskCard, User
from app.schemas.task_card import (
    ArchivedCardFilters,
    ArchivedCardPage,
    ArchivedEpicOption,
    RequestedByRead,
    TaskCardRead,
)
from app.services import cards as card_service
from app.services.errors import ValidationFailed
from app.services.local_days import LocalDayOutOfRangeError, load_timezone, start_of_local_day

NONE_FILTER = "none"
FilterValue = uuid.UUID | Literal["none"]

# Explicit accent and ASCII case folding shared by SQL and Python: SQLite has no `unaccent`, its
# `lower()` folds only ASCII, and Python's `str.lower()` folds Unicode, so neither side relies on
# `lower()`. Every mapped character becomes its lowercase ASCII counterpart; characters outside the
# map only match exactly (D3).
_ACCENT_MAP: dict[str, str] = {
    "á": "a",
    "à": "a",
    "â": "a",
    "ã": "a",
    "ä": "a",
    "å": "a",
    "Á": "a",
    "À": "a",
    "Â": "a",
    "Ã": "a",
    "Ä": "a",
    "Å": "a",
    "é": "e",
    "è": "e",
    "ê": "e",
    "ë": "e",
    "É": "e",
    "È": "e",
    "Ê": "e",
    "Ë": "e",
    "í": "i",
    "ì": "i",
    "î": "i",
    "ï": "i",
    "Í": "i",
    "Ì": "i",
    "Î": "i",
    "Ï": "i",
    "ó": "o",
    "ò": "o",
    "ô": "o",
    "õ": "o",
    "ö": "o",
    "Ó": "o",
    "Ò": "o",
    "Ô": "o",
    "Õ": "o",
    "Ö": "o",
    "ú": "u",
    "ù": "u",
    "û": "u",
    "ü": "u",
    "Ú": "u",
    "Ù": "u",
    "Û": "u",
    "Ü": "u",
    "ý": "y",
    "ÿ": "y",
    "Ý": "y",
    "Ÿ": "y",
    "ç": "c",
    "Ç": "c",
    "ñ": "n",
    "Ñ": "n",
}
_ASCII_CASE_MAP: dict[str, str] = {
    chr(code): chr(code + 32) for code in range(ord("A"), ord("Z") + 1)
}
_FOLD_MAP: dict[str, str] = {**_ACCENT_MAP, **_ASCII_CASE_MAP}
_SEARCH_TABLE = str.maketrans(_FOLD_MAP)


def normalize_search_text(text: str) -> str:
    """Case and accent folded text, matching what the SQL expression computes."""
    return text.translate(_SEARCH_TABLE)


def _folded_title() -> ColumnElement[str]:
    expression: Any = TaskCard.title
    for source, target in _FOLD_MAP.items():
        expression = func.replace(expression, source, target)
    return cast(ColumnElement[str], expression)


@dataclass(frozen=True)
class ArchivedCardFilter:
    q: str | None
    date_from: date | None
    date_to: date | None
    tz: ZoneInfo | None
    epic_id: FilterValue | None
    requested_by_id: FilterValue | None
    limit: int
    offset: int


def _parse_filter_value(
    raw: str | None, field: str, errors: list[dict[str, Any]]
) -> FilterValue | None:
    if raw is None:
        return None
    if raw == NONE_FILTER:
        return "none"
    try:
        return uuid.UUID(raw)
    except ValueError:
        errors.append({"loc": ["query", field], "msg": "Must be a UUID or `none`"})
        return None


def parse_archived_filters(
    *,
    q: str | None,
    date_from: date | None,
    date_to: date | None,
    tz_name: str | None,
    epic_id: str | None,
    requested_by_id: str | None,
    limit: int,
    offset: int,
) -> ArchivedCardFilter:
    """Validates and normalizes the archived-cards query parameters (D3, D5, D13)."""
    errors: list[dict[str, Any]] = []
    epic = _parse_filter_value(epic_id, "epic_id", errors)
    requester = _parse_filter_value(requested_by_id, "requested_by_id", errors)
    tz: ZoneInfo | None = None
    if tz_name is not None:
        tz = load_timezone(tz_name)
        if tz is None:
            errors.append({"loc": ["query", "tz"], "msg": "Unknown time zone"})
    elif date_from is not None or date_to is not None:
        errors.append({"loc": ["query", "tz"], "msg": "`tz` is required with `from` or `to`"})
    if date_from is not None and date_to is not None and date_from > date_to:
        errors.append({"loc": ["query", "from"], "msg": "`from` must not be after `to`"})
    if tz is not None:
        if date_from is not None:
            try:
                start_of_local_day(date_from, tz)
            except (OverflowError, LocalDayOutOfRangeError):
                errors.append(
                    {"loc": ["query", "from"], "msg": "`from` is outside the supported date range"}
                )
        if date_to is not None:
            try:
                start_of_local_day(date_to + timedelta(days=1), tz)
            except (OverflowError, LocalDayOutOfRangeError):
                errors.append(
                    {"loc": ["query", "to"], "msg": "`to` is outside the supported date range"}
                )
    if errors:
        raise ValidationFailed("Invalid archived cards query", errors=errors)
    term = q.strip() if q is not None else ""
    return ArchivedCardFilter(
        q=term or None,
        date_from=date_from,
        date_to=date_to,
        tz=tz,
        epic_id=epic,
        requested_by_id=requester,
        limit=limit,
        offset=offset,
    )


def _search_condition(project_id: uuid.UUID, term: str) -> ColumnElement[bool]:
    normalized = normalize_search_text(term)
    title_match = _folded_title().contains(normalized, autoescape=True)
    parsed = card_service.parse_card_key(term)
    if parsed is None:
        return title_match
    prefix, number = parsed
    board_ids = select(KanbanBoard.id).where(
        KanbanBoard.project_id == project_id,
        func.upper(KanbanBoard.prefix) == prefix,
    )
    key_match = and_(TaskCard.board_id.in_(board_ids), TaskCard.number == number)
    return or_(title_match, key_match)


def _conditions(project_id: uuid.UUID, filters: ArchivedCardFilter) -> list[ColumnElement[bool]]:
    conditions: list[ColumnElement[bool]] = [
        TaskCard.project_id == project_id,
        TaskCard.is_archived.is_(True),
    ]
    if filters.epic_id == NONE_FILTER:
        conditions.append(TaskCard.epic_id.is_(None))
    elif filters.epic_id is not None:
        conditions.append(TaskCard.epic_id == filters.epic_id)
    if filters.requested_by_id == NONE_FILTER:
        conditions.append(TaskCard.requested_by_id.is_(None))
    elif filters.requested_by_id is not None:
        conditions.append(TaskCard.requested_by_id == filters.requested_by_id)
    if filters.q is not None:
        conditions.append(_search_condition(project_id, filters.q))
    if filters.tz is not None:
        if filters.date_from is not None:
            conditions.append(
                TaskCard.archived_at >= start_of_local_day(filters.date_from, filters.tz)
            )
        if filters.date_to is not None:
            end = start_of_local_day(filters.date_to + timedelta(days=1), filters.tz)
            conditions.append(TaskCard.archived_at < end)
    return conditions


async def list_archived_cards(
    session: AsyncSession, project_id: uuid.UUID, filters: ArchivedCardFilter
) -> ArchivedCardPage:
    """One page of the project's finalized cards, newest archive first (D2, D5, D13)."""
    conditions = _conditions(project_id, filters)
    total = int(
        await session.scalar(select(func.count()).select_from(TaskCard).where(*conditions)) or 0
    )
    rows = (
        await session.scalars(
            select(TaskCard)
            .where(*conditions)
            .order_by(TaskCard.archived_at.desc(), TaskCard.id.desc())
            .offset(filters.offset)
            .limit(filters.limit + 1)
        )
    ).all()
    page = rows[: filters.limit]
    return ArchivedCardPage(
        items=[TaskCardRead.model_validate(card) for card in page],
        total=total,
        next_offset=filters.offset + filters.limit if len(rows) > filters.limit else None,
    )

def _requester_label(user: User) -> str | None:
    return user.name or user.github_login


def _requester_sort_key(user: User) -> tuple[bool, str, str, str]:
    label = _requester_label(user)
    return (label is None, (label or "").casefold(), label or "", str(user.id))


async def list_archived_filters(
    session: AsyncSession, project_id: uuid.UUID
) -> ArchivedCardFilters:
    """Epics and requesters with finalized cards in the project, plus unrequested presence (D4).

    Always computed over every archived card of the project, without cascading: a filter choice
    stays available while the user narrows the listing.
    """
    archived = (TaskCard.project_id == project_id, TaskCard.is_archived.is_(True))
    epic_rows = (
        await session.execute(
            select(Epic.id, Epic.title, Epic.archived_at)
            .where(
                Epic.project_id == project_id,
                exists(select(TaskCard.id).where(TaskCard.epic_id == Epic.id, *archived)),
            )
            .order_by(
                case((Epic.archived_at.is_not(None), 1), else_=0),
                func.lower(Epic.title),
                Epic.title,
                Epic.id,
            )
        )
    ).all()
    users = (
        await session.scalars(
            select(User).where(
                exists(
                    select(TaskCard.id).where(TaskCard.requested_by_id == User.id, *archived)
                )
            )
        )
    ).all()
    has_unrequested = (
        await session.scalar(
            select(TaskCard.id)
            .where(*archived, TaskCard.requested_by_id.is_(None))
            .limit(1)
        )
    ) is not None
    return ArchivedCardFilters(
        epics=[
            ArchivedEpicOption(id=epic_id, title=title, archived=archived_at is not None)
            for epic_id, title, archived_at in epic_rows
        ],
        requesters=[
            RequestedByRead(id=user.id, name=_requester_label(user))
            for user in sorted(users, key=_requester_sort_key)
        ],
        has_unrequested=has_unrequested,
    )
