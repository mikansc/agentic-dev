"""Tokens by origin in the per-agent table and in the groups of candidates (epic f8e061c6, D5, D10-D15; RF-14 to RF-19)."""

import uuid
from datetime import UTC, date, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import db
from app.services import candidates
from app.services import usage as usage_service
from tests.conftest import make_project, run_db
from tests.test_agent_call_groups import AT, add_call

RANGE = {"from": "2026-10-01", "to": "2026-10-30", "tz": "UTC"}


@pytest.fixture
def project(client: TestClient) -> dict[str, Any]:
    return make_project(client, name="Alpha", repo_url="https://github.com/acme/alpha")


def reported_call(project_id: str, main: int, subagent: int, **fields: Any) -> str:
    """A call whose every step has an origin: `main` and `subagent` are input tokens; output is 1 per side."""
    values: dict[str, Any] = {
        "input_tokens": main + subagent,
        "output_tokens": 2,
        "origin_reported": True,
        "main_steps": 1,
        "subagent_steps": 1,
        "main_input_tokens": main,
        "main_output_tokens": 1,
        "main_cache_read_tokens": 0,
        "main_cache_write_tokens": 0,
        "subagent_input_tokens": subagent,
        "subagent_output_tokens": 1,
        "subagent_cache_read_tokens": 0,
        "subagent_cache_write_tokens": 0,
    }
    values.update(fields)
    return add_call(project_id, **values)


def summary(client: TestClient, **params: Any) -> dict[str, Any]:
    response = client.get("/api/v1/usage/summary", params={**RANGE, **params})
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def agent_row(body: dict[str, Any], name: str) -> dict[str, Any]:
    [row] = [row for row in body["agents"] if row["name"] == name]
    return row


def tokens(input: int = 0, output: int = 0) -> dict[str, int]:
    return {"input": input, "output": output, "cache_read": 0, "cache_write": 0, "total": input + output}


# ---------- the per-agent table of the summary ----------


def test_row_splits_main_subagent_and_unidentified_apart(client: TestClient, project: dict[str, Any]) -> None:
    reported_call(project["id"], 700, 300)
    reported_call(project["id"], 100, 0)
    add_call(project["id"], input_tokens=40, output_tokens=5)  # an old call: no origin
    split = agent_row(summary(client), "Implementer")["origin_split"]
    assert split == {
        "main": tokens(800, 2),
        "subagent": tokens(300, 2),
        "unidentified": tokens(40, 5),
        "unidentified_calls": 1,
        "partial_calls": 0,
    }


def test_row_without_any_identified_call_is_all_unidentified(client: TestClient, project: dict[str, Any]) -> None:
    add_call(project["id"], input_tokens=40, output_tokens=5)
    add_call(project["id"], input_tokens=10, output_tokens=0)
    split = agent_row(summary(client), "Implementer")["origin_split"]
    assert split["main"] is None and split["subagent"] is None
    assert split["unidentified"] == tokens(50, 5)
    assert split["unidentified_calls"] == 2


def test_a_real_zero_stays_a_zero_when_the_call_is_identified(client: TestClient, project: dict[str, Any]) -> None:
    reported_call(project["id"], 100, 0, subagent_output_tokens=0, subagent_steps=0, output_tokens=1)
    split = agent_row(summary(client), "Implementer")["origin_split"]
    assert split["subagent"] == tokens(0, 0)
    assert split["main"] == tokens(100, 1)
    assert split["unidentified_calls"] == 0


def test_platform_calls_and_calls_without_usage_are_in_no_bucket(client: TestClient, project: dict[str, Any]) -> None:
    reported_call(project["id"], 10, 10)
    add_call(project["id"], state="none", input_tokens=0, output_tokens=0, agent_name="NoData")
    add_call(project["id"], source="backend", agent_name="Platform", input_tokens=99, output_tokens=9)
    body = summary(client)
    assert agent_row(body, "NoData")["origin_split"] is None
    assert agent_row(body, "Platform")["origin_split"] is None
    # The mixed row ignores the call without usage as well: only the reported call is in its buckets.
    add_call(project["id"], state="none", input_tokens=0, output_tokens=0)
    split = agent_row(summary(client), "Implementer")["origin_split"]
    assert split["unidentified_calls"] == 0
    assert split["unidentified"] == tokens()


def test_calls_cut_at_the_step_cap_mark_the_split_as_partial(client: TestClient, project: dict[str, Any]) -> None:
    add_call(project["id"], steps_count=500, input_tokens=70, output_tokens=1)  # cut: the runner left it unidentified
    reported_call(project["id"], 5, 5, steps_count=499)
    split = agent_row(summary(client), "Implementer")["origin_split"]
    assert split["partial_calls"] == 1
    assert split["unidentified_calls"] == 1
    assert split["unidentified"] == tokens(70, 1)


