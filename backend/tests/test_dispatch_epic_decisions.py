"""The decisions a card's prompt cites are the epic's active ones: removed decisions are history only (AD-510)."""

import uuid

from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Epic, TaskCard
from app.services.orchestrator import Orchestrator
from tests.conftest import make_epic, make_epic_cards, make_project, run_db, seed_decisions, set_card


def test_dispatch_cites_only_active_decisions_of_the_card(client: TestClient) -> None:
    project = make_project(client)
    epic = make_epic(client, project["id"])
    seed_decisions(epic["id"], ["D1", "D2", "D3", "D4"], removed=("D3",))
    card = make_epic_cards(client, project["id"], epic["id"], ["Implementar"])[0]
    # D3 was linked and removed later; D4 is active but not linked to the card.
    set_card(card["id"], decision_keys=["D1", "D3"])

    async def work(session: AsyncSession) -> list[tuple[str, str]]:
        stored = await session.get(TaskCard, uuid.UUID(card["id"]))
        owner = await session.get(Epic, uuid.UUID(epic["id"]))
        assert stored is not None and owner is not None
        dispatched = await Orchestrator._dispatch_epic(session, stored, owner, None)
        assert dispatched is not None
        return [(d.key, d.title) for d in dispatched.decisions]

    assert run_db(work) == [("D1", "Decisão D1")]
