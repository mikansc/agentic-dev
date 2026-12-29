"""Model catalog API: permissions, uniqueness, validation, atomic edit / delete and agent links (cadastro de modelos)."""

import uuid
from decimal import Decimal
from collections.abc import Callable
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Agent, AppSettings
from app.models.app_settings import SINGLETON_ID
from tests.conftest import make_agent, make_project, run_db

MODELS = "/api/v1/models"
MISSING = "00000000-0000-0000-0000-000000000001"


def make_model(client: TestClient, title: str = "Sonnet", identifier: str = "claude-sonnet-4", **extra: Any) -> dict[str, Any]:
    response = client.post(MODELS, json={"title": title, "identifier": identifier, **extra})
    assert response.status_code == 201, response.text
    created: dict[str, Any] = response.json()
    return created


def agent_url(project_id: str, agent_id: str) -> str:
    return f"/api/v1/projects/{project_id}/agents/{agent_id}"


def linked_agent(client: TestClient, project_id: str, model: dict[str, Any], name: str = "Dev") -> dict[str, Any]:
    return make_agent(client, project_id, name=name, model_id=model["id"])


def version(client: TestClient, agent: dict[str, Any]) -> int:
    value: int = client.get(agent_url(agent["project_id"], agent["id"])).json()["version"]
    return value


def agent_effort(agent: dict[str, Any]) -> str | None:
    async def work(session: AsyncSession) -> str | None:
        row = await session.get(Agent, uuid.UUID(agent["id"]))
        assert row is not None
        return row.effort

    return run_db(work)


def set_agent_effort(agent: dict[str, Any], effort: str | None) -> None:
    """The agent write API is out of this task's scope; set the column directly to exercise the catalog."""

    async def work(session: AsyncSession) -> None:
        row = await session.get(Agent, uuid.UUID(agent["id"]))
        assert row is not None
        row.effort = effort

    run_db(work)


# ---------- permissions ----------


def test_everyone_reads_but_only_settings_managers_write(
    client: TestClient, login_as: Callable[..., tuple[TestClient, Any]]
) -> None:
    model = make_model(client)
    member, _ = login_as(role="member")
    assert [m["id"] for m in member.get(MODELS).json()] == [model["id"]]
    for response in (
        member.post(MODELS, json={"title": "X", "identifier": "x"}),
        member.patch(f"{MODELS}/{model['id']}", json={"title": "Y"}),
        member.delete(f"{MODELS}/{model['id']}"),
        member.get(f"{MODELS}/{model['id']}/usage"),
    ):
        assert response.status_code == 403, response.text
    assert client.get(MODELS).json()[0]["title"] == "Sonnet"


def test_anonymous_requests_are_refused(anonymous_client: TestClient) -> None:
    assert anonymous_client.get(MODELS).status_code == 401


# ---------- create / validation / uniqueness ----------


def test_create_and_list(client: TestClient) -> None:
    assert client.get(MODELS).json() == []
    created = make_model(client, "  Opus  ", "  claude-opus-4  ")
    assert (created["title"], created["identifier"], created["harness"], created["usage_count"]) == (
        "Opus",
        "claude-opus-4",
        "claude",
        0,
    )
    # A model starts with no effort level available; a PATCH is what reports adjustments (D4).
    assert (created["available_efforts"], created["adjusted_agents"]) == ([], 0)
    make_model(client, "Haiku", "claude-haiku-4")
    assert [m["title"] for m in client.get(MODELS).json()] == ["Haiku", "Opus"]


def test_repeated_title_or_identifier_is_a_conflict(client: TestClient) -> None:
    model = make_model(client)
    other = make_model(client, "Opus", "claude-opus-4")
    assert client.post(MODELS, json={"title": "Sonnet", "identifier": "new"}).status_code == 409
    assert client.post(MODELS, json={"title": "New", "identifier": "claude-sonnet-4"}).status_code == 409
    assert client.patch(f"{MODELS}/{other['id']}", json={"title": "Sonnet"}).status_code == 409
    assert client.patch(f"{MODELS}/{other['id']}", json={"identifier": "claude-sonnet-4"}).status_code == 409
    # Sending the entry's own values back is not a conflict.
    same = client.patch(f"{MODELS}/{model['id']}", json={"title": "Sonnet", "identifier": "claude-sonnet-4"})
    assert same.status_code == 200


def test_invalid_input_is_rejected(client: TestClient) -> None:
    model = make_model(client)
    bad: list[dict[str, Any]] = [
        {"title": "A", "identifier": "x", "harness": "unknown-cli"},
        {"title": "A", "identifier": "has space"},
        {"title": "A", "identifier": "-flag"},
        {"title": "A", "identifier": "tab\tchar"},
        {"title": "A", "identifier": "x" * 201},
        {"title": "A", "identifier": "  "},
        {"title": "  ", "identifier": "x"},
        {"title": "A" * 201, "identifier": "x"},
        {"title": "A", "identifier": "x", "bogus": 1},
    ]
    for body in bad:
        assert client.post(MODELS, json=body).status_code == 422, body
    for body in ({"harness": "codex"}, {"identifier": "a b"}, {"identifier": "-x"}, {"title": " "}):
        assert client.patch(f"{MODELS}/{model['id']}", json=body).status_code == 422, body
    assert len(client.get(MODELS).json()) == 1


def test_unknown_models_are_not_found(client: TestClient) -> None:
    assert client.patch(f"{MODELS}/{MISSING}", json={"title": "X"}).status_code == 404
    assert client.delete(f"{MODELS}/{MISSING}").status_code == 404
    assert client.get(f"{MODELS}/{MISSING}/usage").status_code == 404


