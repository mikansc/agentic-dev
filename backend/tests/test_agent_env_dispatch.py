"""`agent_env` at dispatch: the provider profile's endpoint and token reach the runner, never the database or logs (perfis de provedor, D4/D6)."""

import json
import logging
import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Agent, AgentRun, DiscoverTurn, ModelCatalogEntry, ProviderProfile, TaskCard
from app.schemas.agents import StepSpec
from app.schemas.provider_profiles import ProviderProfileCreate
from app.services import provider_profiles as profiles
from tests.conftest import (
    make_agent,
    make_idea,
    make_project,
    run_db,
    runner_online,
    set_column_pipelines,
    sync_runner,
)
from tests.test_epic_execution import finish, refine_and_approve
from tests.test_websocket_protocol import register

SENTINEL = "sk-sentinel-4f9c1e7a"
BASE_URL = "https://glm.example.com/anthropic"
GENERIC = "Não foi possível usar o perfil de provedor do modelo do agente"


def make_model(with_profile: bool = True, identifier: str = "glm-4.6") -> uuid.UUID:
    """A catalog model, linked to a provider profile whose token is the sentinel unless `with_profile` is off."""

    async def work(session: AsyncSession) -> uuid.UUID:
        profile_id = None
        if with_profile:
            read = await profiles.create_profile(
                session, ProviderProfileCreate(name=f"GLM {identifier}", base_url=BASE_URL, token=SENTINEL)
            )
            profile_id = read.id
        model = ModelCatalogEntry(title=identifier, identifier=identifier, provider_profile_id=profile_id)
        session.add(model)
        await session.commit()
        return model.id

    return run_db(work)


def break_token() -> None:
    async def work(session: AsyncSession) -> None:
        await session.execute(update(ProviderProfile).values(token_encrypted="not-a-fernet-token"))
        await session.commit()

    run_db(work)


def use_model_everywhere(project_id: str, model_id: uuid.UUID) -> None:
    async def work(session: AsyncSession) -> None:
        await session.execute(update(Agent).where(Agent.project_id == uuid.UUID(project_id)).values(model_id=model_id))
        await session.commit()

    run_db(work)


def doing_card(client: TestClient, project: dict[str, Any], model_id: uuid.UUID | None) -> dict[str, Any]:
    agent = make_agent(client, project["id"], name="Dev", **({"model_id": str(model_id)} if model_id else {}))
    set_column_pipelines(client, project["id"], {"doing": ([{"agent_id": agent["id"]}], False)})
    response = client.post(f"/api/v1/projects/{project['id']}/cards", json={"title": "Fix login"})
    assert response.status_code == 201, response.text
    return response.json()


def stored_runs() -> list[AgentRun]:
    async def work(session: AsyncSession) -> list[AgentRun]:
        return list((await session.scalars(select(AgentRun))).all())

    return run_db(work)


