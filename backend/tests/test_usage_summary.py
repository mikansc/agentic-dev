"""GET /usage/summary and GET /usage/agents (feature 020, contracts/usage-api.md)."""

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import UsageRecord, UsageRecordModel
from tests.conftest import make_agent, make_epic, make_project, run_db

TZ = "America/Sao_Paulo"


def add_record(
    project_id: str,
    agent_id: str | None,
    *,
    at: datetime,
    name: str = "Implementer",
    version: int | None = 1,
    state: str = "complete",
    cost: str | None = "1.0",
    tokens: tuple[int, int, int, int] = (100, 200, 300, 400),
    status: str = "success",
    source: str = "card",
    models: list[tuple[str, str | None] | tuple[str, str | None, str]] | None = None,
    duration_ms: int | None = 1000,
    num_turns: int | None = 2,
    epic_id: str | None = None,
    repository_id: str | None = None,
) -> None:
    async def work(session: AsyncSession) -> None:
        record = UsageRecord(
            agent_run_id=uuid.uuid4(),
            project_id=uuid.UUID(project_id),
            epic_id=uuid.UUID(epic_id) if epic_id else None,
            repository_id=uuid.UUID(repository_id) if repository_id else None,
            source=source,
            agent_id=uuid.UUID(agent_id) if agent_id else None,
            agent_name=name,
            agent_version=version,
            run_status=status,
            occurred_at=at,
            state=state,
            input_tokens=tokens[0],
            output_tokens=tokens[1],
            cache_read_tokens=tokens[2],
            cache_write_tokens=tokens[3],
            cost_usd=Decimal(cost) if cost is not None and state == "complete" else None,
            duration_ms=duration_ms if state == "complete" else None,
            num_turns=num_turns if state == "complete" else None,
        )
        for model, model_cost, *line_source in models or []:
            record.models.append(UsageRecordModel(
                model=model, input_tokens=tokens[0], output_tokens=tokens[1], cache_read_tokens=0, cache_write_tokens=0,
                cost_usd=Decimal(model_cost) if model_cost else None,
                cost_source=line_source[0] if line_source else "cli",
            ))
        session.add(record)

    run_db(work)


def summary(client: TestClient, date_from: str = "2026-10-01", date_to: str = "2026-10-30", **params: Any) -> dict[str, Any]:
    response = client.get("/api/v1/usage/summary", params={"from": date_from, "to": date_to, "tz": TZ, **params})
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


NOON = datetime(2026, 10, 10, 15, 0, tzinfo=UTC)  # 12:00 in São Paulo


@pytest.fixture
def two_projects(client: TestClient) -> dict[str, Any]:
    a = make_project(client, name="Alpha", repo_url="https://github.com/acme/alpha")
    b = make_project(client, name="Beta", repo_url="https://github.com/acme/beta")
    impl = make_agent(client, a["id"], name="Implementer")
    rev = make_agent(client, b["id"], name="Reviewer")
    return {"a": a, "b": b, "impl": impl, "rev": rev}


# ---------- US1: totals ----------


def test_totals_count_complete_and_partial_and_average_only_known_costs(client: TestClient, two_projects: Any) -> None:
    a, impl = two_projects["a"], two_projects["impl"]
    add_record(a["id"], impl["id"], at=NOON, cost="1.5")
    add_record(a["id"], impl["id"], at=NOON, cost="0.5")
    add_record(a["id"], impl["id"], at=NOON, state="partial", cost=None, status="cancelled")
    add_record(a["id"], impl["id"], at=NOON, state="none", tokens=(0, 0, 0, 0), cost=None)
    totals = summary(client)["totals"]
    assert totals == {
        "cost_usd": 2.0,
        "tokens": {"input": 300, "output": 600, "cache_read": 900, "cache_write": 1200, "total": 3000},
        "runs": 3,
        "runs_with_cost": 2,
        "avg_cost_per_run": 1.0,
        "no_data_runs": 1,
        "mixed_cost_sources": False,
    }


