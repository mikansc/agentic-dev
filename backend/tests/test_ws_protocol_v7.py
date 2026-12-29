"""Protocol v7 and later: epic jobs replace phase jobs (feature 029); job worktrees and the per-project slot limit
(feature 028). See contracts/runner-protocol.md of both features."""

import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.models.enums import JobKind
from app.schemas.slot_queue import SlotQueueItem
from app.schemas.ws_messages import (
    RUNNER_PROTOCOL_VERSION,
    EpicAdrFile,
    EpicDispatch,
    EpicFinished,
    JobDispatch,
    JobFinished,
    RunnerConfig,
    RunPromptParts,
    RunStep,
    SlotQueueEvent,
    WorktreeRelease,
    WorktreeSync,
    runner_message_adapter,
)
from app.services.connection_manager import ActiveJob, ConnectionManager, RunnerConnection
from tests.conftest import (
    add_card_run,
    chain_card,
    make_chain,
    make_epic,
    make_epic_cards,
    make_idea,
    make_project,
    machine_token,
    register_runner,
    sync_runner,
)


class _NullSocket:
    async def send_json(self, data: Any) -> None:
        pass

    async def close(self, code: int = 1000, reason: str | None = None) -> None:
        pass


def _conn(project_id: uuid.UUID, name: str, *kinds: JobKind, owner: uuid.UUID | None = None) -> RunnerConnection:
    conn = RunnerConnection(
        socket=_NullSocket(),
        runner_id=uuid.uuid4(),
        owner_id=owner or uuid.uuid4(),
        token_id=uuid.uuid4(),
        name=name,
        projects=frozenset({project_id}),
    )
    for kind in kinds:
        conn.active_jobs[uuid.uuid4()] = ActiveJob(kind, uuid.uuid4() if kind == JobKind.CARD else None)
    return conn


async def _manager(*conns: RunnerConnection) -> ConnectionManager:
    manager = ConnectionManager()
    for conn in conns:
        await manager.add_runner(conn)
    return manager


def test_protocol_is_9() -> None:
    assert RUNNER_PROTOCOL_VERSION >= 9


def test_v6_runner_is_refused(client: TestClient) -> None:
    project = make_project(client)
    with client.websocket_connect("/ws/runners") as ws:
        ws.send_json(
            {"type": "RUNNER_REGISTER", "token": project["runner_token"], "runner_name": "old", "protocol_version": 6}
        )
        error = ws.receive_json()
        assert error["type"] == "ERROR" and error["detail"].startswith("Runner desatualizado")
        with pytest.raises(WebSocketDisconnect) as closed:
            ws.receive_json()
        assert closed.value.code == 4426
    assert "runner_online" not in client.get(f"/api/v1/projects/{project['id']}").json()


def test_runner_receives_the_machine_max_parallel(client: TestClient) -> None:
    project = make_project(client)
    with client.websocket_connect("/ws/runners") as ws:
        reply = register_runner(ws, project["runner_token"])
    assert "project_id" not in reply
    assert reply["max_parallel"] == 2


def test_dispatch_messages_shape() -> None:
    job = JobDispatch(
        project_id=uuid.uuid4(),
        repo_url="https://github.com/acme/demo",
        task_id=uuid.uuid4(),
        job_id=uuid.uuid4(),
        column="doing",
        branch_name="b",
        base_branch="main",
        title="T",
        description="",
        steps=[],
    ).model_dump(mode="json")
    assert (job["setup_command"], job["epic_id"]) == (None, None)
    epic = EpicDispatch(
        project_id=uuid.uuid4(),
        repo_url="https://github.com/acme/demo",
        epic_id=uuid.uuid4(),
        job_id=uuid.uuid4(),
        action="prepare",
        base_branch="main",
        feature_branch="epic/1a2b3c4d-auth",
        adrs=[EpicAdrFile(path="docs/adr/1a2b3c4d-D1-sessions.md", content="# ADR")],
    ).model_dump(mode="json")
    assert epic["type"] == "EPIC_DISPATCH"
    assert (epic["action"], epic["feature_branch"], epic["adrs"][0]["path"]) == (
        "prepare",
        "epic/1a2b3c4d-auth",
        "docs/adr/1a2b3c4d-D1-sessions.md",
    )
    assert (epic["steps"], epic["context"], epic["pr"]) == ([], {}, None)
    with pytest.raises(ValueError):
        EpicDispatch(
            project_id=uuid.uuid4(),
            repo_url="https://github.com/acme/demo",
            epic_id=uuid.uuid4(),
            job_id=uuid.uuid4(),
            action="deploy",
            base_branch="main",
            feature_branch="b",
        )


