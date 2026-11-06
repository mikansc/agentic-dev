"""Model catalog API: permissions, uniqueness, validation, atomic edit / delete and agent links (cadastro de modelos)."""

import uuid
from decimal import Decimal
from collections.abc import Callable
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Agent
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
        {"title": "A", "identifier": "x", "harness": "codex"},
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
    expected = {"id": model["id"], "title": "Sonnet", "identifier": "claude-sonnet-4"}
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
        {"project_id": project["id"], "project_name": "Alpha", "agent_id": agent["id"], "agent_name": "Dev"}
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
        {"project_id": project["id"], "project_name": "Alpha", "agent_id": agent["id"], "agent_name": "Dev"}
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