def test_card_step_with_a_profile_carries_agent_env_but_stores_no_token(
    client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    model_id = make_model()
    project = make_project(client)
    card = doing_card(client, project, model_id)
    with client.websocket_connect("/ws/runners") as runner:
        register(runner, project["runner_token"])
        client.post(f"/api/v1/cards/{card['id']}/move", json={"column": "doing"})
        dispatch = runner.receive_json()
        sync_runner(runner)

    [step] = dispatch["steps"]
    assert step["model"] == "glm-4.6"
    assert step["agent_env"] == {"ANTHROPIC_BASE_URL": BASE_URL, "ANTHROPIC_AUTH_TOKEN": SENTINEL}
    [run] = stored_runs()
    assert "agent_env" not in run.agent_snapshot and SENTINEL not in json.dumps(run.agent_snapshot)
    assert SENTINEL not in caplog.text
    assert SENTINEL not in client.get(f"/api/v1/cards/{card['id']}").text


def test_card_step_without_a_profile_omits_agent_env(client: TestClient) -> None:
    model_id = make_model(with_profile=False)
    project = make_project(client)
    card = doing_card(client, project, model_id)
    with client.websocket_connect("/ws/runners") as runner:
        register(runner, project["runner_token"])
        client.post(f"/api/v1/cards/{card['id']}/move", json={"column": "doing"})
        dispatch = runner.receive_json()

    [step] = dispatch["steps"]
    assert step["model"] == "glm-4.6" and "agent_env" not in step


def test_resend_resolves_the_profile_again(client: TestClient) -> None:
    model_id = make_model()
    project = make_project(client)
    card = doing_card(client, project, model_id)
    with client.websocket_connect("/ws/runners") as runner:
        register(runner, project["runner_token"])
        client.post(f"/api/v1/cards/{card['id']}/move", json={"column": "doing"})
        first = runner.receive_json()
        runner.send_json({"type": "JOB_FINISHED", "task_id": card["id"], "job_id": first["job_id"], "status": "failed", "error": "x"})
        sync_runner(runner)
        profile_update = {"token": "sk-rotated-token"}
        [profile_id] = [p["id"] for p in client.get("/api/v1/provider-profiles").json()]
        assert client.patch(f"/api/v1/provider-profiles/{profile_id}", json=profile_update).status_code == 200
        assert client.post(f"/api/v1/cards/{card['id']}/retry").status_code == 200
        second = runner.receive_json()

    assert second["steps"][0]["agent_env"]["ANTHROPIC_AUTH_TOKEN"] == "sk-rotated-token"


def test_undecryptable_token_fails_the_card_with_a_generic_message(
    client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    model_id = make_model()
    project = make_project(client)
    card = doing_card(client, project, model_id)
    break_token()
    with client.websocket_connect("/ws/runners") as runner:
        register(runner, project["runner_token"])
        client.post(f"/api/v1/cards/{card['id']}/move", json={"column": "doing"})
        sync_runner(runner)

    async def work(session: AsyncSession) -> TaskCard:
        stored = await session.get(TaskCard, uuid.UUID(card["id"]))
        assert stored is not None
        return stored

    stored = run_db(work)
    assert stored.status.value == "failed" and stored.current_job_id is None
    assert stored.last_error is not None and stored.last_error.startswith(GENERIC)
    assert stored_runs() == []
    assert SENTINEL not in caplog.text and "not-a-fernet-token" not in (stored.last_error or "")


def test_discover_turn_carries_agent_env_and_the_snapshot_has_no_token(
    client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    project = make_project(client)
    use_model_everywhere(project["id"], make_model())
    with runner_online(client, project) as runner:
        idea = make_idea(client, project["id"], "Exportar relatórios")
        dispatch = runner.receive_json()

    assert dispatch["type"] == "DISCOVER_DISPATCH"
    assert dispatch["step"]["agent_env"] == {"ANTHROPIC_BASE_URL": BASE_URL, "ANTHROPIC_AUTH_TOKEN": SENTINEL}

    async def work(session: AsyncSession) -> dict[str, Any]:
        turn = await session.get(DiscoverTurn, uuid.UUID(idea["active_turn"]["id"]))
        assert turn is not None
        return turn.agent_snapshot

    snapshot = run_db(work)
    assert snapshot["model"] == "glm-4.6" and "agent_env" not in snapshot and SENTINEL not in json.dumps(snapshot)
    assert SENTINEL not in caplog.text and SENTINEL not in json.dumps(idea)


def test_discover_turn_without_a_profile_omits_agent_env(client: TestClient) -> None:
    project = make_project(client)
    use_model_everywhere(project["id"], make_model(with_profile=False))
    with runner_online(client, project) as runner:
        make_idea(client, project["id"], "Exportar relatórios")
        dispatch = runner.receive_json()

    assert dispatch["step"]["model"] == "glm-4.6" and "agent_env" not in dispatch["step"]


def test_discover_turn_with_an_undecryptable_token_fails_with_a_generic_error(client: TestClient) -> None:
    project = make_project(client)
    use_model_everywhere(project["id"], make_model())
    break_token()
    with runner_online(client, project) as runner:
        idea = make_idea(client, project["id"], "Exportar relatórios")
        assert [m for m in sync_runner(runner) if m["type"] == "DISCOVER_DISPATCH"] == []

    detail = client.get(f"/api/v1/ideas/{idea['id']}").text
    assert GENERIC in detail and SENTINEL not in detail and "not-a-fernet-token" not in detail


def test_card_generation_step_carries_agent_env(client: TestClient) -> None:
    project = make_project(client)
    use_model_everywhere(project["id"], make_model())
    with runner_online(client, project) as runner:
        _, _, prepare = refine_and_approve(client, project, runner)
        [generate] = finish(runner, prepare, pr_url="https://github.com/acme/demo/pull/7", pr_state="open")

    assert generate["action"] == "generate_cards"
    assert generate["steps"][0]["agent_env"]["ANTHROPIC_AUTH_TOKEN"] == SENTINEL
    assert all(SENTINEL not in json.dumps(run.agent_snapshot) for run in stored_runs())


def test_step_spec_omits_agent_env_from_the_wire_when_unset_and_hides_it_from_repr() -> None:
    spec = StepSpec(step_index=0, agent_id=uuid.uuid4(), version=1, name="Dev", prompt="p")
    assert "agent_env" not in spec.model_dump(mode="json")
    spec.agent_env = {"ANTHROPIC_AUTH_TOKEN": SENTINEL}
    assert spec.model_dump(mode="json")["agent_env"] == {"ANTHROPIC_AUTH_TOKEN": SENTINEL}
    assert SENTINEL not in repr(spec) and SENTINEL not in str(spec)
    persisted = spec.model_dump(mode="json", include={"name", "model", "prompt", "skills", "command", "can_write", "version"})
    assert "agent_env" not in persisted


def test_agent_snapshot_never_carries_the_token(client: TestClient) -> None:
    model_id = make_model()
    project = make_project(client)
    agent = make_agent(client, project["id"], name="Dev", model_id=str(model_id))

    async def work(session: AsyncSession) -> dict[str, Any]:
        stored = await session.get(Agent, uuid.UUID(agent["id"]))
        assert stored is not None
        return stored.snapshot()

    snapshot = run_db(work)
    assert snapshot["model"] == "glm-4.6" and SENTINEL not in json.dumps(snapshot)


def test_older_runner_parser_ignores_the_extra_field() -> None:
    """A runner without agent_env reads steps as plain dicts by key; the extra key changes nothing it uses."""
    spec = StepSpec(step_index=0, agent_id=uuid.uuid4(), version=1, name="Dev", prompt="p", agent_env={"ANTHROPIC_AUTH_TOKEN": "x"})
    step = spec.model_dump(mode="json")
    read_by_old_runner = {key: step[key] for key in ("step_index", "name", "model", "prompt", "skills", "command", "can_write")}
    assert read_by_old_runner["name"] == "Dev"


def test_card_step_with_cloud_default_anthropic_profile_omits_base_url(client: TestClient) -> None:
    async def seed_cloud_model(session: AsyncSession) -> uuid.UUID:
        read = await profiles.create_profile(
            session, ProviderProfileCreate(name="Anthropic Cloud", base_url=None, token=SENTINEL)
        )
        model = ModelCatalogEntry(title="Claude Cloud", identifier="claude-sonnet-4-6", provider_profile_id=read.id)
        session.add(model)
        await session.commit()
        return model.id

    model_id = run_db(seed_cloud_model)
    project = make_project(client)
    card = doing_card(client, project, model_id)
    with client.websocket_connect("/ws/runners") as runner:
        register(runner, project["runner_token"])
        client.post(f"/api/v1/cards/{card['id']}/move", json={"column": "doing"})
        dispatch = runner.receive_json()
        sync_runner(runner)

    [step] = dispatch["steps"]
    assert step["model"] == "claude-sonnet-4-6"
    assert step["agent_env"] == {"ANTHROPIC_AUTH_TOKEN": SENTINEL}
    assert "ANTHROPIC_BASE_URL" not in step["agent_env"]


def test_play_with_an_undecryptable_profile_fails_and_clears_the_mark(client: TestClient) -> None:
    from tests.conftest import set_card

    model_id = make_model()
    project = make_project(client)
    card = doing_card(client, project, model_id)
    set_card(card["id"], column="doing", status="failed")
    agent_id = client.get(f"/api/v1/cards/{card['id']}/chain").json()["steps"][0]["agent_id"]
    break_token()
    with client.websocket_connect("/ws/runners") as runner:
        register(runner, project["runner_token"])
        response = client.post(f"/api/v1/cards/{card['id']}/steps/0/run", json={"agent_id": agent_id})
        assert response.status_code == 200, response.text
        assert sync_runner(runner) == []
    stored = client.get(f"/api/v1/cards/{card['id']}").json()
    assert stored["status"] == "failed" and stored["current_job_id"] is None
    assert stored["last_error"].startswith(GENERIC)
    chain = client.get(f"/api/v1/cards/{card['id']}/chain").json()
    assert chain["isolated_step_index"] is None


# ---------- epic f80aaa16, D2: the fallback model at dispatch ----------

FALLBACK_SENTINEL = "sk-fallback-9b1d2c3e"


def make_fallback_model(identifier: str = "glm-4.5-air", token: str = FALLBACK_SENTINEL) -> uuid.UUID:
    async def work(session: AsyncSession) -> uuid.UUID:
        read = await profiles.create_profile(
            session, ProviderProfileCreate(name=f"Fallback {identifier}", base_url=BASE_URL, token=token)
        )
        model = ModelCatalogEntry(title="GLM Air", identifier=identifier, provider_profile_id=read.id)
        session.add(model)
        await session.commit()
        return model.id

    return run_db(work)


def break_fallback_token(identifier: str = "glm-4.5-air") -> None:
    async def work(session: AsyncSession) -> None:
        profile_id = await session.scalar(
            select(ModelCatalogEntry.provider_profile_id).where(ModelCatalogEntry.identifier == identifier)
        )
        await session.execute(
            update(ProviderProfile).where(ProviderProfile.id == profile_id).values(token_encrypted="not-a-fernet-token")
        )
        await session.commit()

    run_db(work)


def doing_card_with_fallback(client: TestClient, project: dict[str, Any], model_id: uuid.UUID) -> dict[str, Any]:
    agent = make_agent(
        client, project["id"], name="Dev", model_id=str(model_id), fallback_model_id=str(make_fallback_model())
    )
    set_column_pipelines(client, project["id"], {"doing": ([{"agent_id": agent["id"]}], False)})
    response = client.post(f"/api/v1/projects/{project['id']}/cards", json={"title": "Fix login"})
    assert response.status_code == 201, response.text
    return response.json()


def test_card_step_carries_the_fallback_with_its_own_agent_env_never_stored(
    client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    project = make_project(client)
    card = doing_card_with_fallback(client, project, make_model())
    with client.websocket_connect("/ws/runners") as runner:
        register(runner, project["runner_token"])
        client.post(f"/api/v1/cards/{card['id']}/move", json={"column": "doing"})
        dispatch = runner.receive_json()
        sync_runner(runner)

    [step] = dispatch["steps"]
    assert step["agent_env"]["ANTHROPIC_AUTH_TOKEN"] == SENTINEL
    assert step["fallback"] == {
        "model": "glm-4.5-air",
        "title": "GLM Air",
        "harness": "claude",
        "effort": None,
        "profile_unavailable": False,
        "agent_env": {"ANTHROPIC_BASE_URL": BASE_URL, "ANTHROPIC_AUTH_TOKEN": FALLBACK_SENTINEL},
    }
    [run] = stored_runs()
    assert run.agent_snapshot["fallback"]["model"] == "glm-4.5-air"
    assert "agent_env" not in run.agent_snapshot["fallback"]
    assert FALLBACK_SENTINEL not in json.dumps(run.agent_snapshot)
    assert FALLBACK_SENTINEL not in caplog.text
    assert FALLBACK_SENTINEL not in client.get(f"/api/v1/cards/{card['id']}/runs").text


@pytest.mark.parametrize("protocol_version", [14, 15, 17, 18])
def test_runner_below_v19_receives_no_card_job_so_it_never_gets_the_fallback_token(
    client: TestClient, protocol_version: int
) -> None:
    """Least privilege (epic 1cc2aba3, D8): a runner that does not apply the agent's actions gets no card job,
    so neither the fallback spec nor any credential reaches it; the card waits in the queue with a notice."""
    project = make_project(client)
    card = doing_card_with_fallback(client, project, make_model())
    with client.websocket_connect("/ws/runners") as runner:
        register(runner, project["runner_token"], protocol_version=protocol_version)
        client.post(f"/api/v1/cards/{card['id']}/move", json={"column": "doing"})
        received = sync_runner(runner)

    assert [m for m in received if m["type"] == "JOB_DISPATCH"] == []
    assert FALLBACK_SENTINEL not in json.dumps(received)
    assert stored_runs() == []
    current = client.get(f"/api/v1/cards/{card['id']}").json()
    assert current["status"] == "queued"
    assert "protocolo 20" in current["last_error"]


def test_undecryptable_fallback_profile_marks_it_unavailable_and_still_starts_the_card(client: TestClient) -> None:
    project = make_project(client)
    card = doing_card_with_fallback(client, project, make_model())
    break_fallback_token()
    with client.websocket_connect("/ws/runners") as runner:
        register(runner, project["runner_token"])
        client.post(f"/api/v1/cards/{card['id']}/move", json={"column": "doing"})
        dispatch = runner.receive_json()
        sync_runner(runner)

    assert dispatch["type"] == "JOB_DISPATCH"
    [step] = dispatch["steps"]
    assert step["agent_env"]["ANTHROPIC_AUTH_TOKEN"] == SENTINEL
    assert step["fallback"]["profile_unavailable"] is True and "agent_env" not in step["fallback"]
    assert client.get(f"/api/v1/cards/{card['id']}").json()["status"] == "running"


def test_discover_and_card_generation_carry_the_fallback_but_prepare_never_does(client: TestClient) -> None:
    """Epic 3d2a411e (D2/D4): discover (on v22+ runners) and the epic's card generation carry `fallback` with
    the fallback profile's token; the deterministic `prepare` action never does."""
    project = make_project(client)
    model_id = make_model()
    fallback_id = make_fallback_model()

    async def work(session: AsyncSession) -> None:
        await session.execute(
            update(Agent)
            .where(Agent.project_id == uuid.UUID(project["id"]))
            .values(model_id=model_id, fallback_model_id=fallback_id)
        )
        await session.commit()

    run_db(work)
    with runner_online(client, project) as runner:
        make_idea(client, project["id"], "Exportar relatórios")
        discover = runner.receive_json()
    assert discover["type"] == "DISCOVER_DISPATCH"
    assert discover["step"]["fallback"]["model"] == "glm-4.5-air"
    assert discover["step"]["fallback"]["agent_env"]["ANTHROPIC_AUTH_TOKEN"] == FALLBACK_SENTINEL

    other = make_project(client)

    async def other_work(session: AsyncSession) -> None:
        await session.execute(
            update(Agent)
            .where(Agent.project_id == uuid.UUID(other["id"]))
            .values(model_id=model_id, fallback_model_id=fallback_id)
        )
        await session.commit()

    run_db(other_work)
    with runner_online(client, other) as runner:
        _, _, prepare = refine_and_approve(client, other, runner)
        assert FALLBACK_SENTINEL not in json.dumps(prepare)
        [generate] = finish(runner, prepare, pr_url="https://github.com/acme/demo/pull/7", pr_state="open")
    assert generate["action"] == "generate_cards"
    [step] = generate["steps"]
    assert step["fallback"]["model"] == "glm-4.5-air"
    assert step["fallback"]["agent_env"]["ANTHROPIC_AUTH_TOKEN"] == FALLBACK_SENTINEL


def test_discover_runner_below_v22_omits_fallback_agent_env(client: TestClient) -> None:
    """Least privilege (epic 3d2a411e, D2): runners below v22 never receive fallback credentials on DISCOVER_DISPATCH."""
    project = make_project(client)
    model_id = make_model()
    fallback_id = make_fallback_model()

    async def work(session: AsyncSession) -> None:
        await session.execute(
            update(Agent)
            .where(Agent.project_id == uuid.UUID(project["id"]))
            .values(model_id=model_id, fallback_model_id=fallback_id)
        )
        await session.commit()

    run_db(work)
    with client.websocket_connect("/ws/runners") as runner:
        register(runner, project["runner_token"], protocol_version=21)
        make_idea(client, project["id"], "Exportar relatórios")
        discover = runner.receive_json()
        sync_runner(runner)

    assert discover["type"] == "DISCOVER_DISPATCH"
    assert discover["step"]["fallback"]["model"] == "glm-4.5-air"
    assert "agent_env" not in discover["step"]["fallback"]
    assert FALLBACK_SENTINEL not in json.dumps(discover)


def test_step_spec_omits_the_fallback_from_the_wire_when_unset_and_hides_its_token() -> None:
    from app.schemas.agents import FallbackSpec

    spec = StepSpec(step_index=0, agent_id=uuid.uuid4(), version=1, name="Dev", prompt="p")
    assert "fallback" not in spec.model_dump(mode="json")
    spec.fallback = FallbackSpec(model="glm-4.5-air", agent_env={"ANTHROPIC_AUTH_TOKEN": FALLBACK_SENTINEL})
    assert spec.model_dump(mode="json")["fallback"]["agent_env"] == {"ANTHROPIC_AUTH_TOKEN": FALLBACK_SENTINEL}
    assert FALLBACK_SENTINEL not in repr(spec)
    assert "agent_env" not in FallbackSpec(model="m").model_dump(mode="json")