def test_runner_messages_of_v7() -> None:
    job_id, epic_id, task_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    finished = runner_message_adapter.validate_python(
        {"type": "EPIC_FINISHED", "epic_id": str(epic_id), "job_id": str(job_id), "action": "prepare",
         "status": "success", "pr_state": "open"}
    )
    assert isinstance(finished, EpicFinished) and finished.pr_state == "open"
    for removed_action in ("finalize_pr", "check_pr"):
        with pytest.raises(ValueError):
            runner_message_adapter.validate_python(
                {"type": "EPIC_FINISHED", "epic_id": str(epic_id), "job_id": str(job_id),
                 "action": removed_action, "status": "success"}
            )
    conflict = runner_message_adapter.validate_python(
        {"type": "JOB_FINISHED", "task_id": str(task_id), "job_id": str(job_id), "status": "failed",
         "error_code": "merge_conflict", "pr_url": "https://github.com/acme/demo/pull/7"}
    )
    assert isinstance(conflict, JobFinished) and conflict.error_code == "merge_conflict"
    log = runner_message_adapter.validate_python({"type": "LOG_STREAM", "epic_id": str(epic_id), "chunk": "x"})
    assert log.epic_id == epic_id  # type: ignore[union-attr]
    with pytest.raises(ValueError):
        runner_message_adapter.validate_python(
            {"type": "STAGE_FINISHED", "job_id": str(job_id), "delivery_id": str(epic_id), "phase": "discovery",
             "status": "success"}
        )


def test_job_dispatch_of_an_epic_card_carries_the_epic(client: TestClient) -> None:
    project = make_project(client)
    make_chain(client, project["id"], ("Dev",))
    epic = make_epic(client, project["id"])
    [card] = make_epic_cards(client, project["id"], epic["id"], ["Login"])
    with client.websocket_connect("/ws/runners") as ws:
        register_runner(ws, project["runner_token"])
        assert client.post(f"/api/v1/cards/{card['id']}/move", json={"column": "doing"}).status_code == 200
        [dispatch] = [m for m in sync_runner(ws) if m["type"] == "JOB_DISPATCH"]
    assert dispatch["epic_id"] == epic["id"]
    # Cards keep starting from the project's branch until the epic has a feature branch (US5).
    assert dispatch["base_branch"] == "main"


def test_new_cloud_messages_shape() -> None:
    pid, cid, did = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    assert RunnerConfig(max_parallel=3).model_dump(mode="json") == {"type": "RUNNER_CONFIG", "max_parallel": 3}
    assert WorktreeSync(project_id=pid, cards=[cid], epics=[did]).model_dump(mode="json") == {
        "type": "WORKTREE_SYNC",
        "project_id": str(pid),
        "repository_id": None,
        "cards": [str(cid)],
        "epics": [str(did)],
    }
    assert WorktreeRelease(project_id=pid, kind="epic", id=did).model_dump(mode="json")["kind"] == "epic"
    assert WorktreeRelease(project_id=pid, kind="card", id=cid).model_dump(mode="json") == {
        "type": "WORKTREE_RELEASE",
        "project_id": str(pid),
        "repository_id": None,
        "kind": "card",
        "id": str(cid),
    }
    event = SlotQueueEvent(
        project_id=pid, items=[SlotQueueItem(kind="epic", epic_id=did, position=1)]
    ).model_dump(mode="json")
    assert event["type"] == "SLOT_QUEUE"
    assert event["items"][0]["kind"] == "epic" and event["items"][0]["position"] == 1


def test_slot_jobs_ignore_discover() -> None:
    conn = _conn(uuid.uuid4(), "a", JobKind.CARD, JobKind.EPIC, JobKind.DISCOVER, JobKind.DISCOVER)
    assert conn.slot_jobs == 2
    assert len(conn.active_jobs) == 4


async def test_has_runner() -> None:
    pid = uuid.uuid4()
    manager = await _manager(_conn(pid, "a"))
    assert manager.has_runner(pid) is True
    assert manager.has_runner(uuid.uuid4()) is False