# ---------- agents reference the catalog ----------


def test_agents_read_the_model_object_and_reject_unknown_ids(client: TestClient) -> None:
    project = make_project(client)
    model = make_model(client)
    agent = linked_agent(client, project["id"], model)
    expected = {
        "id": model["id"],
        "title": "Sonnet",
        "identifier": "claude-sonnet-4",
        "harness": "claude",
        "available_efforts": [],
    }
    assert (agent["model_id"], agent["model"]) == (model["id"], expected)
    listed = {a["id"]: a for a in client.get(f"/api/v1/projects/{project['id']}/agents").json()}
    assert listed[agent["id"]]["model"] == expected
    assert client.get(MODELS).json()[0]["usage_count"] == 1

    assert client.post(
        f"/api/v1/projects/{project['id']}/agents", json={"name": "B", "prompt": "x", "model_id": MISSING}
    ).status_code == 422
    assert client.patch(agent_url(project["id"], agent["id"]), json={"model_id": MISSING}).status_code == 422


def test_changing_an_agents_model_bumps_the_version_and_clearing_it_returns_to_default(client: TestClient) -> None:
    project = make_project(client)
    first = make_model(client)
    second = make_model(client, "Opus", "claude-opus-4")
    agent = make_agent(client, project["id"], name="Dev")
    url = agent_url(project["id"], agent["id"])

    linked = client.patch(url, json={"model_id": first["id"]}).json()
    assert (linked["model"]["identifier"], linked["version"]) == ("claude-sonnet-4", 2)
    assert client.patch(url, json={"model_id": first["id"]}).json()["version"] == 2
    switched = client.patch(url, json={"model_id": second["id"]}).json()
    assert (switched["model"]["identifier"], switched["version"]) == ("claude-opus-4", 3)
    cleared = client.patch(url, json={"model_id": None}).json()
    assert (cleared["model_id"], cleared["model"], cleared["version"]) == (None, None, 4)


def test_the_snapshot_carries_the_identifier(client: TestClient) -> None:
    project = make_project(client)
    model = make_model(client)
    agent = linked_agent(client, project["id"], model)

    async def snapshot(session: AsyncSession) -> dict[str, Any]:
        return (await session.scalars(select(Agent).where(Agent.id == uuid.UUID(agent["id"])))).one().snapshot()

    assert run_db(snapshot)["model"] == "claude-sonnet-4"
    client.patch(f"{MODELS}/{model['id']}", json={"identifier": "claude-sonnet-5"})
    assert run_db(snapshot)["model"] == "claude-sonnet-5"
    client.patch(agent_url(project["id"], agent["id"]), json={"model_id": None})
    assert run_db(snapshot)["model"] is None


# ---------- edit ----------


def test_editing_only_the_title_leaves_agent_versions_alone(client: TestClient) -> None:
    project = make_project(client)
    model = make_model(client)
    agent = linked_agent(client, project["id"], model)
    with client.websocket_connect(f"/ws/clients?project_id={project['id']}") as browser:
        browser.receive_json()  # RUNNER_STATUS
        renamed = client.patch(f"{MODELS}/{model['id']}", json={"title": "Sonnet latest"})
        assert renamed.status_code == 200 and renamed.json()["usage_count"] == 1
        assert browser.receive_json() == {"type": "AGENTS_CHANGED", "project_id": project["id"]}
    assert version(client, agent) == 1
    assert client.get(agent_url(project["id"], agent["id"])).json()["model"]["title"] == "Sonnet latest"


def test_editing_the_identifier_bumps_every_linked_agent(client: TestClient) -> None:
    first, second = make_project(client), make_project(client, name="Other")
    model = make_model(client)
    other_model = make_model(client, "Opus", "claude-opus-4")
    agents = [
        linked_agent(client, first["id"], model, "A"),
        linked_agent(client, first["id"], model, "B"),
        linked_agent(client, second["id"], model, "C"),
    ]
    unrelated = linked_agent(client, first["id"], other_model, "D")
    free = make_agent(client, first["id"], name="E")

    response = client.patch(f"{MODELS}/{model['id']}", json={"identifier": "claude-sonnet-5"})
    assert response.status_code == 200 and response.json()["identifier"] == "claude-sonnet-5"
    assert [version(client, a) for a in agents] == [2, 2, 2]
    assert (version(client, unrelated), version(client, free)) == (1, 1)
    detail = client.get(agent_url(agents[2]["project_id"], agents[2]["id"])).json()
    assert detail["model"]["identifier"] == "claude-sonnet-5"
    # The same identifier again changes nothing.
    client.patch(f"{MODELS}/{model['id']}", json={"identifier": "claude-sonnet-5"})
    assert version(client, agents[0]) == 2


def test_a_conflicting_identifier_edit_changes_nothing(client: TestClient) -> None:
    project = make_project(client)
    model = make_model(client)
    make_model(client, "Opus", "claude-opus-4")
    agent = linked_agent(client, project["id"], model)
    assert client.patch(f"{MODELS}/{model['id']}", json={"identifier": "claude-opus-4"}).status_code == 409
    assert version(client, agent) == 1
    assert client.get(MODELS).json()[1]["identifier"] == "claude-sonnet-4"


# ---------- usage / delete ----------


def test_usage_lists_the_agents(client: TestClient) -> None:
    project = make_project(client, name="Alpha")
    model = make_model(client)
    assert client.get(f"{MODELS}/{model['id']}/usage").json() == []
    agent = linked_agent(client, project["id"], model)
    assert client.get(f"{MODELS}/{model['id']}/usage").json() == [
        {"project_id": project["id"], "project_name": "Alpha", "agent_id": agent["id"], "agent_name": "Dev", "role": "primary"}
    ]


