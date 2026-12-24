"""GET /projects/{id}/agent-calls and /agent-calls/{call_id} (registro de chamadas, D7)."""

import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import UsageRecord, UsageRecordModel, UsageRecordStep
from tests.conftest import make_project, run_db

Login = Callable[..., tuple[TestClient, Any]]
TZ = "America/Sao_Paulo"
PARAMS = {"from": "2026-10-01", "to": "2026-10-30", "tz": TZ}


def day(n: int, hour: int = 15) -> datetime:
    return datetime(2026, 10, n, hour, 0, tzinfo=UTC)


def add_call(
    project_id: str,
    *,
    at: datetime,
    cost: str | None = "1.0",
    tokens: int = 100,
    steps: int | None = None,
    stage: tuple[str, str, str] = ("column", "doing", "Doing"),
    name: str = "Implementer",
    agent_id: str | None = None,
    status: str = "success",
    state: str = "complete",
    with_steps: bool = False,
    repository_id: str | None = None,
) -> str:
    call_id = uuid.uuid4()

    async def work(session: AsyncSession) -> None:
        record = UsageRecord(
            id=call_id,
            agent_run_id=uuid.uuid4(),
            project_id=uuid.UUID(project_id),
            repository_id=uuid.UUID(repository_id) if repository_id else None,
            source="card",
            agent_id=uuid.UUID(agent_id) if agent_id else None,
            agent_name=name,
            run_status=status,
            occurred_at=at,
            state=state,
            input_tokens=tokens,
            cost_usd=Decimal(cost) if cost is not None and state == "complete" else None,
            stage_kind=stage[0],
            stage_key=stage[1],
            stage_label=stage[2],
            steps_reported=steps is not None,
            steps_count=steps,
        )
        record.models.append(UsageRecordModel(model="claude-opus-5-5", input_tokens=tokens))
        session.add(record)
        await session.flush()
        for position in range(1, (steps or 0) + 1) if with_steps else []:
            session.add(
                UsageRecordStep(
                    usage_record_id=call_id,
                    position=position,
                    model="claude-opus-5-5",
                    input_tokens=position * 10,
                    output_tokens=1,
                    text_chars=position,
                    tools=[{"name": "Read", "target": f"file{position}.py"}] if position % 2 else [],
                )
            )

    run_db(work)
    return str(call_id)


StepSpec = tuple[str | None, int, int]  # (origin, input tokens, output tokens)


def add_origin_call(
    project_id: str,
    specs: list[StepSpec],
    *,
    reported: bool,
    at: datetime | None = None,
    steps_count: int | None = None,
    model: str = "claude-opus-5-5",
) -> str:
    """A call with explicit steps; `reported` fills the per-origin counters the way recording does."""
    call_id = uuid.uuid4()
    total_in = sum(spec[1] for spec in specs)
    total_out = sum(spec[2] for spec in specs)

    async def work(session: AsyncSession) -> None:
        record = UsageRecord(
            id=call_id,
            agent_run_id=uuid.uuid4(),
            project_id=uuid.UUID(project_id),
            source="card",
            agent_name="Implementer",
            run_status="success",
            occurred_at=at or day(10),
            state="complete",
            input_tokens=total_in,
            output_tokens=total_out,
            cost_usd=Decimal("1.5"),
            stage_kind="column",
            stage_key="doing",
            stage_label="Doing",
            steps_reported=True,
            steps_count=steps_count if steps_count is not None else len(specs),
            origin_reported=reported,
        )
        if reported:
            for side in ("main", "subagent"):
                own = [spec for spec in specs if spec[0] == side]
                setattr(record, f"{side}_steps", len(own))
                setattr(record, f"{side}_input_tokens", sum(spec[1] for spec in own))
                setattr(record, f"{side}_output_tokens", sum(spec[2] for spec in own))
                setattr(record, f"{side}_cache_read_tokens", 0)
                setattr(record, f"{side}_cache_write_tokens", 0)
        session.add(record)
        await session.flush()
        session.add_all(
            UsageRecordStep(
                usage_record_id=call_id,
                position=position,
                model=model,
                input_tokens=spec[1],
                output_tokens=spec[2],
                text_chars=1,
                tools=[],
                origin=spec[0],
            )
            for position, spec in enumerate(specs, start=1)
        )

    run_db(work)
    return str(call_id)