async def test_pick_runner_without_slots_counts_every_job() -> None:
    pid, owner = uuid.uuid4(), uuid.uuid4()
    busy = _conn(pid, "busy", JobKind.DISCOVER, JobKind.DISCOVER, owner=owner)
    idle = _conn(pid, "idle", JobKind.CARD, owner=owner)
    manager = await _manager(busy, idle)
    assert manager.pick_runner(owner, pid, slots=False) is idle
    # Another user's machines never take this user's jobs (D1).
    assert manager.pick_runner(uuid.uuid4(), pid, slots=False) is None


async def test_pick_runner_with_free_slot_uses_slot_jobs() -> None:
    pid, owner = uuid.uuid4(), uuid.uuid4()
    # Discover turns do not take a slot: "chatty" has 0 slot jobs despite 3 jobs in flight.
    chatty = _conn(pid, "chatty", JobKind.DISCOVER, JobKind.DISCOVER, JobKind.DISCOVER, owner=owner)
    working = _conn(pid, "working", JobKind.CARD, owner=owner)
    for conn in (chatty, working):
        conn.max_parallel = 2
    manager = await _manager(chatty, working)
    assert manager.pick_runner(owner, pid) is chatty
    chatty.active_jobs[uuid.uuid4()] = ActiveJob(JobKind.EPIC)
    chatty.active_jobs[uuid.uuid4()] = ActiveJob(JobKind.CARD, uuid.uuid4())
    # chatty is full (2 slot jobs); working still has a free slot.
    assert manager.pick_runner(owner, pid) is working
    working.active_jobs[uuid.uuid4()] = ActiveJob(JobKind.EPIC)
    assert manager.pick_runner(owner, pid) is None
    # Without a limit (discover) a runner is always returned.
    assert manager.pick_runner(owner, pid, slots=False) is not None
    assert manager.pick_runner(uuid.uuid4(), pid) is None


def _move_to_doing(client: TestClient, project_id: str) -> dict[str, Any]:
    card = client.post(f"/api/v1/projects/{project_id}/cards", json={"title": "Fix login"})
    assert card.status_code == 201, card.text
    moved = client.post(f"/api/v1/cards/{card.json()['id']}/move", json={"column": "doing"})
    assert moved.status_code == 200, moved.text
    result: dict[str, Any] = moved.json()
    return result


def test_card_jobs_go_to_the_least_busy_runner_up_to_the_limit(client: TestClient) -> None:
    """Two runners, max_parallel = 2: four card jobs spread over both, the fifth waits; a discover
    turn still runs with every slot busy (US2, SC-005)."""
    project = make_project(client)
    make_chain(client, project["id"], ("Dev",))
    with (
        client.websocket_connect("/ws/runners") as first,
        client.websocket_connect("/ws/runners") as second,
    ):
        register_runner(first, project["runner_token"], "a")
        register_runner(second, machine_token(client, project, "b"), "b")
        receivers: list[str] = []
        for _ in range(4):
            card = _move_to_doing(client, project["id"])
            got = {
                name: [m for m in sync_runner(ws) if m["type"] == "JOB_DISPATCH"]
                for name, ws in (("a", first), ("b", second))
            }
            [(name, dispatches)] = [(n, d) for n, d in got.items() if d]
            assert [d["task_id"] for d in dispatches] == [card["id"]]
            receivers.append(name)
        assert receivers == ["a", "b", "a", "b"]

        fifth = _move_to_doing(client, project["id"])
        assert sync_runner(first) == [] and sync_runner(second) == []
        assert client.get(f"/api/v1/cards/{fifth['id']}").json()["status"] == "waiting_slot"

        idea = make_idea(client, project["id"])
        discover = [m for ws in (first, second) for m in sync_runner(ws) if m["type"] == "DISCOVER_DISPATCH"]
    assert [d["turn_id"] for d in discover] == [idea["active_turn"]["id"]]


# ---------- US4: setup command in every dispatch (T065) ----------

SETUP = "uv sync && npm ci"


def test_job_dispatch_carries_the_setup_command(client: TestClient) -> None:
    project = make_project(client)
    make_chain(client, project["id"], ("Dev",))
    link_id = project["repositories"][0]["id"]
    assert client.patch(
        f"/api/v1/projects/{project['id']}/repositories/{link_id}", json={"worktree_setup_command": SETUP}
    ).status_code == 200
    with client.websocket_connect("/ws/runners") as ws:
        register_runner(ws, project["runner_token"])
        _move_to_doing(client, project["id"])
        [dispatch] = [m for m in sync_runner(ws) if m["type"] == "JOB_DISPATCH"]
    assert dispatch["setup_command"] == SETUP


