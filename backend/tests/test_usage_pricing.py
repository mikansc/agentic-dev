"""Catalog price disambiguation by `(harness, identifier)` during usage recording (feature 035, T028/T035)."""

import uuid
from decimal import Decimal
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models import (
    AgentRun,
    AgentRunStatus,
    DiscoverIdea,
    DiscoverTurn,
    DiscoverTurnKind,
    DiscoverTurnStatus,
    IdeaKind,
    ModelCatalogEntry,
    ModelHarness,
    PipelineScope,
    UsageRecord,
)
from app.schemas.ws_messages import RunUsage
from app.services import usage as usage_service
from tests.conftest import make_agent, make_idea, make_project, run_db


def _add_catalog_model(
    *,
    title: str,
    identifier: str,
    harness: ModelHarness | str,
    price_in: str | None,
    price_out: str | None,
) -> uuid.UUID:
    async def work(session: AsyncSession) -> uuid.UUID:
        entry = ModelCatalogEntry(
            title=title,
            identifier=identifier,
            harness=harness,
            input_price_per_mtok=None if price_in is None else Decimal(price_in),
            output_price_per_mtok=None if price_out is None else Decimal(price_out),
        )
        session.add(entry)
        await session.commit()
        return entry.id

    return run_db(work)


def _create_run(
    project_id: str,
    agent_id: str,
    snapshot: dict[str, Any],
) -> AgentRun:
    async def work(session: AsyncSession) -> AgentRun:
        run = AgentRun(
            project_id=uuid.UUID(project_id),
            job_id=uuid.uuid4(),
            epic_id=uuid.uuid4(),
            scope=PipelineScope.CARD_GENERATION,
            target="card_generation",
            step_index=0,
            agent_id=uuid.UUID(agent_id),
            agent_snapshot=snapshot,
            status=AgentRunStatus.SUCCESS,
        )
        session.add(run)
        await session.commit()
        return run

    return run_db(work)


def _record_run_usage(run_id: uuid.UUID, usage_payload: dict[str, Any]) -> UsageRecord:
    parsed = RunUsage.model_validate(usage_payload)

    async def work(session: AsyncSession) -> UsageRecord:
        run = await session.get(AgentRun, run_id)
        assert run is not None
        record = await usage_service.record_usage(session, run_status="success", usage=parsed, run=run)
        assert record is not None
        await session.commit()
        loaded = await session.scalar(
            select(UsageRecord).where(UsageRecord.id == record.id).options(selectinload(UsageRecord.models))
        )
        assert loaded is not None
        return loaded

    return run_db(work)


def _usage_for(model: str, *, cost_usd: float | None = None) -> dict[str, Any]:
    return {
        "state": "complete",
        "input_tokens": 1_000_000,
        "output_tokens": 1_000_000,
        "cache_read_tokens": 0,
        "cache_write_tokens": 0,
        "cost_usd": cost_usd,
        "duration_ms": 1000,
        "num_turns": 1,
        "models": [
            {
                "model": model,
                "input_tokens": 1_000_000,
                "output_tokens": 1_000_000,
                "cache_read_tokens": 0,
                "cache_write_tokens": 0,
                "cost_usd": cost_usd,
            }
        ],
    }


def test_same_identifier_across_harnesses_uses_snapshot_harness_price(client: TestClient) -> None:
    _add_catalog_model(
        title="Gemini 2.5 Pro (agy)",
        identifier="gemini-2.5-pro",
        harness=ModelHarness.AGY,
        price_in="1",
        price_out="2",
    )
    _add_catalog_model(
        title="Gemini 2.5 Pro (litellm)",
        identifier="gemini-2.5-pro",
        harness=ModelHarness.LITELLM,
        price_in="10",
        price_out="20",
    )
    _add_catalog_model(
        title="Gemini 2.5 Pro (claude)",
        identifier="gemini-2.5-pro",
        harness=ModelHarness.CLAUDE,
        price_in="5",
        price_out="15",
    )

    project = make_project(client)
    agent = make_agent(client, project["id"], name="MultiHarness")

    agy_run = _create_run(
        project["id"],
        agent["id"],
        {"name": "MultiHarness", "harness": "agy", "model": "gemini-2.5-pro", "version": 1},
    )
    agy_record = _record_run_usage(agy_run.id, _usage_for("gemini-2.5-pro", cost_usd=None))
    assert (agy_record.state, agy_record.cost_source, agy_record.cost_usd) == ("complete", "calculated", Decimal("3"))
    assert agy_record.models[0].cost_usd == Decimal("3")

    claude_run = _create_run(
        project["id"],
        agent["id"],
        {"name": "MultiHarness", "harness": "claude", "model": "gemini-2.5-pro", "version": 1},
    )
    claude_record = _record_run_usage(claude_run.id, _usage_for("gemini-2.5-pro", cost_usd=0.99))
    assert (claude_record.state, claude_record.cost_source, claude_record.cost_usd) == (
        "complete",
        "calculated",
        Decimal("20"),
    )
    assert claude_record.models[0].cost_usd == Decimal("20")