def detail(client: TestClient, project_id: str, call: str) -> dict[str, Any]:
    response = client.get(f"/api/v1/projects/{project_id}/agent-calls/{call}")
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def calls(client: TestClient, project_id: str, **params: Any) -> dict[str, Any]:
    response = client.get(f"/api/v1/projects/{project_id}/agent-calls", params={**PARAMS, **params})
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def ids(page: dict[str, Any]) -> list[str]:
    return [item["id"] for item in page["items"]]


@pytest.fixture
def project(client: TestClient) -> dict[str, Any]:
    return make_project(client, name="Alpha", repo_url="https://github.com/acme/alpha")


def test_lists_only_the_project_calls_by_cost_descending_with_no_cost_last(
    client: TestClient, project: dict[str, Any]
) -> None:
    other = make_project(client, name="Beta", repo_url="https://github.com/acme/beta")
    cheap = add_call(project["id"], at=day(10), cost="0.5")
    dear = add_call(project["id"], at=day(11), cost="2.0")
    none = add_call(project["id"], at=day(12), state="none")
    add_call(other["id"], at=day(10), cost="9.0")
    page = calls(client, project["id"])
    assert ids(page) == [dear, cheap, none]
    assert page["total"] == 3
    assert [item["cost_usd"] for item in page["items"]] == [2.0, 0.5, None]


def test_cost_ties_fall_to_the_most_recent_call(client: TestClient, project: dict[str, Any]) -> None:
    older = add_call(project["id"], at=day(10), cost="1.0")
    newer = add_call(project["id"], at=day(11), cost="1.0")
    assert ids(calls(client, project["id"])) == [newer, older]


def test_filters_combine(client: TestClient, project: dict[str, Any]) -> None:
    keep = add_call(project["id"], at=day(10), name="Reviewer", status="failed", state="partial")
    add_call(project["id"], at=day(10), name="Implementer", status="failed", state="partial")  # agent
    add_call(project["id"], at=day(10), name="Reviewer", status="success", state="partial")  # status
    add_call(project["id"], at=day(10), name="Reviewer", status="failed", state="complete")  # state
    add_call(project["id"], at=day(20), name="Reviewer", status="failed", state="partial")  # period
    add_call(
        project["id"], at=day(10), name="Reviewer", status="failed", state="partial", stage=("discover", "discover", "Discover")
    )  # stage
    page = calls(
        client, project["id"], **{"from": "2026-10-05", "to": "2026-10-15"},
        agent=f"deleted:{project['id']}:Reviewer", status=["failed"], state=["partial"], stage_kind="column", stage_key="doing",
    )
    assert ids(page) == [keep]
    assert page["total"] == 1


def test_agent_filter_uses_the_dashboard_key(client: TestClient, project: dict[str, Any]) -> None:
    agent = str(uuid.uuid4())
    mine = add_call(project["id"], at=day(10), agent_id=None, name="Gone")
    add_call(project["id"], at=day(10), agent_id=None, name="Other")
    assert ids(calls(client, project["id"], agent=f"deleted:{project['id']}:Gone")) == [mine]
    assert calls(client, project["id"], agent=agent)["total"] == 0
    bad = client.get(f"/api/v1/projects/{project['id']}/agent-calls", params={**PARAMS, "agent": "nope"})
    assert bad.status_code == 422


def test_sorts_by_tokens_steps_and_date_in_both_directions(client: TestClient, project: dict[str, Any]) -> None:
    a = add_call(project["id"], at=day(10), tokens=300, steps=1)
    b = add_call(project["id"], at=day(12), tokens=100, steps=3)
    c = add_call(project["id"], at=day(11), tokens=200, steps=None)
    assert ids(calls(client, project["id"], sort="tokens", order="desc")) == [a, c, b]
    assert ids(calls(client, project["id"], sort="tokens", order="asc")) == [b, c, a]
    assert ids(calls(client, project["id"], sort="date", order="desc")) == [b, c, a]
    assert ids(calls(client, project["id"], sort="date", order="asc")) == [a, c, b]
    # Calls without steps come last in both directions.
    assert ids(calls(client, project["id"], sort="steps", order="desc")) == [b, a, c]
    assert ids(calls(client, project["id"], sort="steps", order="asc")) == [a, b, c]


