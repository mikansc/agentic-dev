"""The default agent of each project stage (feature 030, research R1, R2 and R8)."""

import uuid
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Agent, PipelineScope, PipelineStep, Project
from app.services.agent_presets import CARD_GENERATOR, TECHNICAL_ARCHITECT
from app.services.default_agents import ensure_default_agents, ensure_stage_default
from tests.conftest import make_project, run_db

TECHNICAL = "Arquiteto técnico"
TECHNICAL_FALLBACK = "Arquiteto técnico (padrão)"
CARDS = "Gerador de cards"
CARDS_FALLBACK = "Gerador de cards (padrão)"


def bare_project(client: TestClient) -> uuid.UUID:
    """A project with no agents and no project-level steps, as before feature 030 seeded them."""
    pid = uuid.UUID(make_project(client)["id"])

    async def strip(session: AsyncSession) -> None:
        await session.execute(delete(PipelineStep).where(PipelineStep.project_id == pid))
        await session.execute(delete(Agent).where(Agent.project_id == pid))

    run_db(strip)
    return pid


def add_agent(pid: uuid.UUID | None, name: str, *, can_write: bool = False, command: str | None = None) -> uuid.UUID:
    aid = uuid.uuid4()

    async def add(session: AsyncSession) -> None:
        session.add(
            Agent(id=aid, project_id=pid, name=name, description="", prompt="Meu prompt", skills=[], command=command, can_write=can_write)
        )

    run_db(add)
    return aid


def ensure(pid: uuid.UUID, scope: PipelineScope) -> str | None:
    async def work(session: AsyncSession) -> str | None:
        agent = await ensure_stage_default(session, pid, scope)
        return agent.name if agent is not None else None

    return run_db(work)


def agents(pid: uuid.UUID) -> dict[str, dict[str, Any]]:
    async def work(session: AsyncSession) -> dict[str, dict[str, Any]]:
        rows = await session.scalars(select(Agent).where(Agent.project_id == pid))
        return {
            a.name: {"id": a.id, "prompt": a.prompt, "can_write": a.can_write, "command": a.command, "version": a.version}
            for a in rows
        }

    return run_db(work)


def steps(pid: uuid.UUID) -> dict[str, list[tuple[str, int, uuid.UUID]]]:
    async def work(session: AsyncSession) -> dict[str, list[tuple[str, int, uuid.UUID]]]:
        rows = await session.scalars(
            select(PipelineStep).where(PipelineStep.project_id == pid, PipelineStep.board_id.is_(None))
        )
        found: dict[str, list[tuple[str, int, uuid.UUID]]] = {}
        for s in rows:
            found.setdefault(s.scope.value, []).append((s.target, s.position, s.agent_id))
        return found

    return run_db(work)


def test_a_project_without_agents_gets_the_three_defaults(client: TestClient) -> None:
    pid = bare_project(client)

    async def seed(session: AsyncSession) -> None:
        project = await session.get(Project, pid)
        assert project is not None
        await ensure_default_agents(session, project)

    run_db(seed)
    seeded = agents(pid)
    assert set(seeded) == {"Discover", TECHNICAL, CARDS}
    assert all((a["can_write"], a["command"]) == (False, None) for a in seeded.values())
    assert seeded[TECHNICAL]["prompt"] == TECHNICAL_ARCHITECT.prompt
    assert seeded[CARDS]["prompt"] == CARD_GENERATOR.prompt
    assert steps(pid) == {
        "discover": [("discover", 0, seeded["Discover"]["id"])],
        "technical": [("technical", 0, seeded[TECHNICAL]["id"])],
        "card_generation": [("card_generation", 0, seeded[CARDS]["id"])],
    }


def test_a_compatible_agent_with_the_name_is_reused(client: TestClient) -> None:
    pid = bare_project(client)
    own = add_agent(pid, TECHNICAL)
    assert ensure(pid, PipelineScope.TECHNICAL) == TECHNICAL
    assert set(agents(pid)) == {TECHNICAL}
    assert agents(pid)[TECHNICAL]["prompt"] == "Meu prompt"
    assert steps(pid)["technical"] == [("technical", 0, own)]


def test_an_incompatible_technical_agent_gets_the_fallback(client: TestClient) -> None:
    for kwargs in ({"can_write": True}, {"command": "make chat"}):
        pid = bare_project(client)
        own = add_agent(pid, TECHNICAL, **kwargs)
        assert ensure(pid, PipelineScope.TECHNICAL) == TECHNICAL_FALLBACK
        found = agents(pid)
        assert found[TECHNICAL]["id"] == own and found[TECHNICAL]["prompt"] == "Meu prompt"
        assert found[TECHNICAL_FALLBACK]["prompt"] == TECHNICAL_ARCHITECT.prompt
        assert steps(pid)["technical"] == [("technical", 0, found[TECHNICAL_FALLBACK]["id"])]


def test_a_card_generator_with_its_own_command_is_reused(client: TestClient) -> None:
    pid = bare_project(client)
    own = add_agent(pid, CARDS, command="make cards")
    assert ensure(pid, PipelineScope.CARD_GENERATION) == CARDS
    assert steps(pid)["card_generation"] == [("card_generation", 0, own)]


