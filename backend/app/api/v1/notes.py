"""Personal notes REST API (/api/v1/notes, epic bc12fa44, D3, D4)."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Query, status

from app.api.deps import SessionDep
from app.core.current_user import CurrentUserDep
from app.models import NoteStatus
from app.schemas.note import NoteCreate, NotePage, NoteRead, NoteUpdate
from app.services import notes as service

router = APIRouter(prefix="/notes", tags=["notes"])


@router.get("", response_model=NotePage)
async def list_notes(
    session: SessionDep,
    user: CurrentUserDep,
    status_filter: Annotated[NoteStatus | None, Query(alias="status")] = None,
    project_id: Annotated[uuid.UUID | None, Query()] = None,
    unassigned_only: Annotated[bool, Query()] = False,
    include_unassigned: Annotated[bool, Query()] = False,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> NotePage:
    """List personal notes owned by the authenticated user, most recently updated first."""
    return await service.list_notes(
        session,
        user.id,
        status=status_filter,
        project_id=project_id,
        unassigned_only=unassigned_only,
        include_unassigned=include_unassigned,
        limit=limit,
        offset=offset,
    )


@router.get("/{note_id}", response_model=NoteRead)
async def get_note(note_id: uuid.UUID, session: SessionDep, user: CurrentUserDep) -> NoteRead:
    """Read a single note owned by the authenticated user (404 otherwise)."""
    note = await service.get_note(session, user.id, note_id)
    return NoteRead.model_validate(note)


@router.post("", response_model=NoteRead, status_code=status.HTTP_201_CREATED)
async def create_note(data: NoteCreate, session: SessionDep, user: CurrentUserDep) -> NoteRead:
    """Create a personal note, optionally linked to an existing project."""
    note = await service.create_note(session, user.id, data)
    return NoteRead.model_validate(note)


@router.patch("/{note_id}", response_model=NoteRead)
async def update_note(
    note_id: uuid.UUID, data: NoteUpdate, session: SessionDep, user: CurrentUserDep
) -> NoteRead:
    """Partially update a personal note's text and/or project link."""
    note = await service.update_note(session, user.id, note_id, data)
    return NoteRead.model_validate(note)


@router.post("/{note_id}/archive", response_model=NoteRead)
async def archive_note(note_id: uuid.UUID, session: SessionDep, user: CurrentUserDep) -> NoteRead:
    """Archive a personal note (idempotent, preserves original `archived_at`)."""
    note = await service.archive_note(session, user.id, note_id)
    return NoteRead.model_validate(note)


@router.post("/{note_id}/reopen", response_model=NoteRead)
async def reopen_note(note_id: uuid.UUID, session: SessionDep, user: CurrentUserDep) -> NoteRead:
    """Reopen an archived personal note (idempotent, clears `archived_at`)."""
    note = await service.reopen_note(session, user.id, note_id)
    return NoteRead.model_validate(note)