def test_paginates(client: TestClient, project: dict[str, Any]) -> None:
    created = [add_call(project["id"], at=day(10 + i), cost=str(i + 1)) for i in range(3)]
    page = calls(client, project["id"], limit=2, offset=1)
    assert ids(page) == [created[1], created[0]]
    assert (page["total"], page["limit"], page["offset"]) == (3, 2, 1)


def test_steps_since_ignores_filters_and_other_projects(client: TestClient, project: dict[str, Any]) -> None:
    other = make_project(client, name="Beta", repo_url="https://github.com/acme/beta")
    add_call(other["id"], at=day(1), steps=2)
    assert calls(client, project["id"])["steps_since"] is None
    add_call(project["id"], at=day(20), steps=2)
    add_call(project["id"], at=day(15), steps=1)
    add_call(project["id"], at=day(5), steps=None)
    page = calls(client, project["id"], **{"from": "2026-10-18"})
    assert page["total"] == 1
    assert datetime.fromisoformat(page["steps_since"]) == day(15)


def test_detail_has_the_steps_in_order(client: TestClient, project: dict[str, Any]) -> None:
    call = add_call(project["id"], at=day(10), steps=3, with_steps=True)
    body = client.get(f"/api/v1/projects/{project['id']}/agent-calls/{call}").json()
    assert body["steps_reported"] is True
    assert [s["position"] for s in body["steps"]] == [1, 2, 3]
    first = body["steps"][0]
    assert first["model"] == "claude-opus-5-5"
    assert first["tokens"]["input"] == 10 and first["tokens"]["total"] == 11
    assert first["text_chars"] == 1
    assert first["tools"] == [{"name": "Read", "target": "file1.py"}]
    assert body["steps"][1]["tools"] == []
    assert [m["model"] for m in body["models"]] == ["claude-opus-5-5"]


def test_detail_splits_the_steps_by_origin(client: TestClient, project: dict[str, Any]) -> None:
    call = add_origin_call(
        project["id"], [("main", 100, 10), ("subagent", 40, 4), ("main", 60, 6), ("subagent", 20, 2)], reported=True
    )
    body = detail(client, project["id"], call)
    assert [step["origin"] for step in body["steps"]] == ["main", "subagent", "main", "subagent"]
    split = body["origin_split"]
    assert split["reported"] is True and split["partial"] is False
    assert split["unidentified"] is None
    assert split["main"]["steps"] == 2 and split["main"]["tokens"]["total"] == 176
    assert split["subagent"]["steps"] == 2 and split["subagent"]["tokens"]["total"] == 66


def test_detail_without_subagents_keeps_the_real_zero(client: TestClient, project: dict[str, Any]) -> None:
    call = add_origin_call(project["id"], [("main", 100, 10), ("main", 50, 5)], reported=True)
    split = detail(client, project["id"], call)["origin_split"]
    assert split["reported"] is True
    assert split["subagent"] == {
        "steps": 0,
        "tokens": {"input": 0, "output": 0, "cache_read": 0, "cache_write": 0, "total": 0},
    }
    assert split["main"]["steps"] == 2


def test_detail_of_an_unidentified_call_sums_every_step_in_one_bucket(
    client: TestClient, project: dict[str, Any]
) -> None:
    # One step of unknown origin makes the whole call unidentified, even for the steps that do carry an origin.
    call = add_origin_call(project["id"], [("main", 100, 10), (None, 40, 4), ("subagent", 20, 2)], reported=False)
    body = detail(client, project["id"], call)
    assert [step["origin"] for step in body["steps"]] == [None, None, None]
    split = body["origin_split"]
    assert split["reported"] is False
    assert split["main"] is None and split["subagent"] is None
    assert split["unidentified"]["steps"] == 3 and split["unidentified"]["tokens"]["total"] == 176


def test_detail_of_an_old_call_has_no_origin(client: TestClient, project: dict[str, Any]) -> None:
    call = add_call(project["id"], at=day(10), steps=2, with_steps=True)
    body = detail(client, project["id"], call)
    assert [step["origin"] for step in body["steps"]] == [None, None]
    assert body["origin_split"]["reported"] is False
    assert body["origin_split"]["unidentified"]["steps"] == 2


