"""Tests for multi-CLI harness registry, catalog policies, agent compatibility, settings guards, and env resolution (feature 035)."""

import uuid
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.harnesses import (
    AGY_EFFORT_LEVELS,
    CLAUDE_EFFORT_LEVELS,
    CODEX_EFFORT_LEVELS,
    HARNESS_REGISTRY,
)
from app.models import Agent, ModelCatalogEntry, ModelHarness, ProviderKind
from app.models.enums import EffortLevel
from app.schemas.agents import StepSpec
from app.schemas.provider_profiles import ProviderProfileCreate
from app.services import provider_profiles as profile_service
from app.services.structured_output import resolve_structured_model
from tests.conftest import make_agent, make_project, run_db
from tests.test_app_settings import body as settings_body


def _create_profile(
    client: TestClient,
    *,
    name: str = "Anthropic Profile",
    provider: str = "anthropic",
    base_url: str | None = "https://proxy.example.com",
    token: str = "sk-secret-harness-test",
) -> dict[str, Any]:
    resp = client.post(
        "/api/v1/provider-profiles",
        json={"name": name, "provider": provider, "base_url": base_url, "token": token},
    )
    assert resp.status_code == 201, resp.text
    result: dict[str, Any] = resp.json()
    return result


def _create_model(client: TestClient, **payload: Any) -> dict[str, Any]:
    resp = client.post("/api/v1/models", json=payload)
    assert resp.status_code == 201, resp.text
    result: dict[str, Any] = resp.json()
    return result


def test_get_harnesses_returns_registry_metadata_and_requires_auth(
    client: TestClient,
    anonymous_client: TestClient,
) -> None:
    assert anonymous_client.get("/api/v1/harnesses").status_code == 401

    resp = client.get("/api/v1/harnesses")
    assert resp.status_code == 200, resp.text
    items = resp.json()
    assert [item["id"] for item in items] == ["claude", "agy", "codex", "litellm"]

    by_id = {item["id"]: item for item in items}
    assert by_id["claude"] == {
        "id": "claude",
        "label": "CLI Claude + Plataforma",
        "description": (
            "Compatível com agentes CLI no Runner (perfil Anthropic opcional ou login local) "
            "e com chamadas estruturadas da plataforma."
        ),
        "kind": "cli",
        "profile_policy": "optional",
        "allowed_providers": ["anthropic"],
        "supports_structured_output": True,
        "effort_levels": ["low", "medium", "high", "xhigh", "max"],
    }
    assert by_id["agy"] == {
        "id": "agy",
        "label": "CLI Antigravity (agy)",
        "description": "Compatível com agentes CLI no Runner usando o login local da ferramenta agy.",
        "kind": "cli",
        "profile_policy": "none",
        "allowed_providers": [],
        "supports_structured_output": False,
        "effort_levels": ["low", "medium", "high", "xhigh", "max"],
    }
    assert by_id["codex"] == {
        "id": "codex",
        "label": "CLI Codex (codex)",
        "description": "Compatível com agentes CLI no Runner usando o login local da ferramenta codex.",
        "kind": "cli",
        "profile_policy": "none",
        "allowed_providers": [],
        "supports_structured_output": False,
        "effort_levels": ["none", "minimal", "low", "medium", "high", "xhigh"],
    }
    assert by_id["litellm"] == {
        "id": "litellm",
        "label": "Exclusivo da Plataforma (API)",
        "description": (
            "Exclusivo para chamadas diretas da plataforma; exige perfil de provedor "
            "e não aparece nos agentes CLI."
        ),
        "kind": "api",
        "profile_policy": "required",
        "allowed_providers": None,
        "supports_structured_output": True,
        "effort_levels": [],
    }


