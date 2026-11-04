import uuid

from fastapi import APIRouter, status

from app.api.deps import SessionDep
from app.schemas.board import (
    AutoAdvanceUpdate,
    BoardColumnsRead,
    BoardColumnsUpdate,
    BoardCreate,
    BoardPipelineRead,
    BoardPipelineUpdate,
    BoardRead,
    BoardUpdate,
    HandoffUpdate,
)
from app.services import boards as service
from app.services import projects as project_service

router = APIRouter(tags=["boards"])


@router.get("/projects/{project_id}/boards", response_model=list[BoardRead])
async def list_boards(project_id: uuid.UUID, session: SessionDep) -> list[BoardRead]:
    """The project's boards: the default first, then by creation."""
    await project_service.get_project(session, project_id)
    return await service.read_boards(session, project_id)


@router.get("/projects/{project_id}/boards/by-prefix/{prefix}", response_model=BoardRead)
async def get_board_by_prefix(project_id: uuid.UUID, prefix: str, session: SessionDep) -> BoardRead:
    return await service.read_board(session, await service.get_board_by_prefix(session, project_id, prefix))


@router.post("/projects/{project_id}/boards", response_model=BoardRead, status_code=status.HTTP_201_CREATED)
async def create_board(project_id: uuid.UUID, data: BoardCreate, session: SessionDep) -> BoardRead:
    await project_service.get_project(session, project_id)
    return await service.read_board(session, await service.create_board(session, project_id, data))


@router.get("/boards/{board_id}", response_model=BoardRead)
async def get_board(board_id: uuid.UUID, session: SessionDep) -> BoardRead:
    return await service.read_board(session, await service.get_board(session, board_id))


@router.patch("/boards/{board_id}", response_model=BoardRead)
async def update_board(board_id: uuid.UUID, data: BoardUpdate, session: SessionDep) -> BoardRead:
    board = await service.update_board(session, await service.get_board(session, board_id), data)
    return await service.read_board(session, board)


@router.delete("/boards/{board_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_board(board_id: uuid.UUID, session: SessionDep) -> None:
    await service.delete_board(session, await service.get_board(session, board_id))


@router.get("/boards/{board_id}/columns", response_model=BoardColumnsRead)
async def get_columns(board_id: uuid.UUID, session: SessionDep) -> BoardColumnsRead:
    return await service.get_columns(session, await service.get_board(session, board_id))


@router.put("/boards/{board_id}/columns", response_model=BoardColumnsRead)
async def replace_columns(board_id: uuid.UUID, data: BoardColumnsUpdate, session: SessionDep) -> BoardColumnsRead:
    """Replaces the ordered list of columns (adds, renames, reorders and removes) in one save."""
    return await service.replace_columns(session, await service.get_board(session, board_id), data)


@router.put("/boards/{board_id}/columns/{key}/auto-advance", response_model=BoardColumnsRead)
async def set_auto_advance(
    board_id: uuid.UUID, key: str, data: AutoAdvanceUpdate, session: SessionDep
) -> BoardColumnsRead:
    board = await service.get_board(session, board_id)
    return await service.set_column_auto_advance(session, board, key, data.auto_advance)


@router.put("/boards/{board_id}/columns/{key}/handoff", response_model=BoardColumnsRead)
async def set_handoff(board_id: uuid.UUID, key: str, data: HandoffUpdate, session: SessionDep) -> BoardColumnsRead:
    """Sets the handoff flags of one column; the flags left out keep their value (D5)."""
    board = await service.get_board(session, board_id)
    return await service.set_column_handoff(session, board, key, data)


@router.get("/boards/{board_id}/pipeline", response_model=BoardPipelineRead)
async def get_pipeline(board_id: uuid.UUID, session: SessionDep) -> BoardPipelineRead:
    return await service.get_board_pipeline(session, await service.get_board(session, board_id))


@router.put("/boards/{board_id}/pipeline", response_model=BoardPipelineRead)
async def update_pipeline(board_id: uuid.UUID, data: BoardPipelineUpdate, session: SessionDep) -> BoardPipelineRead:
    """Partial update: replaces the agents of the columns present."""
    return await service.update_board_pipeline(session, await service.get_board(session, board_id), data)