def test_resumed_restart_carries_the_setup_command(client: TestClient) -> None:
    project = make_project(client)
    agents = make_chain(client, project["id"], ("Planner", "Coder"))
    link_id = project["repositories"][0]["id"]
    assert client.patch(
        f"/api/v1/projects/{project['id']}/repositories/{link_id}", json={"worktree_setup_command": SETUP}
    ).status_code == 200
    card = chain_card(client, project["id"], "failed")
    job = add_card_run(card, 0, agents[0]["id"], "success", output="the plan")
    add_card_run(card, 1, agents[1]["id"], "failed", job_id=job)
    # No runner online: the restart is queued and resumes when one connects.
    restarted = client.post(f"/api/v1/cards/{card['id']}/steps/1/restart", json={"agent_id": agents[1]["id"]})
    assert restarted.status_code == 200, restarted.text
    assert restarted.json()["status"] == "queued"
    with client.websocket_connect("/ws/runners") as ws:
        register_runner(ws, project["runner_token"])
        [dispatch] = [m for m in sync_runner(ws) if m["type"] == "JOB_DISPATCH"]
    assert [s["step_index"] for s in dispatch["steps"]] == [1]
    assert dispatch["setup_command"] == SETUP


# ---------- usage.steps: additive in v7 (ADR D3) ----------


def _finished(usage: dict[str, Any]) -> Any:
    return runner_message_adapter.validate_python(
        {"type": "AGENT_RUN_FINISHED", "job_id": str(uuid.uuid4()), "step_index": 0, "status": "success", "usage": usage}
    )


def test_usage_without_steps_is_still_valid() -> None:
    # Additive (ADR D3 of feature 020): the steps never required a protocol bump; v8 is about sessions (D5).
    usage = _finished({"state": "complete", "input_tokens": 3}).usage
    assert usage is not None
    assert (usage.steps, usage.output_chars, usage.output_kind, usage.tool_signature, usage.truncated) == (
        None, None, None, None, False,
    )


def test_usage_with_steps_is_parsed_and_unknown_fields_are_ignored() -> None:
    usage = _finished(
        {
            "state": "partial",
            "output_kind": "markdown",
            "output_chars": 120,
            "tool_signature": ["Bash", "Read"],
            "future_field": 1,
            "steps": [
                {
                    "position": 1, "model": "claude-opus-5-5", "input_tokens": 5, "text_chars": 40, "extra": True,
                    "tools": [{"name": "Bash", "target": "git commit"}, {"name": "Skill"}],
                }
            ],
        }
    ).usage
    assert usage is not None and usage.steps is not None
    assert usage.output_kind == "markdown" and usage.tool_signature == ["Bash", "Read"]
    assert (usage.steps[0].position, usage.steps[0].input_tokens, usage.steps[0].text_chars) == (1, 5, 40)
    assert [(t.name, t.target) for t in usage.steps[0].tools] == [("Bash", "git commit"), ("Skill", None)]


def test_unknown_output_kind_is_dropped_instead_of_failing_the_message() -> None:
    usage = _finished({"state": "complete", "output_kind": "yaml"}).usage
    assert usage is not None and usage.output_kind is None


def _step_origins(*origins: Any) -> list[str | None]:
    usage = _finished(
        {"state": "complete", "steps": [{"model": "claude-opus-5-5", **({} if o is _ABSENT else {"origin": o})} for o in origins]}
    ).usage
    assert usage is not None and usage.steps is not None
    return [step.origin for step in usage.steps]


_ABSENT = object()


def test_step_origin_is_kept_when_known_and_absent_means_unknown() -> None:
    assert _step_origins("main", "subagent", None, _ABSENT) == ["main", "subagent", None, None]


@pytest.mark.parametrize("value", ["Main", "", "agent", 3, True, ["main"], {"a": 1}])
def test_an_invalid_step_origin_becomes_unknown_without_rejecting_the_message(value: Any) -> None:
    assert _step_origins(value, "subagent") == [None, "subagent"]