def test_day_follows_the_browser_time_zone(client: TestClient, two_projects: Any) -> None:
    a, impl = two_projects["a"], two_projects["impl"]
    # 01:30 UTC on Oct 11 is still Oct 10 in São Paulo (UTC-3).
    add_record(a["id"], impl["id"], at=datetime(2026, 10, 11, 1, 30, tzinfo=UTC))
    assert summary(client, "2026-10-10", "2026-10-10")["totals"]["runs"] == 1
    assert summary(client, "2026-10-11", "2026-10-11")["totals"]["runs"] == 0


def test_filters_by_project_source_and_status(client: TestClient, two_projects: Any) -> None:
    a, b, impl, rev = (two_projects[k] for k in ("a", "b", "impl", "rev"))
    add_record(a["id"], impl["id"], at=NOON, cost="1")
    add_record(b["id"], rev["id"], at=NOON, cost="2", source="discover", status="failed")
    assert summary(client, project_id=a["id"])["totals"]["cost_usd"] == 1.0
    assert summary(client, source="discover")["totals"]["cost_usd"] == 2.0
    assert summary(client, status=["failed"])["totals"]["cost_usd"] == 2.0
    assert summary(client, status=["success", "failed"])["totals"]["cost_usd"] == 3.0


def test_data_since_ignores_filters_and_is_null_without_data(client: TestClient, two_projects: Any) -> None:
    assert summary(client)["data_since"] is None
    a, impl = two_projects["a"], two_projects["impl"]
    add_record(a["id"], impl["id"], at=datetime(2026, 1, 5, 12, tzinfo=UTC), state="none", cost=None)
    assert summary(client)["data_since"] is None
    add_record(a["id"], impl["id"], at=datetime(2026, 2, 5, 12, tzinfo=UTC))
    body = summary(client, project_id=two_projects["b"]["id"])
    assert body["data_since"].startswith("2026-02-05")
    assert body["totals"]["cost_usd"] is None and body["totals"]["runs"] == 0


@pytest.mark.parametrize(
    "params",
    [
        {"from": "2026-10-10", "to": "2026-10-01", "tz": TZ},
        {"from": "2024-01-01", "to": "2026-01-01", "tz": TZ},
        {"from": "2026-10-01", "to": "2026-10-02", "tz": "Mars/Olympus"},
        {"from": "2026-10-01", "to": "2026-10-02", "tz": TZ, "agent": "nope"},
        {"from": "2026-10-01", "to": "2026-10-02", "tz": TZ, "epic_id": "nope"},
    ],
)
def test_invalid_queries_are_refused(client: TestClient, params: dict[str, str]) -> None:
    assert client.get("/api/v1/usage/summary", params=params).status_code == 422


def test_requires_authentication(anonymous_client: TestClient) -> None:
    response = anonymous_client.get("/api/v1/usage/summary", params={"from": "2026-10-01", "to": "2026-10-02", "tz": TZ})
    assert response.status_code == 401


# ---------- US2: series, agents, models ----------


def test_series_keeps_the_top_five_agents_and_groups_the_rest(client: TestClient, two_projects: Any) -> None:
    a = two_projects["a"]
    agents = [make_agent(client, a["id"], name=f"Agent {i}") for i in range(6)]
    for i, agent in enumerate(agents):
        add_record(a["id"], agent["id"], at=NOON, name=f"Agent {i}", cost=str(i + 1))
    series = summary(client, "2026-10-09", "2026-10-11")["series"]
    keys = [agent["id"] for agent in reversed(agents[1:])]
    assert series["series_keys"] == [*keys, "others"]
    assert [b["start"] for b in series["buckets"]] == ["2026-10-09", "2026-10-10", "2026-10-11"]
    assert series["buckets"][0]["cost_usd"] == {} and series["buckets"][2]["tokens"] == {}
    day = series["buckets"][1]
    assert day["cost_usd"][agents[5]["id"]] == 6.0 and day["cost_usd"]["others"] == 1.0
    assert day["tokens"]["others"] == 1000