def test_deleting_an_unused_model_needs_no_confirmation(client: TestClient) -> None:
    model = make_model(client)
    assert client.delete(f"{MODELS}/{model['id']}").status_code == 204
    other = make_model(client, "Opus", "claude-opus-4")
    assert client.delete(f"{MODELS}/{other['id']}", params={"confirm_title": "wrong"}).status_code == 204
    assert client.get(MODELS).json() == []


def test_deleting_a_model_in_use_requires_the_title(client: TestClient) -> None:
    project = make_project(client, name="Alpha")
    model = make_model(client)
    agent = linked_agent(client, project["id"], model)
    url = f"{MODELS}/{model['id']}"

    needs = client.delete(url)
    assert needs.status_code == 409 and needs.json()["code"] == "model_in_use"
    assert needs.json()["usages"] == [
        {"project_id": project["id"], "project_name": "Alpha", "agent_id": agent["id"], "agent_name": "Dev", "role": "primary"}
    ]

    wrong = client.delete(url, params={"confirm_title": "Opus"})
    assert wrong.status_code == 422 and wrong.json()["errors"][0]["loc"] == ["query", "confirm_title"]
    # Nothing changed: the model, the link and the version are intact.
    assert [m["id"] for m in client.get(MODELS).json()] == [model["id"]]
    detail = client.get(agent_url(project["id"], agent["id"])).json()
    assert (detail["model_id"], detail["version"]) == (model["id"], 1)


def test_deleting_with_the_right_title_returns_agents_to_the_default_model(client: TestClient) -> None:
    project = make_project(client)
    model = make_model(client)
    agents = [linked_agent(client, project["id"], model, "A"), linked_agent(client, project["id"], model, "B")]
    kept = linked_agent(client, project["id"], make_model(client, "Opus", "claude-opus-4"), "Kept")
    with client.websocket_connect(f"/ws/clients?project_id={project['id']}") as browser:
        browser.receive_json()  # RUNNER_STATUS
        done = client.delete(f"{MODELS}/{model['id']}", params={"confirm_title": "  Sonnet "})
        assert done.status_code == 204
        assert browser.receive_json() == {"type": "AGENTS_CHANGED", "project_id": project["id"]}
    for agent in agents:
        detail = client.get(agent_url(project["id"], agent["id"])).json()
        assert (detail["model_id"], detail["model"], detail["version"]) == (None, None, 2)
    assert client.get(agent_url(project["id"], kept["id"])).json()["version"] == 1
    assert [m["title"] for m in client.get(MODELS).json()] == ["Opus"]


# ---------- provider profile and prices ----------

PROFILES = "/api/v1/provider-profiles"
PRICES = {"input_price_per_mtok": "3.5", "output_price_per_mtok": "15"}


def make_profile(client: TestClient, name: str = "OpenRouter") -> dict[str, Any]:
    response = client.post(PROFILES, json={"name": name, "base_url": "https://openrouter.ai/api", "token": "sk-secret"})
    assert response.status_code == 201, response.text
    created: dict[str, Any] = response.json()
    return created


def test_claude_models_have_no_profile_and_no_price(client: TestClient) -> None:
    model = make_model(client)
    assert model["provider_profile_id"] is None
    assert model["provider_profile_name"] is None
    assert model["input_price_per_mtok"] is None
    assert model["output_price_per_mtok"] is None


def test_non_anthropic_model_is_created_with_profile_and_prices(client: TestClient) -> None:
    profile = make_profile(client)
    model = make_model(client, "GPT-5", "openai/gpt-5", provider_profile_id=profile["id"], **PRICES)
    assert model["identifier"] == "openai/gpt-5"
    assert model["harness"] == "claude"
    assert model["provider_profile_id"] == profile["id"]
    assert model["provider_profile_name"] == "OpenRouter"
    assert (Decimal(model["input_price_per_mtok"]), Decimal(model["output_price_per_mtok"])) == (Decimal("3.5"), Decimal("15"))
    listed = client.get(MODELS).json()[0]
    assert listed["provider_profile_name"] == "OpenRouter"
    assert Decimal(listed["input_price_per_mtok"]) == Decimal("3.5")


def test_an_agent_can_use_the_non_anthropic_model(client: TestClient) -> None:
    project = make_project(client)
    model = make_model(client, "GPT-5", "openai/gpt-5", provider_profile_id=make_profile(client)["id"])
    agent = linked_agent(client, project["id"], model)
    assert agent["model"]["identifier"] == "openai/gpt-5"


def test_only_one_price_or_a_negative_price_is_rejected(client: TestClient) -> None:
    payload = {"title": "X", "identifier": "x"}
    for prices in (
        {"input_price_per_mtok": "1"},
        {"output_price_per_mtok": "1"},
        {"input_price_per_mtok": "-1", "output_price_per_mtok": "1"},
        {"input_price_per_mtok": "1", "output_price_per_mtok": "-0.5"},
        {"input_price_per_mtok": "1.1234567", "output_price_per_mtok": "1"},
    ):
        assert client.post(MODELS, json={**payload, **prices}).status_code == 422, prices
    assert client.get(MODELS).json() == []
    model = make_model(client)
    assert client.patch(f"{MODELS}/{model['id']}", json={"input_price_per_mtok": "1"}).status_code == 422
    assert client.patch(f"{MODELS}/{model['id']}", json={**PRICES, "output_price_per_mtok": "-1"}).status_code == 422