def test_legacy_snapshot_without_harness_defaults_to_claude_for_shared_identifier(client: TestClient) -> None:
    _add_catalog_model(
        title="Shared Claude",
        identifier="shared-model",
        harness=ModelHarness.CLAUDE,
        price_in="2",
        price_out="4",
    )
    _add_catalog_model(
        title="Shared Agy",
        identifier="shared-model",
        harness=ModelHarness.AGY,
        price_in="20",
        price_out="40",
    )

    project = make_project(client)
    agent = make_agent(client, project["id"], name="LegacyAgent")
    legacy_run = _create_run(
        project["id"],
        agent["id"],
        {"name": "LegacyAgent", "model": "shared-model", "version": 1},
    )
    record = _record_run_usage(legacy_run.id, _usage_for("shared-model", cost_usd=None))
    assert (record.state, record.cost_source, record.cost_usd) == ("complete", "calculated", Decimal("6"))


def test_unique_identifier_falls_back_safely_when_harness_differs(client: TestClient) -> None:
    _add_catalog_model(
        title="Unique Submodel",
        identifier="unique-subagent-model",
        harness=ModelHarness.LITELLM,
        price_in="3",
        price_out="7",
    )

    project = make_project(client)
    agent = make_agent(client, project["id"], name="ClaudeAgent")
    run = _create_run(
        project["id"],
        agent["id"],
        {"name": "ClaudeAgent", "harness": "claude", "model": "claude-opus-5-5", "version": 1},
    )
    record = _record_run_usage(run.id, _usage_for("unique-subagent-model", cost_usd=0.1))
    assert (record.cost_source, record.cost_usd) == ("calculated", Decimal("10"))


def test_ambiguous_identifier_without_matching_harness_does_not_guess_price(client: TestClient) -> None:
    _add_catalog_model(
        title="Ambiguous Agy",
        identifier="ambiguous-model",
        harness=ModelHarness.AGY,
        price_in="1",
        price_out="2",
    )
    _add_catalog_model(
        title="Ambiguous LiteLLM",
        identifier="ambiguous-model",
        harness=ModelHarness.LITELLM,
        price_in="10",
        price_out="20",
    )

    project = make_project(client)
    agent = make_agent(client, project["id"], name="ClaudeAgent")
    run = _create_run(
        project["id"],
        agent["id"],
        {"name": "ClaudeAgent", "harness": "claude", "model": "ambiguous-model", "version": 1},
    )
    record = _record_run_usage(run.id, _usage_for("ambiguous-model", cost_usd=0.42))
    assert (record.state, record.cost_source, record.cost_usd) == ("complete", "cli", Decimal("0.42"))


def test_matching_harness_without_prices_does_not_fall_back_to_other_harness(client: TestClient) -> None:
    _add_catalog_model(
        title="Unpriced Agy",
        identifier="gemini-unpriced",
        harness=ModelHarness.AGY,
        price_in=None,
        price_out=None,
    )
    _add_catalog_model(
        title="Priced LiteLLM",
        identifier="gemini-unpriced",
        harness=ModelHarness.LITELLM,
        price_in="10",
        price_out="20",
    )

    project = make_project(client)
    agent = make_agent(client, project["id"], name="AgyAgent")
    run = _create_run(
        project["id"],
        agent["id"],
        {"name": "AgyAgent", "harness": "agy", "model": "gemini-unpriced", "version": 1},
    )
    record = _record_run_usage(run.id, _usage_for("gemini-unpriced", cost_usd=0.25))
    assert (record.state, record.cost_source, record.cost_usd) == ("complete", "cli", Decimal("0.25"))


def test_discover_turn_usage_disambiguates_by_snapshot_harness(client: TestClient) -> None:
    _add_catalog_model(
        title="Discover Agy",
        identifier="shared-discover",
        harness=ModelHarness.AGY,
        price_in="1",
        price_out="2",
    )
    _add_catalog_model(
        title="Discover Claude",
        identifier="shared-discover",
        harness=ModelHarness.CLAUDE,
        price_in="4",
        price_out="8",
    )

    project = make_project(client)
    idea = make_idea(client, project["id"], dispatch=False)

    async def record_turn(session: AsyncSession) -> UsageRecord:
        stored_idea = await session.get(DiscoverIdea, uuid.UUID(idea["id"]))
        assert stored_idea is not None
        turn = DiscoverTurn(
            id=uuid.uuid4(),
            idea_id=stored_idea.id,
            job_id=uuid.uuid4(),
            kind=DiscoverTurnKind.CHAT,
            status=DiscoverTurnStatus.SUCCEEDED,
            agent_snapshot={"name": "Discover", "harness": "agy", "model": "shared-discover", "version": 1},
        )
        session.add(turn)
        await session.flush()
        parsed = RunUsage.model_validate(_usage_for("shared-discover", cost_usd=None))
        record = await usage_service.record_usage(
            session,
            run_status="succeeded",
            usage=parsed,
            turn=turn,
            project_id=stored_idea.project_id,
            idea_kind=IdeaKind.PRODUCT,
        )
        assert record is not None
        await session.commit()
        return record

    record = run_db(record_turn)
    assert (record.source, record.state, record.cost_source, record.cost_usd) == (
        "discover",
        "complete",
        "calculated",
        Decimal("3"),
    )
