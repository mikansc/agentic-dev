"""Candidates for savings: call groups by stage + agent and their signals (registro de chamadas, D8)."""

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import UsageRecord
from app.schemas.usage import AgentCallGroupList
from app.services import candidates
from tests.conftest import make_agent, make_project, run_db

AT = datetime(2026, 10, 10, 15, 0, tzinfo=UTC)
STAGE = ("column", "doing", "Doing")


def add_call(project_id: str, **fields: Any) -> str:
    """One call with usage and per-step detail by default; `fields` override any column."""
    call_id = uuid.uuid4()
    values: dict[str, Any] = {
        "id": call_id,
        "agent_run_id": uuid.uuid4(),
        "project_id": uuid.UUID(project_id),
        "source": "card",
        "agent_name": "Implementer",
        "run_status": "success",
        "occurred_at": AT,
        "state": "complete",
        "cost_usd": Decimal("1.0"),
        "stage_kind": STAGE[0],
        "stage_key": STAGE[1],
        "stage_label": STAGE[2],
        "input_tokens": 100,
        "output_tokens": 50,
        "steps_reported": True,
        "steps_count": 10,
        "mechanical_steps": 0,
    }
    values.update(fields)
    if values["state"] != "complete":
        values["cost_usd"] = None

    async def work(session: AsyncSession) -> None:
        session.add(UsageRecord(**values))

    run_db(work)
    return str(call_id)


def groups(project_id: str, **kwargs: Any) -> AgentCallGroupList:
    async def work(session: AsyncSession) -> AgentCallGroupList:
        return await candidates.list_groups(session, uuid.UUID(project_id), **kwargs)

    return run_db(work)


@pytest.fixture
def project(client: TestClient) -> dict[str, Any]:
    return make_project(client, name="Alpha", repo_url="https://github.com/acme/alpha")


def test_calls_with_different_signatures_form_one_group_with_the_most_common_ones(project: dict[str, Any]) -> None:
    for signature in ("Read,Edit", "Read,Edit", "Bash", None):
        add_call(project["id"], tool_signature=signature)
    add_call(project["id"], stage_key="review")  # another stage: another group
    add_call(project["id"], agent_name="Reviewer")  # another agent: another group
    result = groups(project["id"])
    assert len(result.items) == 3
    group = next(g for g in result.items if g.stage_key == "doing" and g.agent_name == "Implementer")
    assert group.calls == 4
    assert [(s.tool_signature, s.calls) for s in group.top_signatures] == [("Read,Edit", 2), ("Bash", 1)]


def test_cost_sums_only_known_values_and_counts_the_calls_without_cost(project: dict[str, Any]) -> None:
    add_call(project["id"], cost_usd=Decimal("2.0"))
    add_call(project["id"], cost_usd=Decimal("4.0"))
    add_call(project["id"], state="partial", input_tokens=300)
    add_call(project["id"], state="none", input_tokens=0, output_tokens=0)
    [group] = groups(project["id"]).items
    assert (group.calls, group.cost_usd, group.avg_cost_usd, group.calls_without_cost) == (4, 6.0, 3.0, 2)
    assert (group.tokens.input, group.tokens.output, group.tokens.total) == (500, 150, 650)


def test_a_group_without_any_cost_has_no_cost_and_no_average(project: dict[str, Any]) -> None:
    add_call(project["id"], state="partial")
    [group] = groups(project["id"]).items
    assert (group.cost_usd, group.avg_cost_usd, group.calls_without_cost) == (None, None, 1)


def test_the_agent_is_told_apart_by_id_or_by_name_once_deleted(project: dict[str, Any], client: TestClient) -> None:
    live = make_agent(client, project["id"], name="Live")
    add_call(project["id"], agent_id=uuid.UUID(live["id"]), agent_name="Live")
    add_call(project["id"], agent_id=uuid.UUID(live["id"]), agent_name="Live renamed")
    add_call(project["id"], agent_name="Gone")
    add_call(project["id"], agent_name="Gone")
    add_call(project["id"], agent_name="Other")
    by_name = {g.agent_name: g for g in groups(project["id"]).items}
    assert len(by_name) == 3  # the live agent is one group whatever the name in each call
    assert by_name["Live renamed"].calls == 2 and not by_name["Live renamed"].deleted
    assert by_name["Gone"].calls == 2 and by_name["Gone"].deleted and by_name["Gone"].agent_id is None
    assert by_name["Other"].calls == 1


def test_groups_come_ordered_by_known_cost_with_no_cost_last(project: dict[str, Any]) -> None:
    add_call(project["id"], agent_name="Cheap", cost_usd=Decimal("1.0"))
    add_call(project["id"], agent_name="Dear", cost_usd=Decimal("9.0"))
    add_call(project["id"], agent_name="Free", state="partial")
    assert [g.agent_name for g in groups(project["id"]).items] == ["Dear", "Cheap", "Free"]


def test_period_keeps_whole_local_days_and_only_this_project(client: TestClient, project: dict[str, Any]) -> None:
    other = make_project(client, name="Beta", repo_url="https://github.com/acme/beta")
    add_call(project["id"], occurred_at=datetime(2026, 10, 10, 15, tzinfo=UTC))
    add_call(project["id"], occurred_at=datetime(2026, 9, 1, 15, tzinfo=UTC))
    add_call(other["id"], occurred_at=datetime(2026, 10, 10, 15, tzinfo=UTC))
    period = {"date_from": date(2026, 10, 1), "date_to": date(2026, 10, 31), "tz_name": "America/Sao_Paulo"}
    assert groups(project["id"], **period).items[0].calls == 1
    assert groups(project["id"]).items[0].calls == 2
