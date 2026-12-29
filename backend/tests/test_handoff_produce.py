"""Handoff guided by the agent's manifest in the cloud (epic 04edd5a0, D6/D15).

The recovery schema and contract follow `produce`; `AGENT_RUN_FINISHED` checks the ceilings again.
The format cases shared with the Runner are in `test_handoff_schema.py`.
"""

import json
import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Agent, AgentRun
from app.schemas.context_manifest import ContextProduce
from app.schemas.handoff import HandoffContent
from app.services import handoffs as handoff_service
from app.services import structured_output
from tests.conftest import run_db, runner_online
from tests.test_handoff_dispatch import _finish, _move, _saved, _setup

PLAN = ContextProduce.model_validate(
    {
        "default_fields": ["summary", "decisions"],
        "extras": [
            {"key": "estrategia", "description": "Estratégia do plano", "max_chars": 20},
            {"key": "pontos_de_atencao", "max_chars": 2000},
        ],
    }
)


def test_schema_has_only_declared_fields_and_the_extras_object() -> None:
    schema = handoff_service.handoff_schema(PLAN).model_json_schema()
    assert set(schema["properties"]) == {"summary", "decisions", "extras"}
    assert set(schema["required"]) == {"summary", "decisions"}
    extras = schema["$defs"]["HandoffExtras"]
    assert set(extras["properties"]) == {"estrategia", "pontos_de_atencao"}
    assert "maxLength" not in json.dumps(schema)  # the cut comes after, never as an LLM validation error


def test_default_schema_is_the_four_text_fields() -> None:
    schema = handoff_service.handoff_schema(None).model_json_schema()
    assert set(schema["properties"]) == {"summary", "decisions", "pending", "risks"}


def test_schema_accepts_keys_in_pydantics_protected_namespace() -> None:
    produce = ContextProduce.model_validate({"extras": [{"key": "model_notes"}]})
    model = handoff_service.handoff_schema(produce)
    assert "model_notes" in model.model_json_schema()["$defs"]["HandoffExtras"]["properties"]


def test_schema_requires_the_declared_lists() -> None:
    with pytest.raises(ValidationError):
        handoff_service.handoff_schema(PLAN).model_validate({"summary": "S"})


def test_contract_lists_only_what_the_manifest_declares() -> None:
    text = handoff_service.handoff_contract_instructions(PLAN)
    assert "HandoffContent(summary, decisions, extras.estrategia, extras.pontos_de_atencao)" in text
    assert "`estrategia`: Estratégia do plano" in text and "`pending`" not in text and "`risks`" not in text
    default = handoff_service.handoff_contract_instructions(None)
    assert default == handoff_service.HANDOFF_CONTRACT_INSTRUCTIONS
    assert "HandoffContent(summary, decisions, pending, risks)" in default and "extras" not in default


def test_malformed_manifest_falls_back_to_the_default_produce() -> None:
    assert handoff_service.produce_from_manifest(None) is None
    assert handoff_service.produce_from_manifest({"produce": None}) is None
    assert handoff_service.produce_from_manifest({"produce": {"extras": [{"key": "Bad Key"}]}}) is None
    assert handoff_service.produce_from_manifest({"produce": {"extras": [{"key": "plano"}]}}) is not None


def test_extra_warnings_skip_codes_the_runner_already_gave() -> None:
    codes = ["handoff_extra_truncated", "handoff_extra_ignored"]
    assert [w["code"] for w in handoff_service.extra_warnings(codes)] == codes
    assert [w["code"] for w in handoff_service.extra_warnings(codes, known={"handoff_extra_ignored"})] == [
        "handoff_extra_truncated"
    ]


def test_normalize_recovers_extras_cuts_them_and_reports(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: dict[str, Any] = {}

    async def fake_extract(_session: AsyncSession, schema: Any, **kwargs: Any) -> Any:
        seen["schema"], seen["instructions"] = schema, kwargs["contract_instructions"]
        data = schema.model_validate(
            {"summary": "Plano", "decisions": ["d"], "extras": {"estrategia": "e" * 50, "pontos_de_atencao": "  "}}
        )
        return structured_output.StructuredCallOutcome(status="extracted", data=data)

    monkeypatch.setattr(structured_output, "extract_or_fail", fake_extract)
    warnings: list[str] = []

    async def invoke(session: AsyncSession) -> tuple[HandoffContent | None, str | None]:
        return await handoff_service.normalize_handoff_output(
            session, raw_output="x", project_id=uuid.uuid4(), produce=PLAN, warnings=warnings
        )

    content, detail = run_db(invoke)
    assert detail is None and content is not None
    assert content.model_dump() == {
        "summary": "Plano", "decisions": ["d"], "pending": [], "risks": [], "extras": {"estrategia": "e" * 20},
    }
    assert warnings == ["handoff_extra_truncated"]
    assert seen["schema"].__name__ == "RecoveredHandoff" and "`estrategia`" in seen["instructions"]


def _set_manifest(project_id: str, produce: dict[str, Any]) -> None:
    async def work(session: AsyncSession) -> None:
        # Only the column's last agent delivers: the others would need a handoff of their own (epic 04edd5a0, D13).
        for agent in await session.scalars(
            select(Agent).where(Agent.project_id == uuid.UUID(project_id), Agent.name.endswith("-second"))
        ):
            agent.context_manifest = {"schema_version": 1, "produce": produce}

    run_db(work)


def test_run_finished_revalidates_the_cuts_against_the_agents_manifest(client: TestClient) -> None:
    project, card = _setup(client, {"doing": {"handoff_produces": True}, "review": {"handoff_consumes": True}})
    _set_manifest(
        project["id"],
        {"default_fields": ["summary", "decisions", "pending", "risks"], "extras": [{"key": "estrategia", "max_chars": 10}]},
    )
    handoff = {
        "summary": "S", "decisions": [], "pending": [], "risks": [],
        "extras": {"estrategia": "x" * 15, "nao_declarado": "y"},
    }
    with runner_online(client, project) as runner:
        doing = _move(client, runner, card, "doing")
        assert doing is not None
        _finish(runner, card, doing, handoff=handoff)
    [saved] = _saved(card["id"])
    assert saved.content["extras"] == {"estrategia": "x" * 10}

    async def runs(session: AsyncSession) -> list[AgentRun]:
        return list(await session.scalars(select(AgentRun).where(AgentRun.job_id == uuid.UUID(doing["job_id"]))))

    codes = [w["code"] for r in run_db(runs) for w in (r.warnings or [])]
    assert sorted(codes) == ["handoff_extra_ignored", "handoff_extra_truncated"]


def test_a_handoff_without_extras_is_stored_as_before(client: TestClient) -> None:
    project, card = _setup(client, {"doing": {"handoff_produces": True}, "review": {"handoff_consumes": True}})
    with runner_online(client, project) as runner:
        doing = _move(client, runner, card, "doing")
        assert doing is not None
        _finish(runner, card, doing, handoff={"summary": "S", "decisions": [], "pending": [], "risks": []})
    [saved] = _saved(card["id"])
    assert saved.content == {"summary": "S", "decisions": [], "pending": [], "risks": []}