def test_unknown_profile_is_a_422_on_the_field(client: TestClient) -> None:
    response = client.post(MODELS, json={"title": "X", "identifier": "x", "provider_profile_id": MISSING})
    assert response.status_code == 422
    assert response.json()["errors"][0]["loc"] == ["body", "provider_profile_id"]
    model = make_model(client)
    assert client.patch(f"{MODELS}/{model['id']}", json={"provider_profile_id": MISSING}).status_code == 422


def test_patch_sets_and_clears_profile_and_prices(client: TestClient) -> None:
    profile = make_profile(client)
    model = make_model(client)
    url = f"{MODELS}/{model['id']}"
    updated = client.patch(url, json={"provider_profile_id": profile["id"], **PRICES}).json()
    assert updated["provider_profile_name"] == "OpenRouter"
    assert Decimal(updated["output_price_per_mtok"]) == Decimal("15")
    # Fields not sent stay.
    assert client.patch(url, json={"title": "Renamed"}).json()["provider_profile_id"] == profile["id"]
    cleared = client.patch(
        url, json={"provider_profile_id": None, "input_price_per_mtok": None, "output_price_per_mtok": None}
    ).json()
    assert cleared["provider_profile_id"] is None
    assert cleared["provider_profile_name"] is None
    assert cleared["input_price_per_mtok"] is None
    assert cleared["output_price_per_mtok"] is None
    # A null title still means "unchanged".
    assert client.patch(url, json={"title": None}).json()["title"] == "Renamed"


def test_changing_the_profile_bumps_agents_but_a_price_does_not(client: TestClient) -> None:
    project = make_project(client)
    profile = make_profile(client)
    model = make_model(client)
    agent = linked_agent(client, project["id"], model)
    before = version(client, agent)
    client.patch(f"{MODELS}/{model['id']}", json=PRICES)
    assert version(client, agent) == before
    client.patch(f"{MODELS}/{model['id']}", json={"provider_profile_id": profile["id"]})
    assert version(client, agent) == before + 1
    client.patch(f"{MODELS}/{model['id']}", json={"provider_profile_id": profile["id"]})
    assert version(client, agent) == before + 1


def test_reading_the_catalog_never_leaks_url_or_token(
    client: TestClient, login_as: Callable[..., tuple[TestClient, Any]]
) -> None:
    profile = make_profile(client)
    make_model(client, "GPT-5", "openai/gpt-5", provider_profile_id=profile["id"], **PRICES)
    member, _ = login_as(role="member")
    response = member.get(MODELS)
    assert response.status_code == 200
    assert response.json()[0]["provider_profile_name"] == "OpenRouter"
    assert "openrouter.ai" not in response.text
    assert "sk-secret" not in response.text
    assert "base_url" not in response.text
    assert "token" not in response.text


def test_members_cannot_set_profile_or_prices(
    client: TestClient, login_as: Callable[..., tuple[TestClient, Any]]
) -> None:
    profile = make_profile(client)
    model = make_model(client)
    member, _ = login_as(role="member")
    assert member.post(MODELS, json={"title": "X", "identifier": "x", "provider_profile_id": profile["id"], **PRICES}).status_code == 403
    assert member.patch(f"{MODELS}/{model['id']}", json=PRICES).status_code == 403
    assert member.get(PROFILES).status_code == 403


# ---------- feature 034: multi-provider harnesses, instructor_mode, settings guard & CLI agent guard ----------


def _set_settings_model(model_id: str | None) -> None:
    async def work(session: AsyncSession) -> None:
        row = await session.get(AppSettings, SINGLETON_ID)
        if row is None:
            row = AppSettings(id=SINGLETON_ID, instance_name=None, new_project_auto_advance={})
            session.add(row)
        row.structured_output_model_id = uuid.UUID(model_id) if model_id else None
        await session.commit()

    run_db(work)


def _get_settings_model() -> uuid.UUID | None:
    async def work(session: AsyncSession) -> uuid.UUID | None:
        row = await session.get(AppSettings, SINGLETON_ID)
        return row.structured_output_model_id if row is not None else None

    return run_db(work)


def test_litellm_harness_crud_and_cross_provider_validation(client: TestClient) -> None:
    gemini_profile = client.post(
        PROFILES, json={"name": "Gemini Cloud", "provider": "gemini", "token": "ai-secret"}
    ).json()
    anthropic_profile = make_profile(client, "Anthropic Proxy")

    # litellm requires provider_profile_id on create.
    no_profile = client.post(MODELS, json={"title": "Flash", "identifier": "gemini-2.5-flash", "harness": "litellm"})
    assert no_profile.status_code == 422

    # claude rejects non-anthropic profiles on create and patch.
    bad_claude = client.post(
        MODELS,
        json={"title": "Bad Claude", "identifier": "claude-bad", "harness": "claude", "provider_profile_id": gemini_profile["id"]},
    )
    assert bad_claude.status_code == 422
    assert bad_claude.json()["errors"][0]["loc"] == ["body", "provider_profile_id"]

    claude_model = make_model(client, "Claude Sonnet", "claude-sonnet-4")
    assert claude_model["instructor_mode"] == "auto"
    assert claude_model["used_in_settings"] is False
    bad_patch = client.patch(f"{MODELS}/{claude_model['id']}", json={"provider_profile_id": gemini_profile["id"]})
    assert bad_patch.status_code == 422
    assert bad_patch.json()["errors"][0]["loc"] == ["body", "provider_profile_id"]

    # litellm accepts any provider and supports instructor_mode CRUD.
    litellm_model = make_model(
        client,
        "Gemini Flash",
        "gemini-2.5-flash",
        harness="litellm",
        instructor_mode="json",
        provider_profile_id=gemini_profile["id"],
    )
    assert (litellm_model["harness"], litellm_model["instructor_mode"]) == ("litellm", "json")

    updated = client.patch(
        f"{MODELS}/{litellm_model['id']}",
        json={"instructor_mode": "tools", "provider_profile_id": anthropic_profile["id"]},
    )
    assert updated.status_code == 200
    assert (updated.json()["instructor_mode"], updated.json()["provider_profile_id"]) == ("tools", anthropic_profile["id"])

    # harness is immutable in PATCH (even sending the same value is forbidden).
    for h in ("claude", "litellm"):
        assert client.patch(f"{MODELS}/{litellm_model['id']}", json={"harness": h}).status_code == 422

    # Clearing provider_profile_id on a litellm model is rejected with 422.
    clear_litellm = client.patch(f"{MODELS}/{litellm_model['id']}", json={"provider_profile_id": None})
    assert clear_litellm.status_code == 422
    assert clear_litellm.json()["errors"][0]["loc"] == ["body", "provider_profile_id"]