@pytest.mark.parametrize(
    ("days", "granularity"), [(90, "day"), (91, "week"), (366, "week"), (367, "month")]
)
def test_granularity_follows_the_range_length(client: TestClient, days: int, granularity: str) -> None:
    start = datetime(2025, 1, 1)
    end = (start + timedelta(days=days - 1)).date().isoformat()
    body = summary(client, "2025-01-01", end)
    assert body["range"]["granularity"] == granularity
    first = body["series"]["buckets"][0]["start"]
    if granularity == "week":
        assert first == "2024-12-30"  # weeks start on Monday
    if granularity == "month":
        assert first == "2025-01-01" and body["series"]["buckets"][1]["start"] == "2025-02-01"


def test_agents_are_ranked_with_versions_and_project(client: TestClient, two_projects: Any) -> None:
    a, b, impl, rev = (two_projects[k] for k in ("a", "b", "impl", "rev"))
    add_record(a["id"], impl["id"], at=NOON, version=1, cost="3")
    add_record(a["id"], impl["id"], at=NOON, version=2, cost="1")
    add_record(a["id"], impl["id"], at=NOON, version=2, state="none", cost=None, tokens=(0, 0, 0, 0))
    add_record(b["id"], rev["id"], at=NOON, name="Reviewer", cost="0.5", duration_ms=3000, num_turns=5)
    rows = summary(client)["agents"]
    assert [(r["name"], r["project_name"], r["deleted"]) for r in rows] == [
        ("Implementer", "Alpha", False), ("Reviewer", "Beta", False),
    ]
    impl_row = rows[0]
    assert (impl_row["key"], impl_row["cost_usd"], impl_row["runs"], impl_row["no_data_runs"]) == (impl["id"], 4.0, 2, 1)
    assert (impl_row["avg_cost_per_run"], impl_row["avg_duration_ms"], impl_row["avg_num_turns"]) == (2.0, 1000, 2.0)
    assert impl_row["versions"] == [
        {"version": 2, "runs": 1, "avg_cost_per_run": 1.0},
        {"version": 1, "runs": 1, "avg_cost_per_run": 3.0},
    ]
    assert rows[1]["avg_duration_ms"] == 3000


def test_same_name_in_two_projects_are_two_rows(client: TestClient, two_projects: Any) -> None:
    a, b, impl = two_projects["a"], two_projects["b"], two_projects["impl"]
    other = make_agent(client, b["id"], name="Implementer")
    add_record(a["id"], impl["id"], at=NOON)
    add_record(b["id"], other["id"], at=NOON)
    assert sorted(r["project_name"] for r in summary(client)["agents"]) == ["Alpha", "Beta"]


def test_deleted_agents_keep_their_snapshot_name(client: TestClient, two_projects: Any) -> None:
    a = two_projects["a"]
    add_record(a["id"], None, at=NOON, name="Old bot", cost="2")
    [row] = summary(client)["agents"]
    key = f"deleted:{a['id']}:Old bot"
    assert (row["key"], row["agent_id"], row["name"], row["deleted"]) == (key, None, "Old bot", True)
    assert summary(client, agent=key)["totals"]["cost_usd"] == 2.0
    assert client.get("/api/v1/usage/agents").json() == [
        {"key": key, "name": "Old bot", "project_id": a["id"], "project_name": "Alpha", "is_global": False, "deleted": True}
    ]


def test_agent_filter(client: TestClient, two_projects: Any) -> None:
    a, b, impl, rev = (two_projects[k] for k in ("a", "b", "impl", "rev"))
    add_record(a["id"], impl["id"], at=NOON, cost="1")
    add_record(b["id"], rev["id"], at=NOON, cost="5")
    assert summary(client, agent=rev["id"])["totals"]["cost_usd"] == 5.0


def test_models_sum_each_models_share(client: TestClient, two_projects: Any) -> None:
    a, impl = two_projects["a"], two_projects["impl"]
    add_record(a["id"], impl["id"], at=NOON, cost="1", models=[("opus", "0.8"), ("haiku", "0.2")])
    add_record(a["id"], impl["id"], at=NOON, cost="1", models=[("opus", "1.0")])
    models = summary(client)["models"]
    assert [(m["model"], m["cost_usd"], m["tokens"]["input"]) for m in models] == [("opus", 1.8, 200), ("haiku", 0.2, 100)]


