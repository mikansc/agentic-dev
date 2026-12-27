"""The origin of the steps only adds its own fields (epic f8e061c6, D5, D6, D22; RF-18).

The same calls are read twice, with and without origin; every other reading must come out identical, field by field:
the summary (totals, series, models, agents), the list of calls, the groups with their signals and the triage. The
only fields allowed to differ are the ones that carry the split: `origin_split` of each agent row and group and the
`origin_since` of the summary and of the groups."""

import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import UsageRecord, UsageRecordModel, UsageRecordStep
from tests.conftest import make_project, run_db
from tests.test_agent_call_groups import AT, STAGE, add_call

ORIGIN_COLUMNS = {
    "origin_reported": False,
    **{
        f"{side}_{name}": None
        for side in ("main", "subagent")
        for name in ("steps", "input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens")
    },
}
RANGE = {"from": "2026-10-01", "to": "2026-10-30", "tz": "America/Sao_Paulo"}


@pytest.fixture
def project(client: TestClient) -> dict[str, Any]:
    return make_project(client, name="Alpha", repo_url="https://github.com/acme/alpha")


def add_calls_with_origin(project_id: str) -> list[str]:
    """Calls the way an updated runner records them: some with subagents, one with zeroed steps, one failed."""
    ids = [
        add_call(
            project_id,
            tool_signature="Read,Edit",
            mechanical_steps=8,
            input_tokens=1000,
            output_tokens=200,
            cache_read_tokens=50,
            origin_reported=True,
            main_steps=7,
            subagent_steps=3,
            main_input_tokens=700,
            main_output_tokens=150,
            main_cache_read_tokens=50,
            main_cache_write_tokens=0,
            subagent_input_tokens=300,
            subagent_output_tokens=50,
            subagent_cache_read_tokens=0,
            subagent_cache_write_tokens=0,
        )
        for _ in range(3)
    ]
    ids.append(add_call(project_id, run_status="failed", state="partial", input_tokens=40))
    ids.append(add_call(project_id, input_tokens=0, output_tokens=0, steps_count=2, cost_usd=None, state="none"))

    async def work(session: AsyncSession) -> None:
        for call_id in ids:
            record = await session.get(UsageRecord, uuid.UUID(call_id))
            assert record is not None
            record.models.append(UsageRecordModel(model="claude-opus-5-5", input_tokens=record.input_tokens))
            for position, origin in enumerate(("main", "subagent"), start=1):
                session.add(
                    UsageRecordStep(
                        usage_record_id=record.id,
                        position=position,
                        model="claude-opus-5-5",
                        input_tokens=record.input_tokens // 2,
                        origin=origin if record.origin_reported else None,
                        tools=[],
                    )
                )

    run_db(work)
    return ids


def strip_origin() -> None:
    """The same calls as an older runner would have recorded them."""

    async def work(session: AsyncSession) -> None:
        await session.execute(update(UsageRecord).values(**ORIGIN_COLUMNS))
        await session.execute(update(UsageRecordStep).values(origin=None))

    run_db(work)


ORIGIN_FIELDS = ("origin_split", "origin_since")


def without_origin_fields(body: dict[str, Any], rows: str) -> list[dict[str, Any]]:
    return [{k: v for k, v in row.items() if k not in ORIGIN_FIELDS} for row in body[rows]]


def readings(client: TestClient, project: dict[str, Any]) -> dict[str, Any]:
    base = f"/api/v1/projects/{project['id']}"
    summary = client.get("/api/v1/usage/summary", params=RANGE)
    listing = client.get(f"{base}/agent-calls", params=RANGE)
    groups = client.get(f"{base}/agent-call-groups", params=RANGE)
    for response in (summary, listing, groups):
        assert response.status_code == 200, response.text
    body = summary.json()
    return {
        "cards": body["totals"],
        "chart": body["series"],
        "by_model": body["models"],
        "by_agent": without_origin_fields(body, "agents"),
        "by_repository": body["by_repository"],
        "data_since": body["data_since"],
        "calls": listing.json(),
        "groups": without_origin_fields(groups.json(), "items"),
        "origin": {
            "agents": [row["origin_split"] for row in body["agents"]],
            "groups": [row["origin_split"] for row in groups.json()["items"]],
            "summary_since": body["origin_since"],
            "groups_since": groups.json()["origin_since"],
        },
    }


def test_every_reading_but_the_origin_fields_ignores_the_origin(client: TestClient, project: dict[str, Any]) -> None:
    add_calls_with_origin(project["id"])
    triage = {"stage_kind": STAGE[0], "stage_key": STAGE[1], "agent_name": "Implementer", "decision": "script"}
    assert client.put(f"/api/v1/projects/{project['id']}/agent-call-groups/triage", json=triage).status_code == 200
    with_origin = readings(client, project)
    # The fixture is not blind: the readings carry the calls, their signals and the saved triage.
    assert with_origin["cards"]["runs"] == 4
    assert with_origin["groups"][0]["triage"]["decision"] == "script"
    assert {s["key"] for s in with_origin["groups"][0]["signals"] if s["active"]} >= {"mechanical", "repeated"}

    strip_origin()

    without_origin = readings(client, project)
    # The split is what changed: the fixture is not blind to it either.
    assert with_origin["origin"]["agents"][0]["main"]["input"] == 3 * 700
    assert with_origin["origin"]["summary_since"] is not None
    assert without_origin["origin"]["summary_since"] is None
    assert without_origin["origin"]["agents"][0]["main"] is None
    for name, value in with_origin.items():
        if name != "origin":
            assert without_origin[name] == value, name