def test_agents_reject_litellm_models_on_create_and_update(client: TestClient) -> None:
    project = make_project(client)
    gemini_profile = client.post(
        PROFILES, json={"name": "Gemini Cloud", "provider": "gemini", "token": "ai-secret"}
    ).json()
    litellm_model = make_model(
        client, "Gemini Flash", "gemini-2.5-flash", harness="litellm", provider_profile_id=gemini_profile["id"]
    )
    claude_model = make_model(client, "Sonnet", "claude-sonnet-4")

    bad_create = client.post(
        f"/api/v1/projects/{project['id']}/agents",
        json={"name": "Bot", "prompt": "x", "model_id": litellm_model["id"]},
    )
    assert bad_create.status_code == 422
    assert bad_create.json()["errors"][0]["loc"] == ["body", "model_id"]
    assert "not compatible with CLI agents" in bad_create.json()["errors"][0]["msg"]

    agent = linked_agent(client, project["id"], claude_model, "Dev")
    bad_patch = client.patch(agent_url(project["id"], agent["id"]), json={"model_id": litellm_model["id"]})
    assert bad_patch.status_code == 422
    assert bad_patch.json()["errors"][0]["loc"] == ["body", "model_id"]
    assert client.get(agent_url(project["id"], agent["id"])).json()["model_id"] == claude_model["id"]


# ---------- effort levels (epic f075e931) ----------


def test_create_normalizes_available_efforts_to_the_registry_order(client: TestClient) -> None:
    model = make_model(client, available_efforts=["max", "low", "max", "high"])
    assert model["available_efforts"] == ["low", "high", "max"]
    assert client.get(MODELS).json()[0]["available_efforts"] == ["low", "high", "max"]

    agy = make_model(client, "Antigravity", "antigravity", harness="agy", available_efforts=["high", "low"])
    assert agy["available_efforts"] == ["low", "high"]


def test_available_efforts_default_to_empty_and_an_empty_list_disables_them(client: TestClient) -> None:
    model = make_model(client)
    assert model["available_efforts"] == []
    cleared = client.patch(f"{MODELS}/{model['id']}", json={"available_efforts": []})
    assert cleared.status_code == 200 and cleared.json()["available_efforts"] == []


def test_unknown_effort_level_is_a_422_on_the_field(client: TestClient) -> None:
    body = {"title": "X", "identifier": "x", "available_efforts": ["ultra"]}
    response = client.post(MODELS, json=body)
    assert response.status_code == 422
    assert response.json()["errors"][0]["loc"] == ["body", "available_efforts"]

    model = make_model(client)
    patch = client.patch(f"{MODELS}/{model['id']}", json={"available_efforts": ["ultra"]})
    assert patch.status_code == 422
    assert patch.json()["errors"][0]["loc"] == ["body", "available_efforts"]


def test_litellm_accepts_only_an_empty_effort_list(client: TestClient) -> None:
    profile = make_profile(client)
    payload = {
        "title": "Gemini Flash",
        "identifier": "gemini-2.5-flash",
        "harness": "litellm",
        "provider_profile_id": profile["id"],
    }
    rejected = client.post(MODELS, json={**payload, "available_efforts": ["low"]})
    assert rejected.status_code == 422
    assert rejected.json()["errors"][0]["loc"] == ["body", "available_efforts"]

    model = make_model(client, **payload, available_efforts=[])
    assert model["available_efforts"] == []
    patch = client.patch(f"{MODELS}/{model['id']}", json={"available_efforts": ["low"]})
    assert patch.status_code == 422
    assert patch.json()["errors"][0]["loc"] == ["body", "available_efforts"]


def test_patch_normalizes_the_list_and_null_keeps_it(client: TestClient) -> None:
    model = make_model(client, available_efforts=["high", "low"])
    url = f"{MODELS}/{model['id']}"
    updated = client.patch(url, json={"available_efforts": ["max", "medium", "max"]})
    assert updated.json()["available_efforts"] == ["medium", "max"]
    assert client.patch(url, json={"title": "Renamed"}).json()["available_efforts"] == ["medium", "max"]
    # An explicit null means "unchanged" (D13); only [] clears the list.
    assert client.patch(url, json={"available_efforts": None}).json()["available_efforts"] == ["medium", "max"]