def test_agent_options_by_project(client: TestClient, two_projects: Any) -> None:
    a, b, impl, rev = (two_projects[k] for k in ("a", "b", "impl", "rev"))
    add_record(a["id"], impl["id"], at=NOON)
    add_record(b["id"], rev["id"], at=NOON, name="Reviewer")
    everything = client.get("/api/v1/usage/agents").json()
    assert [(o["project_name"], o["name"]) for o in everything] == [("Alpha", "Implementer"), ("Beta", "Reviewer")]
    only_b = client.get("/api/v1/usage/agents", params={"project_id": b["id"]}).json()
    assert [o["key"] for o in only_b] == [rev["id"]]


# ---------- epic filter ----------


def test_epic_filter_by_id_and_none_covers_totals_series_agents_and_models(client: TestClient, two_projects: Any) -> None:
    a, impl = two_projects["a"], two_projects["impl"]
    epic = make_epic(client, a["id"])
    add_record(a["id"], impl["id"], at=NOON, cost="1", epic_id=epic["id"], models=[("opus", "1")])
    add_record(a["id"], impl["id"], at=NOON, cost="4", name="Other", models=[("sonnet", "4")])
    scoped = summary(client, project_id=a["id"], epic_id=epic["id"])
    assert scoped["totals"]["cost_usd"] == 1.0 and scoped["totals"]["runs"] == 1
    assert [m["model"] for m in scoped["models"]] == ["opus"]
    assert [row["cost_usd"] for row in scoped["agents"]] == [1.0]
    assert sum(sum(b["cost_usd"].values()) for b in scoped["series"]["buckets"]) == 1.0
    without = summary(client, project_id=a["id"], epic_id="none")
    assert without["totals"]["cost_usd"] == 4.0 and without["totals"]["runs"] == 1
    assert [m["model"] for m in without["models"]] == ["sonnet"]
    assert summary(client, project_id=a["id"], epic_id=str(uuid.uuid4()))["totals"]["runs"] == 0


def test_epic_filter_combines_with_the_other_filters(client: TestClient, two_projects: Any) -> None:
    a, impl = two_projects["a"], two_projects["impl"]
    epic = make_epic(client, a["id"])
    add_record(a["id"], impl["id"], at=NOON, cost="1", epic_id=epic["id"])
    add_record(a["id"], impl["id"], at=NOON, cost="2", epic_id=epic["id"], status="failed", source="epic")
    add_record(a["id"], impl["id"], at=NOON, cost="4", status="failed", source="epic")
    add_record(a["id"], impl["id"], at=datetime(2026, 9, 1, 12, tzinfo=UTC), cost="8", epic_id=epic["id"])
    epic_id = epic["id"]
    assert summary(client, epic_id=epic_id)["totals"]["cost_usd"] == 3.0
    assert summary(client, epic_id=epic_id, status=["failed"], source="epic")["totals"]["cost_usd"] == 2.0
    assert summary(client, epic_id=epic_id, agent=impl["id"], project_id=a["id"])["totals"]["cost_usd"] == 3.0
    assert summary(client, epic_id="none", status=["failed"])["totals"]["cost_usd"] == 4.0
    assert summary(client, "2026-09-01", "2026-09-30", epic_id=epic_id)["totals"]["cost_usd"] == 8.0


# ---------- cost source (D8) ----------


def test_models_report_cost_source_and_flag_mixed_totals(client: TestClient, two_projects: Any) -> None:
    a, impl = two_projects["a"], two_projects["impl"]
    add_record(a["id"], impl["id"], at=NOON, cost="3", models=[("opus", "1"), ("glm", "2", "calculated")])
    mixed = summary(client)
    assert mixed["totals"]["mixed_cost_sources"] is True
    by_model = {m["model"]: m["cost_source"] for m in mixed["models"]}
    assert by_model == {"opus": "cli", "glm": "calculated"}
    assert mixed["totals"]["cost_usd"] == 3.0