def test_harnesses_declare_effort_levels_in_canonical_order(client: TestClient) -> None:
    resp = client.get("/api/v1/harnesses")
    assert resp.status_code == 200, resp.text
    items = resp.json()
    by_id = {item["id"]: item for item in items}

    canonical = ["low", "medium", "high", "xhigh", "max"]
    assert by_id["claude"]["effort_levels"] == canonical
    assert by_id["agy"]["effort_levels"] == canonical
    assert by_id["codex"]["effort_levels"] == ["none", "minimal", "low", "medium", "high", "xhigh"]
    assert by_id["litellm"]["effort_levels"] == []

    # Each CLI declares its own scale; Claude and Antigravity stay unchanged and Codex never offers `max`.
    assert CLAUDE_EFFORT_LEVELS == AGY_EFFORT_LEVELS == tuple(EffortLevel(v) for v in canonical)
    assert CODEX_EFFORT_LEVELS == tuple(
        EffortLevel(v) for v in ("none", "minimal", "low", "medium", "high", "xhigh")
    )
    assert EffortLevel.MAX not in CODEX_EFFORT_LEVELS
    assert [spec.min_protocol for spec in HARNESS_REGISTRY.values()] == [10, 10, 23, 0]
    assert [item["id"] for item in items] == [spec.id.value for spec in HARNESS_REGISTRY.values()]
    for spec in HARNESS_REGISTRY.values():
        assert isinstance(spec.effort_levels, tuple)
        levels = [level.value for level in spec.effort_levels]
        assert by_id[spec.id.value]["effort_levels"] == levels
        assert len(levels) == len(set(levels))


def test_agy_model_profile_policy_and_scoped_identifier_uniqueness(client: TestClient) -> None:
    anthropic_profile = _create_profile(client, name="Anthropic")
    gemini_profile = _create_profile(client, name="Gemini", provider="gemini", base_url=None)

    # agy rejects non-null provider_profile_id on create (both schema and service levels).
    rejected = client.post(
        "/api/v1/models",
        json={
            "title": "AGY Bad",
            "identifier": "gemini-2.5-pro",
            "harness": "agy",
            "provider_profile_id": anthropic_profile["id"],
        },
    )
    assert rejected.status_code == 422

    # Same identifier can exist across claude, litellm, and agy.
    shared_identifier = "gemini-2.5-pro"
    _create_model(
        client,
        title="Claude Proxy Gemini",
        identifier=shared_identifier,
        harness="claude",
        provider_profile_id=anthropic_profile["id"],
    )
    _create_model(
        client,
        title="LiteLLM Gemini",
        identifier=shared_identifier,
        harness="litellm",
        provider_profile_id=gemini_profile["id"],
    )
    agy_model = _create_model(
        client,
        title="AGY Gemini Pro",
        identifier=shared_identifier,
        harness="agy",
        provider_profile_id=None,
    )
    assert agy_model["harness"] == "agy"
    assert agy_model["provider_profile_id"] is None

    # Duplicate (agy, identifier) -> 409 Conflict.
    dup_pair = client.post(
        "/api/v1/models",
        json={"title": "AGY Gemini Pro 2", "identifier": shared_identifier, "harness": "agy"},
    )
    assert dup_pair.status_code == 409

    # Duplicate global title -> 409 Conflict even with a different identifier.
    dup_title = client.post(
        "/api/v1/models",
        json={"title": "AGY Gemini Pro", "identifier": "other-model", "harness": "agy"},
    )
    assert dup_title.status_code == 409

    # PATCH on agy model also rejects setting a provider_profile_id.
    bad_patch = client.patch(
        f"/api/v1/models/{agy_model['id']}",
        json={"provider_profile_id": anthropic_profile["id"]},
    )
    assert bad_patch.status_code == 422
    assert bad_patch.json()["errors"][0]["loc"] == ["body", "provider_profile_id"]

    # Identifier update checks uniqueness within (agy, new_identifier).
    agy_other = _create_model(client, title="AGY Other", identifier="claude-sonnet-4-5", harness="agy")
    conflict_patch = client.patch(
        f"/api/v1/models/{agy_other['id']}",
        json={"identifier": shared_identifier},
    )
    assert conflict_patch.status_code == 409