def test_removing_a_level_clears_the_effort_of_affected_agents_without_bumping_versions(
    client: TestClient,
) -> None:
    project = make_project(client)
    model = make_model(client, available_efforts=["low", "high", "max"])
    high = linked_agent(client, project["id"], model, "High")
    low = linked_agent(client, project["id"], model, "Low")
    other_model = make_model(client, "Opus", "claude-opus-4", available_efforts=["high"])
    unrelated = linked_agent(client, project["id"], other_model, "Unrelated")
    set_agent_effort(high, "high")
    set_agent_effort(low, "low")
    set_agent_effort(unrelated, "high")

    with client.websocket_connect(f"/ws/clients?project_id={project['id']}") as browser:
        browser.receive_json()  # RUNNER_STATUS
        response = client.patch(f"{MODELS}/{model['id']}", json={"available_efforts": ["low", "max"]})
        assert browser.receive_json() == {"type": "AGENTS_CHANGED", "project_id": project["id"]}
    assert response.status_code == 200
    assert response.json()["available_efforts"] == ["low", "max"]
    assert response.json()["adjusted_agents"] == 1
    assert (agent_effort(high), agent_effort(low), agent_effort(unrelated)) == (None, "low", "high")
    # Adjusting the derived field does not change what the runner executes: versions stay.
    assert (version(client, high), version(client, low), version(client, unrelated)) == (1, 1, 1)


def test_clearing_the_list_clears_every_effort(client: TestClient) -> None:
    project = make_project(client)
    model = make_model(client, available_efforts=["low", "high"])
    agents = [linked_agent(client, project["id"], model, name) for name in ("A", "B")]
    for agent, effort in zip(agents, ("low", "high"), strict=True):
        set_agent_effort(agent, effort)

    response = client.patch(f"{MODELS}/{model['id']}", json={"available_efforts": []})
    assert response.status_code == 200
    assert (response.json()["available_efforts"], response.json()["adjusted_agents"]) == ([], 2)
    assert [agent_effort(agent) for agent in agents] == [None, None]
    assert [version(client, agent) for agent in agents] == [1, 1]


def test_adding_a_level_or_reordering_the_list_changes_no_agent(client: TestClient) -> None:
    project = make_project(client)
    model = make_model(client, available_efforts=["low"])
    agent = linked_agent(client, project["id"], model)
    set_agent_effort(agent, "low")

    added = client.patch(f"{MODELS}/{model['id']}", json={"available_efforts": ["max", "low"]})
    assert (added.json()["available_efforts"], added.json()["adjusted_agents"]) == (["low", "max"], 0)
    assert agent_effort(agent) == "low" and version(client, agent) == 1


def test_identifier_and_list_edit_together_bump_the_version_and_adjust(client: TestClient) -> None:
    project = make_project(client)
    model = make_model(client, available_efforts=["low", "high"])
    agent = linked_agent(client, project["id"], model)
    set_agent_effort(agent, "high")

    response = client.patch(
        f"{MODELS}/{model['id']}",
        json={"identifier": "claude-sonnet-5", "available_efforts": ["low"]},
    )
    assert response.status_code == 200
    assert (response.json()["identifier"], response.json()["adjusted_agents"]) == ("claude-sonnet-5", 1)
    assert agent_effort(agent) is None
    # The identifier change still bumps the version, as before.
    assert version(client, agent) == 2


def test_deleting_a_model_clears_the_effort_of_its_agents(client: TestClient) -> None:
    project = make_project(client)
    model = make_model(client, available_efforts=["high"])
    agent = linked_agent(client, project["id"], model)
    set_agent_effort(agent, "high")

    deleted = client.delete(f"{MODELS}/{model['id']}", params={"confirm_title": "Sonnet"})
    assert deleted.status_code == 204
    detail = client.get(agent_url(project["id"], agent["id"])).json()
    assert (detail["model_id"], detail["version"]) == (None, 2)
    assert agent_effort(agent) is None


def test_model_used_in_settings_blocks_clearing_profile_and_requires_confirm_title_on_delete(client: TestClient) -> None:
    profile = make_profile(client)
    model = make_model(client, "Sonnet Normalizer", "claude-sonnet-4", provider_profile_id=profile["id"])
    _set_settings_model(model["id"])

    listed = client.get(MODELS).json()
    assert listed[0]["used_in_settings"] is True

    # Clearing provider_profile_id while referenced by AppSettings -> 409 model_used_in_settings.
    blocked_clear = client.patch(f"{MODELS}/{model['id']}", json={"provider_profile_id": None})
    assert blocked_clear.status_code == 409
    assert blocked_clear.json()["code"] == "model_used_in_settings"

    # Renaming keeps used_in_settings=True in response.
    renamed = client.patch(f"{MODELS}/{model['id']}", json={"title": "Sonnet Global"})
    assert renamed.status_code == 200 and renamed.json()["used_in_settings"] is True

    # Deleting without confirm_title fails with 409 model_in_use (used_in_settings=True, usages=[]).
    needs_confirm = client.delete(f"{MODELS}/{model['id']}")
    assert needs_confirm.status_code == 409
    assert needs_confirm.json()["code"] == "model_in_use"
    assert needs_confirm.json()["usages"] == []
    assert needs_confirm.json()["used_in_settings"] is True

    # Wrong confirm_title -> 422, leaving model and AppSettings intact.
    wrong = client.delete(f"{MODELS}/{model['id']}", params={"confirm_title": "Wrong"})
    assert wrong.status_code == 422
    assert _get_settings_model() == uuid.UUID(model["id"])

    # Matching confirm_title clears AppSettings.structured_output_model_id and deletes the model.
    deleted = client.delete(f"{MODELS}/{model['id']}", params={"confirm_title": " Sonnet Global "})
    assert deleted.status_code == 204
    assert _get_settings_model() is None
    assert client.get(MODELS).json() == []