def test_model_with_both_sources_is_mixed_and_costless_line_has_no_source(client: TestClient, two_projects: Any) -> None:
    a, impl = two_projects["a"], two_projects["impl"]
    add_record(a["id"], impl["id"], at=NOON, cost="1", models=[("glm", "1")])
    add_record(a["id"], impl["id"], at=NOON, cost="2", models=[("glm", "2", "calculated"), ("free", None)])
    body = summary(client)
    by_model = {m["model"]: m["cost_source"] for m in body["models"]}
    assert by_model == {"glm": "mixed", "free": None}
    assert body["totals"]["cost_usd"] == 3.0


def test_totals_are_not_mixed_with_a_single_source(client: TestClient, two_projects: Any) -> None:
    a, impl = two_projects["a"], two_projects["impl"]
    add_record(a["id"], impl["id"], at=NOON, cost="1", models=[("opus", "1")])
    assert summary(client)["totals"]["mixed_cost_sources"] is False
    assert summary(client, "2026-01-01", "2026-01-02")["totals"]["mixed_cost_sources"] is False


# ---------- global agents (D7) ----------


def test_global_agent_is_consolidated_across_projects_and_scoped_when_filtered(
    client: TestClient, two_projects: Any
) -> None:
    a, b, impl = two_projects["a"], two_projects["b"], two_projects["impl"]
    created = client.post(
        f"/api/v1/projects/{a['id']}/agents",
        json={"name": "Shared Reviewer", "prompt": "Review everything", "is_global": True},
    )
    assert created.status_code == 201, created.text
    global_agent = created.json()

    add_record(a["id"], global_agent["id"], at=NOON, name="Shared Reviewer", version=1, cost="1.5", tokens=(10, 20, 30, 40))
    add_record(b["id"], global_agent["id"], at=NOON, name="Shared Reviewer", version=2, cost="2.5", tokens=(50, 60, 70, 80))
    add_record(a["id"], impl["id"], at=NOON, cost="0.5")

    # 1. Multi-project view consolidates the global agent into a single row with null project fields.
    consolidated = summary(client)
    by_key = {row["key"]: row for row in consolidated["agents"]}
    global_row = by_key[global_agent["id"]]
    assert global_row["name"] == "Shared Reviewer"
    assert global_row["is_global"] is True
    assert global_row["project_id"] is None
    assert global_row["project_name"] is None
    assert global_row["deleted"] is False
    assert global_row["runs"] == 2
    assert global_row["cost_usd"] == 4.0
    assert global_row["tokens"]["total"] == 360
    assert [v["version"] for v in global_row["versions"]] == [2, 1]
    noon_bucket = next(b for b in consolidated["series"]["buckets"] if b["start"] == "2026-10-10")
    assert noon_bucket["cost_usd"][global_agent["id"]] == 4.0

    local_row = by_key[impl["id"]]
    assert local_row["is_global"] is False
    assert local_row["project_id"] == a["id"]
    assert local_row["project_name"] == "Alpha"

    # 2. `/api/v1/usage/agents` without project filter puts global agents with project_id/project_name None.
    all_options = client.get("/api/v1/usage/agents").json()
    opt_by_key = {o["key"]: o for o in all_options}
    assert opt_by_key[global_agent["id"]] == {
        "key": global_agent["id"],
        "name": "Shared Reviewer",
        "project_id": None,
        "project_name": None,
        "is_global": True,
        "deleted": False,
    }
    assert opt_by_key[impl["id"]]["is_global"] is False
    assert all_options[0]["key"] == global_agent["id"]

    # 3. Filtering by `?agent=<global_id>` returns combined totals; combining with `project_id` scopes to that project.
    by_agent_all = summary(client, agent=global_agent["id"])
    assert (by_agent_all["totals"]["runs"], by_agent_all["totals"]["cost_usd"]) == (2, 4.0)

    scoped_b = summary(client, project_id=b["id"])
    assert len(scoped_b["agents"]) == 1
    scoped_row = scoped_b["agents"][0]
    assert scoped_row["key"] == global_agent["id"]
    assert scoped_row["is_global"] is True
    assert scoped_row["project_id"] == b["id"]
    assert scoped_row["project_name"] == "Beta"
    assert scoped_row["runs"] == 1
    assert scoped_row["cost_usd"] == 2.5

    scoped_b_options = client.get("/api/v1/usage/agents", params={"project_id": b["id"]}).json()
    assert scoped_b_options == [
        {
            "key": global_agent["id"],
            "name": "Shared Reviewer",
            "project_id": b["id"],
            "project_name": "Beta",
            "is_global": True,
            "deleted": False,
        }
    ]