def test_agents_accept_cli_harnesses_reject_api_and_expose_model_harness(client: TestClient) -> None:
    project = make_project(client)
    gemini_profile = _create_profile(client, name="Gemini", provider="gemini", base_url=None)
    claude_model = _create_model(client, title="Claude Sonnet", identifier="claude-sonnet-4-5", harness="claude")
    agy_model = _create_model(client, title="AGY Pro", identifier="gemini-2.5-pro", harness="agy")
    litellm_model = _create_model(
        client,
        title="LiteLLM Flash",
        identifier="gemini-2.5-flash",
        harness="litellm",
        provider_profile_id=gemini_profile["id"],
    )

    claude_agent = make_agent(client, project["id"], name="Claude Bot", model_id=claude_model["id"])
    agy_agent = make_agent(client, project["id"], name="AGY Bot", model_id=agy_model["id"])
    assert claude_agent["model"]["harness"] == "claude"
    assert agy_agent["model"]["harness"] == "agy"

    listed = {a["id"]: a for a in client.get(f"/api/v1/projects/{project['id']}/agents").json()}
    assert listed[claude_agent["id"]]["model"]["harness"] == "claude"
    assert listed[agy_agent["id"]]["model"]["harness"] == "agy"

    # litellm (kind == "api") is rejected.
    bad_create = client.post(
        f"/api/v1/projects/{project['id']}/agents",
        json={"name": "API Bot", "prompt": "x", "model_id": litellm_model["id"]},
    )
    assert bad_create.status_code == 422
    assert bad_create.json()["errors"][0]["loc"] == ["body", "model_id"]

    # Snapshot reflects the agy harness.
    async def read_snapshot(session: AsyncSession) -> dict[str, Any]:
        agent = await session.get(Agent, uuid.UUID(agy_agent["id"]))
        assert agent is not None
        return agent.snapshot()

    assert run_db(read_snapshot)["harness"] == "agy"


def test_app_settings_and_structured_output_reject_agy_models(client: TestClient) -> None:
    agy_model = _create_model(client, title="AGY Model", identifier="gemini-2.5-pro", harness="agy")

    put_resp = client.put(
        "/api/v1/settings",
        json=settings_body(structured_output_model_id=agy_model["id"]),
    )
    assert put_resp.status_code == 422
    assert put_resp.json()["errors"][0]["loc"] == ["body", "structured_output_model_id"]

    probe_resp = client.post(
        "/api/v1/settings/structured-output/test",
        json={"model_id": agy_model["id"]},
    )
    assert probe_resp.status_code == 422
    assert probe_resp.json()["errors"][0]["loc"] == ["body", "model_id"]


def test_resolve_structured_model_respects_agent_harness_and_supports_structured_output(client: TestClient) -> None:
    async def work(session: AsyncSession) -> None:
        profile = await profile_service.create_profile(
            session,
            ProviderProfileCreate(
                name="Anthropic Gateway",
                provider=ProviderKind.ANTHROPIC,
                base_url="https://gw.example.com",
                token="sk-gw-secret",
            ),
        )
        shared_ident = "shared-sonnet"
        claude_entry = ModelCatalogEntry(
            title="Claude Shared",
            identifier=shared_ident,
            harness=ModelHarness.CLAUDE,
            provider_profile_id=profile.id,
        )
        agy_entry = ModelCatalogEntry(
            title="AGY Shared",
            identifier=shared_ident,
            harness=ModelHarness.AGY,
            provider_profile_id=None,
        )
        session.add_all([claude_entry, agy_entry])
        await session.commit()

        # Explicit agy harness must NOT fall back to the claude entry with the same identifier.
        assert (
            await resolve_structured_model(
                session,
                agent_model_identifier=shared_ident,
                agent_harness=ModelHarness.AGY,
            )
            is None
        )
        assert await resolve_structured_model(session, agent_model_id=agy_entry.id) is None

        # Explicit claude harness (or None preferring supported harnesses) resolves the claude entry.
        resolved_claude = await resolve_structured_model(
            session,
            agent_model_identifier=shared_ident,
            agent_harness=ModelHarness.CLAUDE,
        )
        assert resolved_claude is not None and resolved_claude.model_id == claude_entry.id

        resolved_default = await resolve_structured_model(session, agent_model_identifier=shared_ident)
        assert resolved_default is not None and resolved_default.model_id == claude_entry.id

    run_db(work)