def test_detail_without_steps_has_no_origin_split(client: TestClient, project: dict[str, Any]) -> None:
    call = add_call(project["id"], at=day(10), tokens=250)
    assert detail(client, project["id"], call)["origin_split"] is None


def test_detail_flags_the_split_as_partial_from_the_step_cap(client: TestClient, project: dict[str, Any]) -> None:
    specs: list[StepSpec] = [("main", 1, 1)] * 499
    just_below = add_origin_call(project["id"], specs, reported=True)
    at_cap = add_origin_call(project["id"], [*specs, ("subagent", 1, 1)], reported=True)
    assert detail(client, project["id"], just_below)["origin_split"]["partial"] is False
    assert detail(client, project["id"], at_cap)["origin_split"]["partial"] is True


def test_detail_marks_only_the_steps_without_tokens_and_keeps_total_and_cost(
    client: TestClient, project: dict[str, Any]
) -> None:
    call = add_origin_call(project["id"], [("main", 100, 10), ("subagent", 0, 0), ("main", 0, 5)], reported=True)
    body = detail(client, project["id"], call)
    assert [step["tokens_reported"] for step in body["steps"]] == [True, False, True]
    assert body["tokens"]["total"] == 115
    assert body["cost_usd"] == 1.5
    assert body["origin_split"]["subagent"]["steps"] == 1


def test_detail_of_an_old_call_marks_the_steps_without_tokens_whatever_the_provider(
    client: TestClient, project: dict[str, Any]
) -> None:
    # An old call (no origin recorded) from a non-Claude provider: the zeroed step is "not reported", the other is not.
    call = add_origin_call(project["id"], [(None, 0, 0), (None, 100, 10)], reported=False, model="gpt-5.1")
    body = detail(client, project["id"], call)
    assert [step["model"] for step in body["steps"]] == ["gpt-5.1", "gpt-5.1"]
    assert [step["tokens_reported"] for step in body["steps"]] == [False, True]
    assert [step["origin"] for step in body["steps"]] == [None, None]
    assert body["tokens"]["total"] == 110
    assert body["cost_usd"] == 1.5
    split = body["origin_split"]
    assert split["reported"] is False
    assert split["unidentified"]["steps"] == 2 and split["unidentified"]["tokens"]["total"] == 110


def test_detail_without_steps_flags_it(client: TestClient, project: dict[str, Any]) -> None:
    call = add_call(project["id"], at=day(10), tokens=250)
    body = client.get(f"/api/v1/projects/{project['id']}/agent-calls/{call}").json()
    assert body["steps_reported"] is False
    assert body["steps"] == []
    assert body["tokens"]["total"] == 250


def test_detail_of_another_project_or_unknown_call_is_404(client: TestClient, project: dict[str, Any]) -> None:
    other = make_project(client, name="Beta", repo_url="https://github.com/acme/beta")
    call = add_call(other["id"], at=day(10))
    assert client.get(f"/api/v1/projects/{project['id']}/agent-calls/{call}").status_code == 404
    assert client.get(f"/api/v1/projects/{project['id']}/agent-calls/{uuid.uuid4()}").status_code == 404
    assert client.get(f"/api/v1/projects/{uuid.uuid4()}/agent-calls", params=PARAMS).status_code == 404


def test_any_signed_in_user_can_read(client: TestClient, login_as: Login, project: dict[str, Any]) -> None:
    call = add_call(project["id"], at=day(10))
    member, _ = login_as(role="member")
    assert ids(calls(member, project["id"])) == [call]
    assert member.get(f"/api/v1/projects/{project['id']}/agent-calls/{call}").status_code == 200


def test_filters_by_repository_or_project_level(client: TestClient, project: dict[str, Any]) -> None:
    repository = project["repositories"][0]["id"]
    card = add_call(project["id"], at=day(5), repository_id=repository)
    planning = add_call(project["id"], at=day(5), stage=("discover", "discover", "Discover"))

    page = calls(client, project["id"], repository_id=repository)
    assert ids(page) == [card]
    assert page["items"][0]["repository_id"] == repository
    assert ids(calls(client, project["id"], repository_id="none")) == [planning]
    assert sorted(ids(calls(client, project["id"]))) == sorted([card, planning])
    bad = client.get(f"/api/v1/projects/{project['id']}/agent-calls", params={**PARAMS, "repository_id": "x"})
    assert bad.status_code == 422
