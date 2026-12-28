"""Discover ideas (feature 019, contracts/discover-api.md)."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Query, status

from app.api.deps import SessionDep
from app.core.current_user import CurrentUserDep
from app.models import IdeaStatus
from app.schemas.agents import FallbackLogsRead
from app.schemas.discover import (
    IdeaAnswersCreate,
    IdeaConfirm,
    IdeaConfirmed,
    IdeaCreate,
    IdeaFileContentRead,
    IdeaFilesAdded,
    IdeaFilesCreate,
    IdeaLinkCreate,
    IdeaMessageCreate,
    IdeaPage,
    IdeaRead,
    IdeaStart,
    IdeaTextUpdate,
    IdeaTitleUpdate,
    IdeaTurnFallbackItem,
    RestartPreview,
)
from app.services import discover as service
from app.services import projects as project_service
from app.services import repo_access

router = APIRouter(tags=["discover"])


async def _require_dispatch_access(
    session: SessionDep, user: CurrentUserDep, idea_id: uuid.UUID, *, action: str
) -> None:
    """A turn is a dispatch: refused when GitHub denies the user the idea's repository (D2, D6)."""
    idea = await service.get_idea(session, idea_id)
    await repo_access.require_dispatch_access(session, user, idea.project_id, action=action)


@router.get("/projects/{project_id}/ideas", response_model=IdeaPage)
async def list_ideas(
    project_id: uuid.UUID,
    session: SessionDep,
    status_filter: Annotated[list[IdeaStatus] | None, Query(alias="status")] = None,
    q: Annotated[str | None, Query(description="Texto do título, sem acentos nem maiúsculas")] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> IdeaPage:
    """Most recent activity first; `next_offset` is null on the last page."""
    await project_service.get_project(session, project_id)
    return await service.list_ideas(session, project_id, status_filter, limit, offset, q)


@router.post("/projects/{project_id}/ideas", response_model=IdeaRead, status_code=status.HTTP_201_CREATED)
async def create_idea(project_id: uuid.UUID, data: IdeaCreate, session: SessionDep, user: CurrentUserDep) -> IdeaRead:
    """Registers the idea `awaiting` its refinement: no message, turn or agent is involved (D1)."""
    await project_service.get_project(session, project_id)
    await repo_access.require_dispatch_access(session, user, project_id, action="discover.create_idea")
    return await service.create_idea(session, project_id, data.text, user.id)


@router.get("/ideas/{idea_id}", response_model=IdeaRead)
async def get_idea(idea_id: uuid.UUID, session: SessionDep) -> IdeaRead:
    return await service.get_idea_read(session, idea_id)


@router.get("/ideas/{idea_id}/turn-fallbacks", response_model=list[IdeaTurnFallbackItem])
async def list_turn_fallbacks(idea_id: uuid.UUID, session: SessionDep) -> list[IdeaTurnFallbackItem]:
    """Fallback metadata of the idea's turns that triggered fallback, without usage, cost or logs (D6)."""
    return await service.list_turn_fallbacks(session, idea_id)


@router.get("/ideas/{idea_id}/turns/{turn_id}/fallback-logs", response_model=FallbackLogsRead)
async def get_turn_fallback_logs(idea_id: uuid.UUID, turn_id: uuid.UUID, session: SessionDep) -> FallbackLogsRead:
    """Redacted tail logs (up to 256 KB) of a turn's failed primary attempt, loaded on demand (D6)."""
    return await service.get_turn_fallback_logs(session, idea_id, turn_id)


@router.patch("/ideas/{idea_id}", response_model=IdeaRead)
async def update_idea_text(idea_id: uuid.UUID, data: IdeaTextUpdate, session: SessionDep) -> IdeaRead:
    """Edits the text of an `awaiting` idea; any user may, and nothing is dispatched (D6)."""
    return await service.update_idea_text(session, idea_id, data.text, data.expected_revision)


@router.put("/ideas/{idea_id}/title", response_model=IdeaRead)
async def update_idea_title(
    idea_id: uuid.UUID, data: IdeaTitleUpdate, session: SessionDep, user: CurrentUserDep
) -> IdeaRead:
    """Adjusts the title of an `awaiting` or `refining` idea; any user may. Nothing is dispatched, so it needs
    no runner, agent or repository access (D2). The channel of the logs is how the caller signed in: the
    browser session is `web`, a personal token (the assistant) is `assistant` (D9)."""
    channel = "web" if user.auth_method == "session" else "assistant"
    return await service.update_idea_title(session, idea_id, data.title, data.expected_title, user.id, channel)


@router.post("/ideas/{idea_id}/start", response_model=IdeaRead, status_code=status.HTTP_202_ACCEPTED)
async def start_refinement(
    idea_id: uuid.UUID, data: IdeaStart, session: SessionDep, user: CurrentUserDep
) -> IdeaRead:
    """Starts the refinement of an `awaiting` idea: the only trigger of the agent. Any user may; the turn runs
    on the runners of who starts it, and the start is refused (409 `idea_changed`) when the text or the context
    changed since the revision the confirmation summarized (D6, D7)."""
    await _require_dispatch_access(session, user, idea_id, action="discover.start_refinement")
    return await service.start_refinement(session, idea_id, data.expected_revision, user.id)


@router.post("/ideas/{idea_id}/files", response_model=IdeaFilesAdded)
async def add_idea_files(
    idea_id: uuid.UUID, data: IdeaFilesCreate, session: SessionDep, user: CurrentUserDep
) -> IdeaFilesAdded:
    """Attaches Markdown files to an `awaiting` idea; each one is checked on its own and the ones refused come
    back in `rejected` (status 200 even when none was taken). Any user may attach (D3, D4)."""
    return await service.add_idea_files(session, idea_id, [(f.name, f.content) for f in data.files], user.id)


@router.post("/ideas/{idea_id}/links", response_model=IdeaRead, status_code=status.HTTP_201_CREATED)
async def add_idea_link(
    idea_id: uuid.UUID, data: IdeaLinkCreate, session: SessionDep, user: CurrentUserDep
) -> IdeaRead:
    """Attaches a reference link to an `awaiting` idea; a refused one is a 422 (`link_invalid`, `link_duplicate`)
    or a 409 (`idea_context_limit`). The address is never opened. Any user may attach (D3, D5)."""
    return await service.add_idea_link(session, idea_id, data.url, data.title, data.description, user.id)


@router.delete("/ideas/{idea_id}/links/{link_id}", response_model=IdeaRead)
async def remove_idea_link(idea_id: uuid.UUID, link_id: uuid.UUID, session: SessionDep) -> IdeaRead:
    """Removes a link of an `awaiting` idea, whoever attached it (D3, D5)."""
    return await service.remove_idea_link(session, idea_id, link_id)


@router.get("/ideas/{idea_id}/files/{file_id}", response_model=IdeaFileContentRead)
async def get_idea_file(idea_id: uuid.UUID, file_id: uuid.UUID, session: SessionDep) -> IdeaFileContentRead:
    """A file with its content, at any stage of the idea and with the access of `GET /ideas/{id}` (D3)."""
    return await service.get_idea_file(session, idea_id, file_id)


@router.delete("/ideas/{idea_id}/files/{file_id}", response_model=IdeaRead)
async def delete_idea_file(idea_id: uuid.UUID, file_id: uuid.UUID, session: SessionDep) -> IdeaRead:
    """Takes a file out of the context of an `awaiting` idea; any user may, and nothing is dispatched (D3)."""
    return await service.delete_idea_file(session, idea_id, file_id)


@router.post("/ideas/{idea_id}/messages", response_model=IdeaRead, status_code=status.HTTP_202_ACCEPTED)
async def send_message(
    idea_id: uuid.UUID, data: IdeaMessageCreate, session: SessionDep, user: CurrentUserDep
) -> IdeaRead:
    """The turn runs on the runners of the user who sent the message (D1)."""
    await _require_dispatch_access(session, user, idea_id, action="discover.send_message")
    return await service.send_message(session, idea_id, data.text, user.id)


@router.post("/ideas/{idea_id}/answers", response_model=IdeaRead, status_code=status.HTTP_202_ACCEPTED)
async def answer_questions(
    idea_id: uuid.UUID, data: IdeaAnswersCreate, session: SessionDep, user: CurrentUserDep
) -> IdeaRead:
    await _require_dispatch_access(session, user, idea_id, action="discover.answer_questions")
    return await service.answer_questions(session, idea_id, data.question_message_id, data.answers, user.id)


@router.post(
    "/ideas/{idea_id}/messages/{message_id}/retry", response_model=IdeaRead, status_code=status.HTTP_202_ACCEPTED
)
async def retry_message(
    idea_id: uuid.UUID, message_id: uuid.UUID, session: SessionDep, user: CurrentUserDep
) -> IdeaRead:
    await _require_dispatch_access(session, user, idea_id, action="discover.retry_message")
    return await service.retry_message(session, idea_id, message_id, user.id)


@router.get("/ideas/{idea_id}/messages/{message_id}/restart-preview", response_model=RestartPreview)
async def restart_preview(idea_id: uuid.UUID, message_id: uuid.UUID, session: SessionDep) -> RestartPreview:
    """What restarting from this agent reply would discard; the restart checks everything again."""
    return await service.restart_preview(session, idea_id, message_id)


@router.post(
    "/ideas/{idea_id}/messages/{message_id}/restart", response_model=IdeaRead, status_code=status.HTTP_202_ACCEPTED
)
async def restart_from(
    idea_id: uuid.UUID, message_id: uuid.UUID, session: SessionDep, user: CurrentUserDep
) -> IdeaRead:
    """Archives the reply and everything after it, and asks the agent again for the message before it."""
    await _require_dispatch_access(session, user, idea_id, action="discover.restart_from")
    return await service.restart_from(session, idea_id, message_id, user.id)


@router.post("/ideas/{idea_id}/turns/{turn_id}/cancel", response_model=IdeaRead)
async def cancel_turn(idea_id: uuid.UUID, turn_id: uuid.UUID, session: SessionDep) -> IdeaRead:
    return await service.cancel_turn(session, idea_id, turn_id)


@router.post(
    "/ideas/{idea_id}/turns/{turn_id}/retry", response_model=IdeaRead, status_code=status.HTTP_202_ACCEPTED
)
async def retry_turn(
    idea_id: uuid.UUID, turn_id: uuid.UUID, session: SessionDep, user: CurrentUserDep
) -> IdeaRead:
    """Runs the idea's latest failed turn (chat, close or tech_close) again, preserving its kind."""
    await _require_dispatch_access(session, user, idea_id, action="discover.retry_turn")
    return await service.retry_turn(session, idea_id, turn_id)


@router.post("/ideas/{idea_id}/close", response_model=IdeaRead, status_code=status.HTTP_202_ACCEPTED)
async def close_idea(idea_id: uuid.UUID, session: SessionDep, user: CurrentUserDep) -> IdeaRead:
    """Starts the close turn; the PRD draft lands on the idea when it finishes."""
    await _require_dispatch_access(session, user, idea_id, action="discover.close_idea")
    return await service.close_idea(session, idea_id, user.id)


@router.post("/ideas/{idea_id}/confirm", response_model=IdeaConfirmed, status_code=status.HTTP_201_CREATED)
async def confirm_idea(
    idea_id: uuid.UUID, data: IdeaConfirm, session: SessionDep, user: CurrentUserDep
) -> IdeaConfirmed:
    """Creates the epic from the reviewed values (not the stored draft) and closes the idea."""
    return await service.confirm_idea(session, idea_id, data, user.id)


@router.post("/ideas/{idea_id}/discard", response_model=IdeaRead)
async def discard_idea(idea_id: uuid.UUID, session: SessionDep) -> IdeaRead:
    return await service.discard_idea(session, idea_id)
