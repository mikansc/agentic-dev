"""Candidates for savings: call groups by stage + agent and their signals (registro de chamadas, D8)."""

import uuid
from datetime import UTC, date, datetime, timedelta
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


def signals(project_id: str) -> dict[str, Any]:
    [group] = groups(project_id).items
    assert [s.key for s in group.signals] == [
        "mechanical", "repeated", "predictable_output", "inflated_context", "waste",
    ]
    return {s.key: s for s in group.signals}


def active(project_id: str) -> set[str]:
    return {key for key, signal in signals(project_id).items() if signal.active}


def add_calls(project_id: str, count: int = 3, **fields: Any) -> None:
    for _ in range(count):
        add_call(project_id, **fields)


def test_a_plain_group_has_no_signal_and_every_signal_carries_its_lever(project: dict[str, Any]) -> None:
    add_calls(project["id"])
    assert active(project["id"]) == set()
    assert all(signal.lever for signal in signals(project["id"]).values())


def test_mechanical_turns_on_with_enough_mechanical_steps(project: dict[str, Any]) -> None:
    add_calls(project["id"], mechanical_steps=6)
    assert active(project["id"]) == {"mechanical"}
    assert signals(project["id"])["mechanical"].value == 0.6


def test_mechanical_stays_off_below_the_ratio_or_without_step_detail(project: dict[str, Any]) -> None:
    add_calls(project["id"], mechanical_steps=4)
    assert "mechanical" not in active(project["id"])
    add_calls(project["id"], 10, mechanical_steps=None, steps_reported=False, steps_count=None, agent_name="Old")
    [group] = [g for g in groups(project["id"]).items if g.agent_name == "Old"]
    assert not {s.key: s for s in group.signals}["mechanical"].active


def test_repeated_turns_on_when_most_calls_share_a_signature(project: dict[str, Any]) -> None:
    add_calls(project["id"], 3, tool_signature="Read,Edit")
    add_call(project["id"], tool_signature="Bash")
    assert active(project["id"]) == {"repeated"}


def test_repeated_stays_off_when_signatures_differ(project: dict[str, Any]) -> None:
    for signature in ("A", "B", "C", "A"):
        add_call(project["id"], tool_signature=signature)
    assert active(project["id"]) == set()


def test_predictable_output_needs_structured_output_and_a_low_output_ratio(project: dict[str, Any]) -> None:
    add_calls(project["id"], output_kind="json", input_tokens=10_000, output_tokens=100)
    assert active(project["id"]) == {"predictable_output"}


def test_predictable_output_stays_off_for_text_or_a_high_output_ratio(project: dict[str, Any]) -> None:
    add_calls(project["id"], output_kind="markdown", input_tokens=10_000, output_tokens=100)
    add_calls(project["id"], output_kind="json", input_tokens=1_000, output_tokens=900, agent_name="Talker")
    assert all(not s.active for g in groups(project["id"]).items for s in g.signals if s.key == "predictable_output")


def test_inflated_context_needs_big_steps_with_little_cache_read(project: dict[str, Any]) -> None:
    add_calls(project["id"], input_tokens=250_000, cache_read_tokens=10_000)
    assert active(project["id"]) == {"inflated_context"}


def test_inflated_context_stays_off_when_the_cache_is_read_or_the_steps_are_small(project: dict[str, Any]) -> None:
    add_calls(project["id"], input_tokens=10_000, cache_read_tokens=250_000, agent_name="Cached")
    add_calls(project["id"], input_tokens=50_000, cache_read_tokens=0, agent_name="Small")
    assert all(not s.active for g in groups(project["id"]).items for s in g.signals)


def test_waste_sums_the_tokens_of_failed_cancelled_and_retried_runs(project: dict[str, Any]) -> None:
    add_call(project["id"], input_tokens=100, output_tokens=0)
    add_call(project["id"], input_tokens=100, output_tokens=0, run_status="failed")
    add_call(project["id"], input_tokens=100, output_tokens=0, run_status="cancelled")
    add_call(project["id"], input_tokens=100, output_tokens=0, retry_of_run_id=uuid.uuid4())
    [group] = groups(project["id"]).items
    assert group.wasted_tokens == 300  # CA-11: retry, failed and cancelled
    assert active(project["id"]) == {"waste"}
    assert signals(project["id"])["waste"].value == 0.75