def test_origin_since_is_the_first_identified_call_and_ignores_period_and_filters(
    client: TestClient, project: dict[str, Any]
) -> None:
    other = make_project(client, name="Beta", repo_url="https://github.com/acme/beta")
    assert summary(client)["origin_since"] is None
    reported_call(project["id"], 1, 1, occurred_at=datetime(2026, 9, 3, 12, 0, tzinfo=UTC))
    reported_call(project["id"], 1, 1, occurred_at=AT)
    reported_call(other["id"], 1, 1, occurred_at=datetime(2026, 8, 1, 12, 0, tzinfo=UTC))
    add_call(project["id"], occurred_at=datetime(2026, 7, 1, 12, 0, tzinfo=UTC))  # unidentified: does not count
    # The period holds none of the early calls, and the filters narrow to the other project or to nothing.
    assert summary(client, project_id=project["id"])["origin_since"].startswith("2026-09-03T12:00")
    assert summary(client, project_id=other["id"])["origin_since"].startswith("2026-08-01T12:00")
    assert summary(client)["origin_since"].startswith("2026-08-01T12:00")
    assert summary(client, project_id=project["id"], agent=f"deleted:{uuid.uuid4()}:Nobody")["origin_since"].startswith(
        "2026-09-03T12:00"
    )


# ---------- the groups of candidates ----------


def group_list(client: TestClient, project_id: str, **params: Any) -> dict[str, Any]:
    response = client.get(f"/api/v1/projects/{project_id}/agent-call-groups", params={**RANGE, **params})
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def test_group_carries_the_same_split_as_its_agent_row(client: TestClient, project: dict[str, Any]) -> None:
    reported_call(project["id"], 700, 300)
    reported_call(project["id"], 100, 0)
    add_call(project["id"], input_tokens=40, output_tokens=5)
    add_call(project["id"], steps_count=500, input_tokens=7, output_tokens=1)
    [group] = group_list(client, project["id"])["items"]
    assert group["origin_split"] == agent_row(summary(client), "Implementer")["origin_split"]
    assert group["origin_split"] == {
        "main": tokens(800, 2),
        "subagent": tokens(300, 2),
        "unidentified": tokens(47, 6),
        "unidentified_calls": 2,
        "partial_calls": 1,
    }


def test_group_without_an_identified_call_is_all_unidentified(client: TestClient, project: dict[str, Any]) -> None:
    add_call(project["id"], input_tokens=40, output_tokens=5)
    [group] = group_list(client, project["id"])["items"]
    assert group["origin_split"]["main"] is None and group["origin_split"]["subagent"] is None
    assert group["origin_split"]["unidentified"] == tokens(40, 5)


def test_group_of_platform_or_no_data_calls_has_no_split(client: TestClient, project: dict[str, Any]) -> None:
    add_call(project["id"], source="backend", agent_name="Platform", input_tokens=99)
    add_call(project["id"], state="none", agent_name="NoData", input_tokens=0, output_tokens=0)
    items = {g["agent_name"]: g for g in group_list(client, project["id"])["items"]}
    assert items["Platform"]["origin_split"] is None
    assert items["NoData"]["origin_split"] is None
    assert items["Platform"]["tokens"]["input"] == 99  # still in the group's own totals


def test_group_split_follows_the_period_but_the_origin_since_does_not(client: TestClient, project: dict[str, Any]) -> None:
    reported_call(project["id"], 10, 10, occurred_at=datetime(2026, 9, 3, 12, 0, tzinfo=UTC))
    add_call(project["id"], input_tokens=40, output_tokens=5)
    body = group_list(client, project["id"])
    [group] = body["items"]
    assert group["origin_split"]["main"] is None  # the identified call is before the period
    assert group["origin_split"]["unidentified_calls"] == 1
    assert body["origin_since"].startswith("2026-09-03T12:00")


def test_groups_without_any_identified_call_have_no_origin_since(client: TestClient, project: dict[str, Any]) -> None:
    add_call(project["id"])
    assert group_list(client, project["id"])["origin_since"] is None


# ---------- cost of reading (RNF-05) ----------


def statements_of(work: Any) -> list[str]:
    """The SQL one reading sends, captured on the shared engine and always detached afterwards."""
    sent: list[str] = []

    def record(*args: Any) -> None:
        sent.append(str(args[2]).lower())

    async def measured(session: AsyncSession) -> None:
        assert db.engine is not None
        event.listen(db.engine.sync_engine, "before_cursor_execute", record)
        try:
            await work(session)
        finally:
            event.remove(db.engine.sync_engine, "before_cursor_execute", record)

    run_db(measured)
    return sent


def read_both(project_id: str) -> Any:
    async def work(session: AsyncSession) -> None:
        await usage_service.summarize(
            session, date_from=date(2026, 10, 1), date_to=date(2026, 10, 30), tz_name="UTC", project_id=uuid.UUID(project_id)
        )
        await candidates.list_groups(session, uuid.UUID(project_id), date_from=date(2026, 10, 1), date_to=date(2026, 10, 30))

    return work


def test_splitting_by_origin_reads_only_the_call_columns_and_adds_no_query_per_call(
    client: TestClient, project: dict[str, Any]
) -> None:
    reported_call(project["id"], 1, 1)
    few = statements_of(read_both(project["id"]))
    for _ in range(30):
        reported_call(project["id"], 1, 1)
        add_call(project["id"], input_tokens=3)
    many = statements_of(read_both(project["id"]))
    # The reading does not grow with the calls, and the steps (the big table) are never read.
    assert len(many) == len(few)
    assert not [sql for sql in many if "usage_record_steps" in sql]
    # The split is computed in SQL with FILTER over the call columns.
    assert any("filter" in sql or "case when" in sql for sql in many if "main_input_tokens" in sql)
