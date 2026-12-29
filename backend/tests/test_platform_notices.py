"""Merge-conflict notice as a platform instruction (epic 04edd5a0, D8, RF-10)."""

import uuid
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import undefer

from app.models import Agent, AgentRun, AgentRunContext, CardHandoff, TaskCard
from tests.conftest import make_agent, make_project, receive_until, run_db, runner_online, set_column_pipelines
from tests.test_epic_execution import card_finished, executing_epic, job_dispatches, move

RESTRICTIVE = {
    "schema_version": 1,
    "read": {"card": True, "epic": False, "scope": False, "default_fields": [], "extras": []},
}


def _restrict(project_id: str) -> None:
    async def work(session: AsyncSession) -> None:
        for agent in await session.scalars(select(Agent).where(Agent.project_id == uuid.UUID(project_id))):
            agent.context_manifest = RESTRICTIVE

    run_db(work)


def _card_state(card_id: str) -> tuple[Any, int]:
    async def work(session: AsyncSession) -> tuple[Any, int]:
        card = await session.get(TaskCard, uuid.UUID(card_id))
        assert card is not None
        count = len(list(await session.scalars(select(CardHandoff.id).where(CardHandoff.card_id == card.id))))
        return card.platform_notices, count

    return run_db(work)


def _conflict(client: TestClient, runner: Any, card: dict[str, Any]) -> list[dict[str, Any]]:
    move(client, card, "production")
    [merge] = job_dispatches(runner)
    messages = card_finished(runner, merge, status="failed", error_code="merge_conflict", error="PR não mergeável")
    return [m for m in messages if m["type"] == "JOB_DISPATCH"]


def test_a_restrictive_manifest_still_receives_the_notice_and_no_handoff_is_created(client: TestClient) -> None:
    project = make_project(client)
    dev = make_agent(client, project["id"], name="Dev")
    reviewer = make_agent(client, project["id"], name="Reviewer", can_write=False)
    set_column_pipelines(
        client, project["id"], {"doing": ([{"agent_id": dev["id"]}], False), "review": ([{"agent_id": reviewer["id"]}], False)}
    )
    _restrict(project["id"])
    with runner_online(client, project) as runner:
        epic, branch = executing_epic(client, project, runner)
        card = next(c for c in epic["cards"] if c["type"] != "epic")
        [resolve] = _conflict(client, runner, card)
        # No step writes in the column: the first one gets the notice.
        assert resolve["column"] == "review" and resolve["context_text"] is None
        [notice] = resolve["platform_notices"]
        assert notice["kind"] == "merge_conflict" and f"`{branch}`" in notice["text"]
        notices, handoffs = _card_state(card["id"])
        assert notices == [notice] and handoffs == 0

        # The conflict is solved and the merge succeeds: the pending notice is cleared with the conflict.
        card_finished(runner, resolve)
        move(client, card, "production")
        [merge] = job_dispatches(runner)
        card_finished(runner, merge, pr_merged=True)
    assert _card_state(card["id"])[0] is None
    assert client.get(f"/api/v1/cards/{card['id']}").json()["merge_conflict_at"] is None


def test_only_the_steps_that_write_receive_the_notice(client: TestClient) -> None:
    project = make_project(client)
    dev = make_agent(client, project["id"], name="Dev")
    reader = make_agent(client, project["id"], name="Reader", can_write=False)
    writer = make_agent(client, project["id"], name="Writer", can_write=True)
    set_column_pipelines(
        client,
        project["id"],
        {"doing": ([{"agent_id": dev["id"]}], False), "review": ([{"agent_id": reader["id"]}, {"agent_id": writer["id"]}], False)},
    )
    _restrict(project["id"])
    with runner_online(client, project) as runner:
        epic, _ = executing_epic(client, project, runner)
        card = next(c for c in epic["cards"] if c["type"] != "epic")
        [resolve] = _conflict(client, runner, card)
        # The reader (step 0) gets nothing; the writer (step 1) gets it with its STEP_CONTEXT.
        assert resolve["platform_notices"] == []
        step = resolve["steps"][0]
        runner.send_json(
            {
                "type": "AGENT_RUN_FINISHED",
                "job_id": resolve["job_id"],
                "step_index": 0,
                "agent_run_id": step["agent_run_id"],
                "status": "success",
                "output": "ok",
            }
        )
        reply = receive_until(runner, "STEP_CONTEXT")
    assert reply["step_index"] == 1 and reply["context_text"] is None
    assert [n["kind"] for n in reply["platform_notices"]] == ["merge_conflict"]


def test_multiple_writers_interleaved_with_reader_and_not_recorded_in_run_contexts(client: TestClient) -> None:
    project = make_project(client)
    dev = make_agent(client, project["id"], name="Dev")
    writer_a = make_agent(client, project["id"], name="Writer A", can_write=True)
    reader = make_agent(client, project["id"], name="Reader", can_write=False)
    writer_b = make_agent(client, project["id"], name="Writer B", can_write=True)
    set_column_pipelines(
        client,
        project["id"],
        {
            "doing": ([{"agent_id": dev["id"]}], False),
            "review": (
                [{"agent_id": writer_a["id"]}, {"agent_id": reader["id"]}, {"agent_id": writer_b["id"]}],
                False,
            ),
        },
    )
    _restrict(project["id"])
    with runner_online(client, project) as runner:
        epic, _ = executing_epic(client, project, runner)
        card = next(c for c in epic["cards"] if c["type"] != "epic")
        [resolve] = _conflict(client, runner, card)
        # Step 0 (writer A) receives the notice on JOB_DISPATCH.
        assert [n["kind"] for n in resolve["platform_notices"]] == ["merge_conflict"]
        notice_text = resolve["platform_notices"][0]["text"]

        # Step 1 (reader) receives no notice.
        runner.send_json(
            {
                "type": "AGENT_RUN_FINISHED",
                "job_id": resolve["job_id"],
                "step_index": 0,
                "agent_run_id": resolve["steps"][0]["agent_run_id"],
                "status": "success",
                "output": "ok",
            }
        )
        step1 = receive_until(runner, "STEP_CONTEXT")
        assert step1["step_index"] == 1 and step1["platform_notices"] == []

        # Step 2 (writer B) receives the notice on STEP_CONTEXT.
        runner.send_json(
            {
                "type": "AGENT_RUN_FINISHED",
                "job_id": resolve["job_id"],
                "step_index": 1,
                "agent_run_id": resolve["steps"][1]["agent_run_id"],
                "status": "success",
                "output": "ok",
            }
        )
        step2 = receive_until(runner, "STEP_CONTEXT")
        assert step2["step_index"] == 2 and [n["kind"] for n in step2["platform_notices"]] == ["merge_conflict"]

    async def recorded_texts(session: AsyncSession) -> list[str | None]:
        rows = await session.scalars(
            select(AgentRunContext)
            .join(AgentRun, AgentRun.id == AgentRunContext.agent_run_id)
            .where(AgentRun.job_id == uuid.UUID(resolve["job_id"]))
            .options(undefer(AgentRunContext.text))
        )
        return [r.text for r in rows]

    texts = run_db(recorded_texts)
    assert all(notice_text not in (t or "") for t in texts)