def test_provider_profile_update_blocks_incompatible_claude_models(client: TestClient) -> None:
    profile = _create_profile(client, name="Anthropic", provider="anthropic")
    claude_model = _create_model(
        client,
        title="Claude Sonnet",
        identifier="claude-sonnet-4-5",
        harness="claude",
        provider_profile_id=profile["id"],
    )

    blocked = client.patch(f"/api/v1/provider-profiles/{profile['id']}", json={"provider": "openai"})
    assert blocked.status_code == 409
    body = blocked.json()
    assert body["code"] == "provider_profile_claude_models"
    assert [m["id"] for m in body["models"]] == [claude_model["id"]]


def test_attach_agent_env_resolves_by_harness_and_omits_for_agy(client: TestClient) -> None:
    async def work(session: AsyncSession) -> tuple[dict[str, str] | None, dict[str, str] | None]:
        profile = await profile_service.create_profile(
            session,
            ProviderProfileCreate(
                name="Anthropic Gateway",
                provider=ProviderKind.ANTHROPIC,
                base_url="https://gw.example.com",
                token="sk-gw-secret",
            ),
        )
        shared_ident = "shared-model-id"
        session.add_all(
            [
                ModelCatalogEntry(
                    title="Claude Shared",
                    identifier=shared_ident,
                    harness=ModelHarness.CLAUDE,
                    provider_profile_id=profile.id,
                ),
                ModelCatalogEntry(
                    title="AGY Shared",
                    identifier=shared_ident,
                    harness=ModelHarness.AGY,
                    provider_profile_id=None,
                ),
            ]
        )
        await session.commit()

        claude_spec = StepSpec(
            step_index=0,
            agent_id=uuid.uuid4(),
            version=1,
            name="Claude Dev",
            model=shared_ident,
            harness=ModelHarness.CLAUDE.value,
            prompt="p",
        )
        agy_spec = StepSpec(
            step_index=1,
            agent_id=uuid.uuid4(),
            version=1,
            name="AGY Dev",
            model=shared_ident,
            harness=ModelHarness.AGY.value,
            prompt="p",
        )
        await profile_service.attach_agent_env(session, [claude_spec, agy_spec])
        return claude_spec.agent_env, agy_spec.agent_env

    claude_env, agy_env = run_db(work)
    assert claude_env == {
        "ANTHROPIC_BASE_URL": "https://gw.example.com",
        "ANTHROPIC_AUTH_TOKEN": "sk-gw-secret",
    }
    assert agy_env is None


def _codex(client: TestClient, title: str = "Codex GPT-5", identifier: str = "gpt-5-codex", **extra: Any) -> dict[str, Any]:
    return _create_model(client, title=title, identifier=identifier, harness="codex", **extra)