def test_a_writer_card_generator_gets_the_fallback(client: TestClient) -> None:
    pid = bare_project(client)
    add_agent(pid, CARDS, can_write=True)
    assert ensure(pid, PipelineScope.CARD_GENERATION) == CARDS_FALLBACK
    found = agents(pid)
    assert (found[CARDS_FALLBACK]["can_write"], found[CARDS_FALLBACK]["prompt"]) == (False, CARD_GENERATOR.prompt)
    assert steps(pid)["card_generation"] == [("card_generation", 0, found[CARDS_FALLBACK]["id"])]


def test_both_names_incompatible_leave_the_stage_empty(client: TestClient) -> None:
    pid = bare_project(client)
    add_agent(pid, TECHNICAL, can_write=True)
    add_agent(pid, TECHNICAL_FALLBACK, command="make chat")
    assert ensure(pid, PipelineScope.TECHNICAL) is None
    assert "technical" not in steps(pid)
    assert set(agents(pid)) == {TECHNICAL, TECHNICAL_FALLBACK}


def test_a_configured_stage_is_not_touched(client: TestClient) -> None:
    project = make_project(client)
    pid = uuid.UUID(project["id"])
    mine = client.post(
        f"/api/v1/projects/{project['id']}/agents", json={"name": "Meu arquiteto", "prompt": "Pense"}
    ).json()
    response = client.put(
        f"/api/v1/projects/{project['id']}/pipeline", json={"technical": [{"agent_id": mine["id"]}]}
    )
    assert response.status_code == 200, response.text
    before = agents(pid)
    assert ensure(pid, PipelineScope.TECHNICAL) is None
    assert agents(pid) == before
    assert steps(pid)["technical"] == [("technical", 0, uuid.UUID(mine["id"]))]


def test_seeding_twice_is_idempotent(client: TestClient) -> None:
    pid = bare_project(client)

    async def seed(session: AsyncSession) -> None:
        project = await session.get(Project, pid)
        assert project is not None
        await ensure_default_agents(session, project)
        await ensure_default_agents(session, project)

    run_db(seed)
    first_agents, first_steps = agents(pid), steps(pid)
    run_db(seed)
    assert agents(pid) == first_agents and steps(pid) == first_steps
    assert all(len(s) == 1 for s in first_steps.values())


def test_new_project_reuses_compatible_global_agents_without_creating_locals(client: TestClient) -> None:
    global_discover = add_agent(None, "Discover")
    global_technical = add_agent(None, TECHNICAL)
    global_cards = add_agent(None, CARDS, command="custom cards")
    pid = bare_project(client)

    async def seed(session: AsyncSession) -> None:
        project = await session.get(Project, pid)
        assert project is not None
        await ensure_default_agents(session, project)

    run_db(seed)
    assert agents(pid) == {}
    assert steps(pid) == {
        "discover": [("discover", 0, global_discover)],
        "technical": [("technical", 0, global_technical)],
        "card_generation": [("card_generation", 0, global_cards)],
    }


def test_compatible_local_agent_takes_precedence_over_global(client: TestClient) -> None:
    add_agent(None, "Discover")
    pid = bare_project(client)
    own = add_agent(pid, "Discover")
    assert ensure(pid, PipelineScope.DISCOVER) == "Discover"
    assert steps(pid)["discover"] == [("discover", 0, own)]


def test_incompatible_global_agent_is_ignored_and_creates_local_agent(client: TestClient) -> None:
    cases: list[tuple[PipelineScope, str, bool, str | None]] = [
        (PipelineScope.DISCOVER, "Discover", True, None),
        (PipelineScope.TECHNICAL, TECHNICAL, True, None),
        (PipelineScope.TECHNICAL, TECHNICAL, False, "make chat"),
        (PipelineScope.CARD_GENERATION, CARDS, True, None),
    ]
    for scope, name, can_write, command in cases:
        global_id = add_agent(None, name, can_write=can_write, command=command)
        pid = bare_project(client)
        assert ensure(pid, scope) == name
        local = agents(pid)[name]
        assert local["id"] != global_id
        assert steps(pid)[scope.value] == [(scope.value, 0, local["id"])]

        async def cleanup_global(session: AsyncSession, gid: uuid.UUID = global_id) -> None:
            await session.execute(delete(PipelineStep).where(PipelineStep.agent_id == gid))
            await session.execute(delete(Agent).where(Agent.id == gid))

        run_db(cleanup_global)


def test_incompatible_local_agent_uses_compatible_global_fallback(client: TestClient) -> None:
    global_fallback = add_agent(None, TECHNICAL_FALLBACK)
    pid = bare_project(client)
    add_agent(pid, TECHNICAL, can_write=True)
    assert ensure(pid, PipelineScope.TECHNICAL) == TECHNICAL_FALLBACK
    assert set(agents(pid)) == {TECHNICAL}
    assert steps(pid)["technical"] == [("technical", 0, global_fallback)]


def test_incompatible_local_shadows_compatible_global_of_same_name(client: TestClient) -> None:
    global_primary = add_agent(None, TECHNICAL)
    pid = bare_project(client)
    add_agent(pid, TECHNICAL, can_write=True)
    assert ensure(pid, PipelineScope.TECHNICAL) == TECHNICAL_FALLBACK
    found = agents(pid)
    assert TECHNICAL_FALLBACK in found
    assert found[TECHNICAL_FALLBACK]["id"] != global_primary
    assert steps(pid)["technical"] == [("technical", 0, found[TECHNICAL_FALLBACK]["id"])]