def test_deleted_global_agent_keeps_per_project_deleted_key(client: TestClient, two_projects: Any) -> None:
    a, b = two_projects["a"], two_projects["b"]
    add_record(a["id"], None, at=NOON, name="Ephemeral Global", cost="1.0")
    add_record(b["id"], None, at=NOON, name="Ephemeral Global", cost="2.0")

    rows = summary(client)["agents"]
    assert sorted((r["key"], r["project_name"], r["is_global"], r["deleted"]) for r in rows) == sorted([
        (f"deleted:{a['id']}:Ephemeral Global", "Alpha", False, True),
        (f"deleted:{b['id']}:Ephemeral Global", "Beta", False, True),
    ])


# ---------- per repository (epic 1e9a218d, D18) ----------


def test_repository_breakdown_and_filter_keep_the_consolidated_totals(client: TestClient) -> None:
    project = make_project(
        client,
        name="Multi",
        repositories=[
            {"repo_url": "https://github.com/acme/api", "alias": "api"},
            {"repo_url": "https://github.com/acme/web"},
        ],
    )
    api, web = (repo["id"] for repo in project["repositories"])
    agent = make_agent(client, project["id"])
    add_record(project["id"], agent["id"], at=NOON, cost="1.0", repository_id=web)
    add_record(project["id"], agent["id"], at=NOON, cost="2.0", repository_id=api)
    add_record(project["id"], agent["id"], at=NOON, cost="0.5", source="discover")
    add_record(project["id"], agent["id"], at=NOON, state="none", cost=None, tokens=(0, 0, 0, 0), repository_id=api)

    body = summary(client, project_id=project["id"])
    assert body["totals"]["cost_usd"] == 3.5
    assert [
        (r["repository_id"], r["label"], r["project_name"], r["cost_usd"], r["runs"], r["no_data_runs"])
        for r in body["by_repository"]
    ] == [
        (api, "api", "Multi", 2.0, 1, 1),
        (web, "acme/web", "Multi", 1.0, 1, 0),
        (None, None, None, 0.5, 1, 0),
    ]

    only_api = summary(client, project_id=project["id"], repository_id=api)
    assert (only_api["totals"]["cost_usd"], only_api["totals"]["no_data_runs"]) == (2.0, 1)
    assert [r["repository_id"] for r in only_api["by_repository"]] == [api]
    planning = summary(client, project_id=project["id"], repository_id="none")
    assert planning["totals"]["cost_usd"] == 0.5
    assert [a["cost_usd"] for a in planning["agents"]] == [0.5]


def test_repository_row_flags_an_unlinked_link_and_keeps_its_usage(client: TestClient) -> None:
    project = make_project(
        client,
        repositories=[{"repo_url": "https://github.com/acme/api"}, {"repo_url": "https://github.com/acme/web"}],
    )
    web = project["repositories"][1]["id"]
    agent = make_agent(client, project["id"])
    add_record(project["id"], agent["id"], at=NOON, cost="1.0", repository_id=web)
    response = client.delete(f"/api/v1/projects/{project['id']}/repositories/{web}")
    assert response.status_code in (200, 204), response.text

    [row] = summary(client, project_id=project["id"])["by_repository"]
    assert (row["repository_id"], row["unlinked"], row["cost_usd"]) == (web, True, 1.0)


def test_invalid_repository_filter_is_refused(client: TestClient) -> None:
    response = client.get(
        "/api/v1/usage/summary",
        params={"from": "2026-10-01", "to": "2026-10-30", "tz": TZ, "repository_id": "api"},
    )
    assert response.status_code == 422
    assert response.json()["errors"][0]["loc"] == ["query", "repository_id"]