def test_a_step_with_origin_is_accepted_by_the_schema_of_an_instance_without_it() -> None:
    """New runner, old instance: the previous `RunStep` (no `origin`) ignores the key, as every additive field."""
    from pydantic import ConfigDict, create_model

    previous = create_model(
        "PreviousRunStep",
        __config__=ConfigDict(extra="ignore"),
        **{name: (field.annotation, field) for name, field in RunStep.model_fields.items() if name != "origin"},
    )
    step = previous.model_validate({"model": "claude-opus-5-5", "input_tokens": 3, "origin": "subagent"})
    assert (step.input_tokens, hasattr(step, "origin")) == (3, False)
    assert RunStep.model_config.get("extra") == "ignore"


# ---------- usage.prompt_parts: additive (epic f8e061c6, D8/D10) ----------

PARTS = {"scheme": 1, "agent": 10, "card": 20, "epic": 0, "instructions": 400, "handoff": 5, "chained": 7}
PARTS_V2 = {"scheme": 2, "agent": 10, "card": 20, "epic": 0, "instructions": 400, "context": 55, "platform_notices": 0}


def _parts(value: Any) -> RunPromptParts | None:
    usage = _finished({"state": "complete", "prompt_parts": value}).usage
    assert usage is not None
    parts: RunPromptParts | None = usage.prompt_parts
    return parts


def test_usage_without_prompt_parts_is_still_valid() -> None:
    usage = _finished({"state": "complete", "input_tokens": 3}).usage
    assert usage is not None and usage.prompt_parts is None


def test_prompt_parts_are_kept_and_unknown_fields_are_ignored() -> None:
    parts = _parts({**PARTS, "future": 1})
    assert parts is not None
    assert parts.model_dump(exclude_none=True) == PARTS


def test_prompt_parts_scheme_2_are_kept_and_unknown_fields_are_ignored() -> None:
    parts = _parts({**PARTS_V2, "future": 1})
    assert parts is not None
    assert parts.model_dump(exclude_none=True) == PARTS_V2
    assert _parts({k: v for k, v in PARTS_V2.items() if k != "context"}) is None
    assert _parts({k: v for k, v in PARTS_V2.items() if k != "platform_notices"}) is None


@pytest.mark.parametrize(
    "value",
    [
        "x", [], 3, True,
        {k: v for k, v in PARTS.items() if k != "epic"},
        {**PARTS, "scheme": 0},
        {**PARTS, "scheme": 32768},
        {**PARTS, "scheme": "1"},
        {**PARTS, "scheme": True},
        {**PARTS, "card": -1},
        {**PARTS, "card": 2**31},
        {**PARTS, "card": 1.5},
        {**PARTS, "card": None},
        {**PARTS, "chained": "7"},
    ],
)
def test_invalid_prompt_parts_become_unknown_without_rejecting_the_message(value: Any) -> None:
    assert _parts(value) is None


def test_the_limits_of_prompt_parts_are_valid() -> None:
    parts = _parts({**PARTS, "scheme": 32767, "agent": 0, "card": 2**31 - 1})
    assert parts is not None and (parts.scheme, parts.agent, parts.card) == (32767, 0, 2**31 - 1)


def test_prompt_parts_built_in_code_are_kept() -> None:
    """`RunUsage(prompt_parts=RunPromptParts(...))` keeps the sizes instead of silently dropping them."""
    from app.schemas.ws_messages import RunUsage

    usage = RunUsage(state="complete", prompt_parts=RunPromptParts(**PARTS))
    assert usage.prompt_parts is not None and usage.prompt_parts.model_dump(exclude_none=True) == PARTS
    invalid = RunPromptParts(**{**PARTS, "card": -1})
    assert RunUsage(state="complete", prompt_parts=invalid).prompt_parts is None


def test_prompt_parts_are_accepted_by_the_schema_of_an_instance_without_them() -> None:
    """New runner, old instance: the previous `RunUsage` (no `prompt_parts`) ignores the key."""
    from pydantic import BaseModel, ConfigDict, create_model

    from app.schemas.ws_messages import RunUsage

    fields: Any = {name: (field.annotation, field) for name, field in RunUsage.model_fields.items() if name != "prompt_parts"}
    previous: type[BaseModel] = create_model("PreviousRunUsage", __config__=ConfigDict(extra="ignore"), **fields)
    usage = previous.model_validate({"state": "complete", "input_tokens": 3, "prompt_parts": PARTS})
    assert (getattr(usage, "input_tokens"), hasattr(usage, "prompt_parts")) == (3, False)
    assert RunUsage.model_config.get("extra") == "ignore"