def test_codex_model_rejects_provider_profile_and_extra_efforts(client: TestClient) -> None:
    profile = _create_profile(client)
    with_profile = client.post(
        "/api/v1/models",
        json={"title": "Codex Bad", "identifier": "gpt-5", "harness": "codex", "provider_profile_id": profile["id"]},
    )
    assert with_profile.status_code == 422
    assert "provider_profile_id" in with_profile.text

    resp = client.post(
        "/api/v1/models",
        json={"title": "Codex Max", "identifier": "gpt-5", "harness": "codex", "available_efforts": ["max"]},
    )
    assert resp.status_code == 422
    assert resp.json()["errors"][0]["loc"] == ["body", "available_efforts"]

    # `none` and `minimal` belong to Codex only: Claude refuses them.
    claude = client.post(
        "/api/v1/models",
        json={"title": "Claude None", "identifier": "c", "harness": "claude", "available_efforts": ["none"]},
    )
    assert claude.status_code == 422

    created = _codex(client, available_efforts=["xhigh", "none", "high", "minimal", "none"])
    assert created["available_efforts"] == ["none", "minimal", "high", "xhigh"]


def test_codex_and_claude_share_an_identifier_but_a_repeated_pair_is_refused(client: TestClient) -> None:
    _create_model(client, title="Claude Shared", identifier="shared-id", harness="claude")
    codex = _codex(client, title="Codex Shared", identifier="shared-id")
    assert codex["harness"] == "codex"

    repeated = client.post(
        "/api/v1/models",
        json={"title": "Codex Shared Again", "identifier": "shared-id", "harness": "codex"},
    )
    assert repeated.status_code == 409
    assert "identifier" in repeated.text.lower() or "identificador" in repeated.text.lower()

    same_title = client.post(
        "/api/v1/models",
        json={"title": "Codex Shared", "identifier": "another-id", "harness": "codex"},
    )
    assert same_title.status_code == 409


def test_codex_agents_validate_effort_and_clear_it_when_the_level_or_model_goes_away(client: TestClient) -> None:
    project = make_project(client)
    codex = _codex(client, available_efforts=["none", "low", "high"])
    other = _codex(client, title="Codex Mini", identifier="gpt-5-mini", available_efforts=["low"])
    url = f"/api/v1/projects/{project['id']}/agents"

    rejected = client.post(url, json={"name": "A", "prompt": "x", "model_id": codex["id"], "effort": "xhigh"})
    assert rejected.status_code == 422
    assert rejected.json()["errors"][0]["loc"] == ["body", "effort"]

    none_agent = make_agent(client, project["id"], name="None", model_id=codex["id"], effort="none")
    high_agent = make_agent(client, project["id"], name="High", model_id=codex["id"], effort="high")
    assert none_agent["effort"] == "none"
    assert none_agent["model"]["harness"] == "codex"

    # Switching to a model without the chosen level clears the effort.
    switched = client.patch(
        f"{url}/{none_agent['id']}", json={"model_id": other["id"]}
    ).json()
    assert (switched["model"]["harness"], switched["effort"]) == ("codex", None)

    # Removing a level clears the effort of affected agents and reports how many.
    patched = client.patch(f"/api/v1/models/{codex['id']}", json={"available_efforts": ["none", "low"]})
    assert patched.status_code == 200
    assert patched.json()["adjusted_agents"] == 1
    assert client.get(f"{url}/{high_agent['id']}").json()["effort"] is None


def test_codex_model_stays_out_of_structured_output(client: TestClient) -> None:
    codex = _codex(client)
    put_resp = client.put("/api/v1/settings", json=settings_body(structured_output_model_id=codex["id"]))
    assert put_resp.status_code == 422
    assert put_resp.json()["errors"][0]["loc"] == ["body", "structured_output_model_id"]
    probe = client.post("/api/v1/settings/structured-output/test", json={"model_id": codex["id"]})
    assert probe.status_code == 422

    async def work(session: AsyncSession) -> None:
        session.add(ModelCatalogEntry(title="Claude Same", identifier="gpt-5-codex", harness=ModelHarness.CLAUDE))
        await session.commit()
        resolved = await resolve_structured_model(
            session, agent_model_identifier="gpt-5-codex", agent_harness=ModelHarness.CODEX
        )
        assert resolved is None

    run_db(work)