def test_usage_lists_global_agents_first_and_includes_them_in_delete_conflict(client: TestClient) -> None:
    proj_a = make_project(client, name="Alpha")
    proj_b = make_project(client, name="Beta")
    model = make_model(client)
    global_agent = make_agent(client, proj_a["id"], name="GlobalDev", model_id=model["id"], is_global=True)
    local_agent = linked_agent(client, proj_b["id"], model, name="LocalDev")

    expected = [
        {"project_id": None, "project_name": None, "agent_id": global_agent["id"], "agent_name": "GlobalDev", "role": "primary"},
        {"project_id": proj_b["id"], "project_name": "Beta", "agent_id": local_agent["id"], "agent_name": "LocalDev", "role": "primary"},
    ]
    assert client.get(f"{MODELS}/{model['id']}/usage").json() == expected

    conflict = client.delete(f"{MODELS}/{model['id']}")
    assert conflict.status_code == 409
    assert conflict.json()["code"] == "model_in_use"
    assert conflict.json()["usages"] == expected


def test_updating_and_deleting_model_used_by_global_agent_broadcasts_to_all_projects(client: TestClient) -> None:
    proj_a = make_project(client, name="Alpha")
    proj_b = make_project(client, name="Beta")
    model = make_model(client)
    global_agent = make_agent(client, proj_a["id"], name="GlobalDev", model_id=model["id"], is_global=True)

    with (
        client.websocket_connect(f"/ws/clients?project_id={proj_a['id']}") as ws_a,
        client.websocket_connect(f"/ws/clients?project_id={proj_b['id']}") as ws_b,
    ):
        ws_a.receive_json()  # RUNNER_STATUS
        ws_b.receive_json()  # RUNNER_STATUS

        patched = client.patch(f"{MODELS}/{model['id']}", json={"identifier": "claude-sonnet-4-5"})
        assert patched.status_code == 200
        assert ws_a.receive_json() == {"type": "AGENTS_CHANGED", "project_id": proj_a["id"]}
        assert ws_b.receive_json() == {"type": "AGENTS_CHANGED", "project_id": proj_b["id"]}

        deleted = client.delete(f"{MODELS}/{model['id']}", params={"confirm_title": "Sonnet"})
        assert deleted.status_code == 204
        assert ws_a.receive_json() == {"type": "AGENTS_CHANGED", "project_id": proj_a["id"]}
        assert ws_b.receive_json() == {"type": "AGENTS_CHANGED", "project_id": proj_b["id"]}

    detail = client.get(agent_url(proj_a["id"], global_agent["id"])).json()
    assert (detail["model_id"], detail["model"], detail["version"]) == (None, None, 3)


# ---------- fallback links (epic f80aaa16, D6) ----------


def fallback_agent(
    client: TestClient, project_id: str, fallback: dict[str, Any], name: str = "Backup", **extra: Any
) -> dict[str, Any]:
    return make_agent(client, project_id, name=name, fallback_model_id=fallback["id"], **extra)


def agent_row(agent: dict[str, Any]) -> Agent:
    async def work(session: AsyncSession) -> Agent:
        row = await session.get(Agent, uuid.UUID(agent["id"]))
        assert row is not None
        session.expunge(row)
        return row

    return run_db(work)


def test_usage_and_list_report_fallback_links_with_their_role(client: TestClient) -> None:
    alpha = make_project(client, name="Alpha")
    model = make_model(client)
    other = make_model(client, "Opus", "claude-opus-4")
    global_backup = fallback_agent(client, alpha["id"], model, "GlobalBackup", is_global=True)
    primary = linked_agent(client, alpha["id"], model, "Main")
    backup = fallback_agent(client, alpha["id"], model, "Backup", model_id=other["id"])

    assert client.get(f"{MODELS}/{model['id']}/usage").json() == [
        {
            "project_id": None,
            "project_name": None,
            "agent_id": global_backup["id"],
            "agent_name": "GlobalBackup",
            "role": "fallback",
        },
        {
            "project_id": alpha["id"],
            "project_name": "Alpha",
            "agent_id": backup["id"],
            "agent_name": "Backup",
            "role": "fallback",
        },
        {
            "project_id": alpha["id"],
            "project_name": "Alpha",
            "agent_id": primary["id"],
            "agent_name": "Main",
            "role": "primary",
        },
    ]
    counts = {m["title"]: m["usage_count"] for m in client.get(MODELS).json()}
    assert counts == {"Sonnet": 3, "Opus": 1}


def test_an_agent_linked_in_both_roles_lists_two_rows_but_counts_and_bumps_once(client: TestClient) -> None:
    """The agent API refuses it, but a row may hold the same model in both roles: count it once, bump it once."""
    project = make_project(client, name="Alpha")
    model = make_model(client, available_efforts=["low", "high"])
    agent = linked_agent(client, project["id"], model, "Both")

    async def link_both(session: AsyncSession) -> None:
        row = await session.get(Agent, uuid.UUID(agent["id"]))
        assert row is not None
        row.effort, row.fallback_model_id, row.fallback_effort = "high", uuid.UUID(model["id"]), "high"

    run_db(link_both)

    assert [u["role"] for u in client.get(f"{MODELS}/{model['id']}/usage").json()] == ["primary", "fallback"]
    assert client.get(MODELS).json()[0]["usage_count"] == 1
    adjusted = client.patch(
        f"{MODELS}/{model['id']}", json={"identifier": "claude-sonnet-5", "available_efforts": ["low"]}
    ).json()
    assert (adjusted["usage_count"], adjusted["adjusted_agents"]) == (1, 1)
    row = agent_row(agent)
    assert (row.effort, row.fallback_effort, row.version) == (None, None, 2)


