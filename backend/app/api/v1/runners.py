"""The current user's Local Runner machines: the /runner page (D12, RF-14, RF-16)."""

import uuid

from fastapi import APIRouter, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import SessionDep
from app.core.current_user import CurrentUserDep
from app.schemas.runner import RunnerRead, RunnersMe, RunnerUpdate
from app.schemas.ws_messages import RunnerConfig
from app.services import clones as clone_service
from app.services import runners as runner_service
from app.services.connection_manager import manager
from app.services.orchestrator import orchestrator

router = APIRouter(prefix="/runners", tags=["runners"])


async def _read(session: AsyncSession, owner_id: uuid.UUID) -> list[RunnerRead]:
    live = {conn.runner_id: conn for conn in manager.runners_of(owner_id)}
    return await runner_service.read_runners(session, owner_id, live)


@router.get("/me", response_model=RunnersMe)
async def my_runners(user: CurrentUserDep, session: SessionDep) -> RunnersMe:
    """The user's machines, online or not; never another user's (D8)."""
    return RunnersMe(runners=await _read(session, user.id))


@router.patch("/{runner_id}", response_model=RunnerRead)
async def update_runner(
    runner_id: uuid.UUID, body: RunnerUpdate, user: CurrentUserDep, session: SessionDep
) -> RunnerRead:
    """Changes the machine's `max_parallel` (1..8, D6). A connected machine gets RUNNER_CONFIG and follows
    it without reconnecting; the owner's queue then drains into any slot that opened (CA-07)."""
    runner = await runner_service.set_max_parallel(session, user.id, runner_id, body.max_parallel)
    conn = manager.get_runner(runner.id)
    if conn is not None:
        conn.max_parallel = runner.max_parallel
        await manager.send_to_runner(conn, RunnerConfig(max_parallel=runner.max_parallel))
    await orchestrator.drain_queue(user.id)
    # The owner's other tabs on /runner refetch the machine on it.
    await orchestrator.notify_runner_status(user.id)
    return next(r for r in await _read(session, user.id) if r.id == runner.id)


@router.post("/{runner_id}/rescan", response_model=RunnerRead, status_code=status.HTTP_202_ACCEPTED)
async def rescan_runner(runner_id: uuid.UUID, user: CurrentUserDep, session: SessionDep) -> RunnerRead:
    """"Verificar agora" on the machine (RF-26, epic 2866c246, D5): the runner scans its root, re-detects
    harnesses and measures every project it serves, answering with RUNNER_REPOS and REPO_STATS. Another
    user's machine is refused with 403 (RNF-02), an offline one with 409."""
    runner = await clone_service.rescan(session, user.id, runner_id)
    return next(r for r in await _read(session, user.id) if r.id == runner.id)