def test_waste_stays_off_for_a_small_share(project: dict[str, Any]) -> None:
    add_calls(project["id"], 9, input_tokens=100, output_tokens=0)
    add_call(project["id"], input_tokens=100, output_tokens=0, run_status="failed")
    assert active(project["id"]) == set()
    assert groups(project["id"]).items[0].wasted_tokens == 100


def test_a_group_with_too_few_calls_shows_no_signal(project: dict[str, Any]) -> None:
    add_calls(project["id"], 2, mechanical_steps=10, run_status="failed")
    assert active(project["id"]) == set()


def test_none_calls_stay_out_of_every_signal(project: dict[str, Any]) -> None:
    """CA-10: three failed, mechanical, repeated calls that reported nothing turn no signal on."""
    add_calls(
        project["id"], state="none", mechanical_steps=10, tool_signature="Read", run_status="failed",
        output_kind="json", input_tokens=900_000, output_tokens=0,
    )
    assert active(project["id"]) == set()
    add_calls(project["id"], 3, input_tokens=100, output_tokens=0)
    # They neither add to the numerator nor weigh on the denominator of the live calls.
    assert active(project["id"]) == set()
    assert groups(project["id"]).items[0].calls == 6
    assert signals(project["id"])["waste"].value == 0.0


def api(client: TestClient, project_id: str, **params: Any) -> Any:
    return client.get(f"/api/v1/projects/{project_id}/agent-call-groups", params=params)


def test_endpoint_returns_groups_with_signatures_cost_and_signals(client: TestClient, project: dict[str, Any]) -> None:
    for signature in ("Read,Edit", "Read,Edit", "Read,Edit", "Bash"):
        add_call(project["id"], tool_signature=signature, mechanical_steps=8)
    add_call(project["id"], state="partial")
    response = api(client, project["id"])
    assert response.status_code == 200, response.text
    [group] = response.json()["items"]
    assert (group["calls"], group["cost_usd"], group["calls_without_cost"]) == (5, 4.0, 1)
    assert group["top_signatures"][0] == {"tool_signature": "Read,Edit", "calls": 3}
    assert {s["key"] for s in group["signals"] if s["active"]} == {"mechanical", "repeated"}


def test_endpoint_filters_by_period_and_validates_the_query(client: TestClient, project: dict[str, Any]) -> None:
    add_call(project["id"], occurred_at=datetime(2026, 9, 1, 15, tzinfo=UTC))
    period = {"from": "2026-10-01", "to": "2026-10-31", "tz": "America/Sao_Paulo"}
    assert api(client, project["id"], **period).json()["items"] == []
    assert len(api(client, project["id"]).json()["items"]) == 1
    assert api(client, project["id"], **{**period, "tz": "Nowhere/Land"}).status_code == 422
    assert api(client, project["id"], **{"from": "2026-10-31", "to": "2026-10-01"}).status_code == 422
    assert api(client, project["id"], **{"from": "2026-10-01"}).status_code == 422
    assert api(client, str(uuid.uuid4())).status_code == 404


def test_any_signed_in_user_can_read_the_groups(client: TestClient, login_as: Any, project: dict[str, Any]) -> None:
    add_call(project["id"])
    member, _ = login_as(role="member")
    assert len(api(member, project["id"]).json()["items"]) == 1


def test_a_year_of_calls_is_aggregated_by_the_database(project: dict[str, Any], client: TestClient) -> None:
    """RNF-03: many calls are summed by SQL; the answer has one row per group, not per call."""
    stages = [("column", f"stage{n}", f"Stage {n}") for n in range(4)]

    async def work(session: AsyncSession) -> None:
        for n in range(3000):
            stage = stages[n % 4]
            session.add(
                UsageRecord(
                    agent_run_id=uuid.uuid4(), project_id=uuid.UUID(project["id"]), source="card", agent_name="Implementer",
                    run_status="success", occurred_at=datetime(2026, 1, 1, tzinfo=UTC) + timedelta(hours=n * 2),
                    state="complete", cost_usd=Decimal("0.5"), stage_kind=stage[0], stage_key=stage[1], stage_label=stage[2],
                    input_tokens=100, tool_signature=f"sig{n % 7}",
                )
            )

    run_db(work)
    response = api(client, project["id"], **{"from": "2026-01-01", "to": "2026-12-31", "tz": "UTC"})
    assert response.status_code == 200
    items = response.json()["items"]
    assert len(items) == 4 and sum(item["calls"] for item in items) == 3000
    assert all(len(item["top_signatures"]) == 5 for item in items)