def test_deleting_a_model_used_as_fallback_requires_the_title_and_clears_only_the_fallback(
    client: TestClient,
) -> None:
    alpha, beta = make_project(client, name="Alpha"), make_project(client, name="Beta")
    model = make_model(client, available_efforts=["high"])
    primary_model = make_model(client, "Opus", "claude-opus-4", available_efforts=["low"])
    global_backup = fallback_agent(client, alpha["id"], model, "GlobalBackup", is_global=True, fallback_effort="high")
    backup = fallback_agent(
        client, beta["id"], model, "Backup", model_id=primary_model["id"], effort="low", fallback_effort="high"
    )
    url = f"{MODELS}/{model['id']}"

    needs = client.delete(url)
    assert needs.status_code == 409 and needs.json()["code"] == "model_in_use"
    assert [(u["project_name"], u["agent_name"], u["role"]) for u in needs.json()["usages"]] == [
        (None, "GlobalBackup", "fallback"),
        ("Beta", "Backup", "fallback"),
    ]
    assert client.delete(url, params={"confirm_title": "Opus"}).status_code == 422
    assert agent_row(backup).fallback_model_id == uuid.UUID(model["id"])

    with (
        client.websocket_connect(f"/ws/clients?project_id={alpha['id']}") as ws_a,
        client.websocket_connect(f"/ws/clients?project_id={beta['id']}") as ws_b,
    ):
        ws_a.receive_json()  # RUNNER_STATUS
        ws_b.receive_json()  # RUNNER_STATUS
        assert client.delete(url, params={"confirm_title": "Sonnet"}).status_code == 204
        assert ws_a.receive_json() == {"type": "AGENTS_CHANGED", "project_id": alpha["id"]}
        assert ws_b.receive_json() == {"type": "AGENTS_CHANGED", "project_id": beta["id"]}

    for agent in (global_backup, backup):
        detail = client.get(agent_url(alpha["id"] if agent is global_backup else beta["id"], agent["id"])).json()
        assert (detail["fallback_model_id"], detail["fallback_model"], detail["fallback_effort"]) == (None, None, None)
        assert detail["version"] == 2
    # The primary link of the fallback agent is untouched.
    kept = client.get(agent_url(beta["id"], backup["id"])).json()
    assert (kept["model_id"], kept["effort"]) == (primary_model["id"], "low")
    assert [m["title"] for m in client.get(MODELS).json()] == ["Opus"]


def test_changing_identifier_or_profile_bumps_fallback_agents_and_broadcasts(client: TestClient) -> None:
    alpha, beta = make_project(client, name="Alpha"), make_project(client, name="Beta")
    profile = make_profile(client)
    model = make_model(client, "Haiku", "claude-haiku-4", provider_profile_id=profile["id"])
    other_profile = make_profile(client, "Other")
    local = make_model(client)
    global_backup = fallback_agent(client, alpha["id"], model, "GlobalBackup", is_global=True)
    backup = fallback_agent(client, beta["id"], model, "Backup", model_id=local["id"])
    untouched = linked_agent(client, beta["id"], local, "Untouched")

    with (
        client.websocket_connect(f"/ws/clients?project_id={alpha['id']}") as ws_a,
        client.websocket_connect(f"/ws/clients?project_id={beta['id']}") as ws_b,
    ):
        ws_a.receive_json()  # RUNNER_STATUS
        ws_b.receive_json()  # RUNNER_STATUS
        renamed = client.patch(f"{MODELS}/{model['id']}", json={"identifier": "claude-haiku-5"})
        assert renamed.status_code == 200 and renamed.json()["usage_count"] == 2
        assert ws_a.receive_json() == {"type": "AGENTS_CHANGED", "project_id": alpha["id"]}
        assert ws_b.receive_json() == {"type": "AGENTS_CHANGED", "project_id": beta["id"]}
        moved = client.patch(f"{MODELS}/{model['id']}", json={"provider_profile_id": other_profile["id"]})
        assert moved.status_code == 200
        assert ws_a.receive_json() == {"type": "AGENTS_CHANGED", "project_id": alpha["id"]}
        assert ws_b.receive_json() == {"type": "AGENTS_CHANGED", "project_id": beta["id"]}

    assert (agent_row(global_backup).version, agent_row(backup).version) == (3, 3)
    assert agent_row(untouched).version == 1
    # A title change still leaves them alone.
    client.patch(f"{MODELS}/{model['id']}", json={"title": "Haiku 5"})
    assert agent_row(backup).version == 3


def test_removing_a_level_clears_incompatible_fallback_efforts_without_bumping_versions(client: TestClient) -> None:
    project = make_project(client)
    model = make_model(client, available_efforts=["low", "high", "max"])
    primary_model = make_model(client, "Opus", "claude-opus-4", available_efforts=["high"])
    high_backup = fallback_agent(
        client, project["id"], model, "HighBackup", model_id=primary_model["id"], effort="high", fallback_effort="high"
    )
    low_backup = fallback_agent(client, project["id"], model, "LowBackup", fallback_effort="low")
    primary = linked_agent(client, project["id"], model, "Main")
    set_agent_effort(primary, "high")

    response = client.patch(f"{MODELS}/{model['id']}", json={"available_efforts": ["low", "max"]})
    assert response.status_code == 200
    assert response.json()["adjusted_agents"] == 2
    high_row, low_row, primary_row = agent_row(high_backup), agent_row(low_backup), agent_row(primary)
    assert (high_row.fallback_effort, low_row.fallback_effort, primary_row.effort) == (None, "low", None)
    # Only the effort of the link to this model is cleared: the primary effort on another model stays.
    assert high_row.effort == "high"
    assert (high_row.version, low_row.version, primary_row.version) == (1, 1, 1)
