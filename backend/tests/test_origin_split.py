"""Tokens by origin in the per-agent table and in the groups of candidates (epic f8e061c6, D5, D10-D15; RF-14 to RF-19)."""

import uuid
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.conftest import make_project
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
