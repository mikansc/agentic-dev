"""From an approved technical epic to its feature branch, ADRs, draft PR and cards (feature 029, US4).

Until US4 lands, approving only moves the epic to `preparing`: `start_preparation` is the hook the
approval calls, and does nothing yet.
"""

import logging

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Epic

logger = logging.getLogger(__name__)


async def start_preparation(session: AsyncSession, epic: Epic) -> None:
    """Prepares an approved epic (feature branch, ADRs, PR, cards). Not implemented yet: a no-op."""
    logger.info("Epic %s approved at revision %s; preparation comes with US4", epic.id, epic.approved_revision)
