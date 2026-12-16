"""Service layer for personal notes, strictly scoped to the owning user (epic bc12fa44, D3, D4)."""

import uuid

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Note, NoteStatus
from app.models.mixins import utcnow
from app.schemas.note import NoteCreate, NotePage, NoteRead, NoteUpdate
from app.services import projects as project_service
from app.services.errors import NotFoundError, ValidationFailed


async def get_note(session: AsyncSession, user_id: uuid.UUID, note_id: uuid.UUID) -> Note:
    """Return a note owned by `user_id`, or raise 404 (prevents cross-user enumeration)."""
    note = await session.scalar(select(Note).where(Note.id == note_id, Note.user_id == user_id))
    if note is None:
        raise NotFoundError("Note not found")
    return note


async def list_notes(
    session: AsyncSession,
    user_id: uuid.UUID,
    *,
    status: NoteStatus | None = None,
    project_id: uuid.UUID | None = None,
    unassigned_only: bool = False,
    include_unassigned: bool = False,
    limit: int = 50,
    offset: int = 0,
) -> NotePage:
    """List notes owned by `user_id`, ordered by most recent activity (`updated_at DESC, id DESC`)."""
    if project_id is not None and unassigned_only:
        raise ValidationFailed(
            "project_id cannot be combined with unassigned_only",
            errors=[{"loc": ["query", "unassigned_only"], "msg": "cannot combine project_id with unassigned_only"}],
        )
    if include_unassigned and project_id is None:
        raise ValidationFailed(
            "include_unassigned requires project_id",
            errors=[{"loc": ["query", "include_unassigned"], "msg": "include_unassigned requires project_id"}],
        )

    stmt = select(Note).where(Note.user_id == user_id)
    if status is not None:
        stmt = stmt.where(Note.status == status)
    if unassigned_only:
        stmt = stmt.where(Note.project_id.is_(None))
    elif project_id is not None:
        if include_unassigned:
            stmt = stmt.where(or_(Note.project_id == project_id, Note.project_id.is_(None)))
        else:
            stmt = stmt.where(Note.project_id == project_id)

    stmt = stmt.order_by(Note.updated_at.desc(), Note.id.desc()).offset(offset).limit(limit + 1)
    rows = list((await session.scalars(stmt)).all())
    next_offset = offset + limit if len(rows) > limit else None
    return NotePage(items=[NoteRead.model_validate(row) for row in rows[:limit]], next_offset=next_offset)


async def create_note(session: AsyncSession, user_id: uuid.UUID, data: NoteCreate) -> Note:
    """Create a note for `user_id`, validating optional `project_id` existence without repo_access."""
    if data.project_id is not None:
        await project_service.get_project(session, data.project_id)

    note = Note(
        user_id=user_id,
        project_id=data.project_id,
        text=data.text,
        status=NoteStatus.ACTIVE,
    )
    session.add(note)
    await session.commit()
    await session.refresh(note)
    return note


async def update_note(session: AsyncSession, user_id: uuid.UUID, note_id: uuid.UUID, data: NoteUpdate) -> Note:
    """Partially update `text` and/or `project_id` on a note owned by `user_id`."""
    note = await get_note(session, user_id, note_id)
    changed = False

    if "text" in data.model_fields_set and data.text is not None:
        if note.text != data.text:
            note.text = data.text
            changed = True

    if "project_id" in data.model_fields_set:
        if data.project_id is not None:
            await project_service.get_project(session, data.project_id)
        if note.project_id != data.project_id:
            note.project_id = data.project_id
            changed = True

    if changed:
        note.updated_at = utcnow()
        await session.commit()
        await session.refresh(note)

    return note


async def archive_note(session: AsyncSession, user_id: uuid.UUID, note_id: uuid.UUID) -> Note:
    """Archive a note; idempotent when already archived (preserves original `archived_at`)."""
    note = await get_note(session, user_id, note_id)
    if note.status == NoteStatus.ARCHIVED:
        return note

    now = utcnow()
    note.status = NoteStatus.ARCHIVED
    note.archived_at = now
    note.updated_at = now
    await session.commit()
    await session.refresh(note)
    return note


async def reopen_note(session: AsyncSession, user_id: uuid.UUID, note_id: uuid.UUID) -> Note:
    """Reopen an archived note; idempotent when already active."""
    note = await get_note(session, user_id, note_id)
    if note.status == NoteStatus.ACTIVE:
        return note

    note.status = NoteStatus.ACTIVE
    note.archived_at = None
    note.updated_at = utcnow()
    await session.commit()
    await session.refresh(note)
    return note
