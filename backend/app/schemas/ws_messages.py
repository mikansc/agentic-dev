"""Message contracts of the reverse WebSocket protocol.

Runner -> Cloud messages are parsed through `RunnerMessage` (discriminated on `type`).
Cloud -> Runner and Cloud -> browser messages are built from the remaining models.
"""

import re
import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    SerializerFunctionWrapHandler,
    TypeAdapter,
    model_serializer,
    model_validator,
)

from app.models.enums import COLUMN_KEY_MAX, CardStatus, CloneStatus, DiscoverTurnStatus, LogStream
from app.schemas.agents import AgentRunRead, FallbackStatus, RunWarning, StepSpec
from app.schemas.clone import CloneConfirmationRead, MachineCloneRead
from app.schemas.slot_queue import SlotQueueItem

ColumnKey = Annotated[str, Field(min_length=1, max_length=COLUMN_KEY_MAX)]
GITHUB_PR_URL_RE = re.compile(r"https://github\.com/[^/\s]+/[^/\s]+/pull/\d+")


def valid_github_pr_url(value: str | None) -> str | None:
    """Returns the stripped GitHub PR URL when it matches `GITHUB_PR_URL_RE`, else None."""
    if not value:
        return None
    stripped = value.strip()
    return stripped if GITHUB_PR_URL_RE.fullmatch(stripped) else None

# Runners speaking an older protocol are refused at registration: v1 would ignore `steps`,
# v2 would ignore `previous_output` of a restarted chain (feature 016), v3 would run a
# DISCOVER_DISPATCH as a stage job (feature 019, ADR-0012), v4 would ignore the column handoff
# (feature 027, ADR-0017), v5 would run jobs in the user's clone and ignore the slot limit and
# WORKTREE_* (feature 028, ADR-0018), v6 would expect STAGE_DISPATCH and ignore EPIC_DISPATCH
# (feature 029, ADR-0019), v7 would bind the session to one project and ignore the `project_id` of each
# message (epic 07dacfbb, D5), v8 would ignore CLONE_REQUEST and never send REPO_STATS (epic 3a00a718, D5).
# v9 runners do not send `harnesses` and are accepted assuming `{"claude"}`; v10 runners report
# `harnesses` on registration and rescan (feature 035). v11 adds CLONE_DELETE / CLONE_DELETE_RESULT / CLONE_MISSING,
# the `projects` of RUNNER_RESCAN, `worktrees_size_bytes` of REPO_STATS and `error_code = "clone_missing"`
# (epic 2866c246, D1); v9/v10 runners stay connected and simply do not support deletion. v12 adds the
# optional `effort` to StepSpec (epic f075e931, D7): it is additive, so runners 9 to 11 stay connected and
# ignore the unknown key, running with the CLI default; the minimum remains 9. v13 adds optional
# `github_issue_number` to JobDispatch (epic ebeccf26, D3): additive, so runners 9 to 12 stay connected
# and ignore the unknown key; the minimum remains 9. v14 adds optional `outcome`/`outcome_reason` to
# AgentRunFinished for the agent verdict block (feature 039): a runner below 14 would ignore an error
# verdict, so the minimum is raised to 14 and older runners are refused (close 4426, FR-027). v15 adds
# v15 adds optional `session_id` and `active_jobs` to RUNNER_REGISTER: a reconnecting machine claims the card jobs
# it still has in flight, so a short disconnect or a backend restart does not fail the card. Both fields are
# additive and ignored by v14 runners, which keep failing their jobs immediately; the minimum stays 14.
# v16 adds `repository_id` to repository-scoped messages (JOB_DISPATCH, EPIC_DISPATCH, DISCOVER_DISPATCH,
# CLONE_*, REPO_STATS, RUNNER_RESCAN, WORKTREE_SYNC, WORKTREE_RELEASE), keeping v14/v15 compatibility via
# `project_id` <-> `repository_id` translation for single-repository jobs; multi-repo planning/generation requires v16.
# v17 adds the optional `fallback` of a card StepSpec and the optional `fallback`/`primary_attempt` of
# AGENT_RUN_FINISHED (epic f80aaa16, D2): a v17 runner retries an eligible failure once with the fallback
# model, in the same slot and job. v14-v16 runners ignore the key and keep running cards normally; when
# their primary fails for an eligible reason, the cloud reports the fallback as `outdated_runner`. The
# minimum stays 14 (RF-14).
# v18 adds the optional `idea_context` of DISCOVER_DISPATCH (epic a3d8de89, D8): the files and links of a product
# idea, put in the prompt of a new session, and WebSocket messages of up to 8 MiB. A runner below 18 would ignore
# it and the agent would answer without the context, so the cloud refuses a turn with context when the owner has
# none at 18 or more (`runner_outdated`); an idea without context runs on any runner. The minimum stays 14.
# v19 adds `handoff.refs` and `handoff_chars` to AGENT_RUN_FINISHED, `handoff_system_refs` to JOB_FINISHED and the
# optional `reason` of a run warning (epic 3d19367b, D6). A runner below 19 would never send them, so the cloud
# refuses it on connect (close 4426) and the minimum rises to 19. Deploy Runner 19 before the backend.
# v20 adds `restricted`, `actions` and `denied_actions` to the StepSpec of card jobs (epic 1cc2aba3, D5, D8): the
# agent's selected Agentic Dev actions and what the runner must deny. A runner below 20 would ignore them and
# leave every action within the agent's reach, so card jobs only go to runners at 20 or more (the card waits in the
# queue with a notice); discover, epic and card generation jobs keep going to any runner. The minimum stays 19.
# v21 adds `write_adrs`, `adr_comment` and `adr_comment_id` to EPIC_DISPATCH and `adr_comment_status`,
# `adr_comment_error`, `adr_comment_id` and `adr_comment_url` to EPIC_FINISHED (epic 3d2480e6, D3): the single ADR
# comment on the feature PR of an epic with ADR writing off. Additive: a runner at 19 or 20 ignores the new fields,
# so the epic is prepared anyway (without the comment, reported as failed) and the minimum stays 19.
# v22 adds automatic fallback to DISCOVER_DISPATCH (epic 3d2a411e, D2): `step.fallback` (with `agent_env` sent only
# to runners at 22 or more) and optional `fallback`/`primary_attempt` in DISCOVER_FINISHED. Runners at 19, 20 or 21
# keep running healthy Discover/technical turns and get `outdated_runner` on an eligible failure.
# v23 (epic 04edd5a0, D5): the chain of a card job keeps running in one job, with a round trip per step. The Runner sends
# AGENT_RUN_FINISHED (with `agent_run_id` and the extracted `handoff`, and now `handoff_system_refs`) and waits for the
# STEP_CONTEXT of the next step (or a JOB_CANCEL with `reason = "HANDOFF_INVALID"`), resending the pending
# AGENT_RUN_FINISHED after a reconnection (idempotent by `agent_run_id`). Only the first step gets its context in
# JOB_DISPATCH (`context_text`). `chain_previous`, `previous_output`, `produce_handoff`, `handoff`, `chained_input` and
# `handoff_chars` leave the wire, and StepSpec carries `agent_run_id`, `context_manifest` and `produces`. A runner below
# 23 would run the chain with the old protocol, so card jobs only go to runners at 23 or more (the card waits in the
# queue with a notice); the global minimum stays 19.
# v26 (issue #683): neutral prompts, no runner-authored card PR description (`[<card_key>] <title>` as title and body)
# and configurable `open_pr` column option (replacing fixed COLUMN_ACTIONS). Breaking: minimum rises to 26 so older
# runners are refused with the upgrade message.
MIN_RUNNER_PROTOCOL_VERSION = 26
CARD_ACTIONS_PROTOCOL_VERSION = 20
ADR_COMMENT_PROTOCOL_VERSION = 21
CARD_CONTEXT_PROTOCOL_VERSION = 23

# v24 adds no message field (epic 0a700664, D7/D12): it only marks the runners able to detect and run the Codex CLI
# (`HarnessSpec.min_protocol`). Additive: a runner at 19 to 23 stays connected and keeps running Claude and agy.
#
# v25 (issue #664): JOB_DISPATCH of a card carries `card_key` (the readable key, e.g. AD-500) so every agent's prompt
# names the card without `get_card`.
RUNNER_PROTOCOL_VERSION = 26

HANDOFF_INVALID = "HANDOFF_INVALID"

EpicAction = Literal["prepare", "update_adrs", "generate_cards", "comment_adrs"]


class _Msg(BaseModel):
    model_config = ConfigDict(extra="ignore")


# ---------- Runner -> Cloud ----------


# Usage numbers come from the agent's own output: anything invalid is dropped, never fails the run.
def _count(value: Any) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int | float) or value < 0:
        return None
    return int(value)


def _cost(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float) or value < 0:
        return None
    return float(value)


TokenCount = Annotated[int, BeforeValidator(lambda v: _count(v) or 0)]
OptionalCount = Annotated[int | None, BeforeValidator(_count)]
CostUsd = Annotated[float | None, BeforeValidator(_cost)]


class RunModelUsage(BaseModel):
    model_config = ConfigDict(extra="ignore")

    model: str = Field(min_length=1, max_length=200)
    input_tokens: TokenCount = 0
    output_tokens: TokenCount = 0
    cache_read_tokens: TokenCount = 0
    cache_write_tokens: TokenCount = 0
    cost_usd: CostUsd = None


# The runner's caps (ADR D3): beyond them it cuts and sets `RunUsage.truncated`.
MAX_RUN_STEPS = 500
MAX_STEP_TOOLS = 20
MAX_TOOL_TARGET_CHARS = 200

OutputKind = Literal["json", "markdown", "text"]
StepOrigin = Literal["main", "subagent"]


def _output_kind(value: Any) -> str | None:
    return value if value in ("json", "markdown", "text") else None


def _step_origin(value: Any) -> str | None:
    """Who made a step; anything but `main` or `subagent` is unknown and never rejects the message (ADR D10)."""
    return value if isinstance(value, str) and value in ("main", "subagent") else None


class RunStepTool(BaseModel):
    """A tool the assistant called in one step: its name and a short summary of the target (never raw input)."""

    model_config = ConfigDict(extra="ignore")

    name: str = Field(min_length=1, max_length=200)
    target: str | None = Field(default=None, max_length=MAX_TOOL_TARGET_CHARS)


class RunStep(BaseModel):
    """One assistant message of a run (one model call). No prompt and no response text, only sizes (RF-06)."""

    model_config = ConfigDict(extra="ignore")

    position: OptionalCount = None
    model: str = Field(min_length=1, max_length=200)
    input_tokens: TokenCount = 0
    output_tokens: TokenCount = 0
    cache_read_tokens: TokenCount = 0
    cache_write_tokens: TokenCount = 0
    text_chars: TokenCount = 0
    tools: list[RunStepTool] = Field(default_factory=list)
    # Additive (epic f8e061c6 D3, no protocol bump): `main` or `subagent`; None for older runners, other harnesses or a
    # value this version doesn't know.
    origin: Annotated[StepOrigin | None, BeforeValidator(_step_origin)] = None


MAX_PROMPT_PARTS_SCHEME = 32767  # SmallInteger
MAX_PROMPT_PART_CHARS = 2**31 - 1  # Integer
PROMPT_PART_FIELDS = ("agent", "card", "epic", "instructions", "handoff", "chained")
PROMPT_PART_FIELDS_V2 = ("agent", "card", "epic", "instructions", "context", "platform_notices")
ALL_PROMPT_PART_FIELDS = ("agent", "card", "epic", "instructions", "handoff", "chained", "context", "platform_notices")


class RunPromptParts(BaseModel):
    """Characters of each part of a card's prompt, as the runner delimits them under `scheme` (epic f8e061c6, D8;
    scheme 2 in epic 04edd5a0, D15).

    Sizes only, never the content; a part that does not apply is 0. Scheme 1 uses `handoff`/`chained`; scheme 2 uses
    `context`/`platform_notices`."""

    model_config = ConfigDict(extra="ignore")

    scheme: int
    agent: int
    card: int
    epic: int
    instructions: int
    handoff: int | None = None
    chained: int | None = None
    context: int | None = None
    platform_notices: int | None = None


def _in_range(value: Any, low: int, high: int) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and low <= value <= high


def _prompt_parts(value: Any) -> Any:
    """The sizes only when every field required by its scheme is valid; otherwise unknown (None), never rejecting the
    message (ADR D10)."""
    if isinstance(value, RunPromptParts):  # built in code, not off the wire: same checks over its fields
        value = value.model_dump()
    if not isinstance(value, dict) or not _in_range(value.get("scheme"), 1, MAX_PROMPT_PARTS_SCHEME):
        return None
    scheme = value["scheme"]
    required = PROMPT_PART_FIELDS_V2 if scheme == 2 else PROMPT_PART_FIELDS
    if not all(_in_range(value.get(name), 0, MAX_PROMPT_PART_CHARS) for name in required):
        return None
    return value


class RunUsage(BaseModel):
    """Claude usage of one execution, as the runner normalizes it (feature 020, contracts/runner-protocol.md).

    Absent from a FINISHED message when the agent reported nothing (custom command, older runner)."""

    model_config = ConfigDict(extra="ignore")

    state: Literal["complete", "partial"]
    input_tokens: TokenCount = 0
    output_tokens: TokenCount = 0
    cache_read_tokens: TokenCount = 0
    cache_write_tokens: TokenCount = 0
    cost_usd: CostUsd = None
    duration_ms: OptionalCount = None
    num_turns: OptionalCount = None
    models: list[RunModelUsage] = Field(default_factory=list)
    # Additive (ADR D3, no protocol bump of its own): absent from older runners. The sum of the steps may differ from the
    # totals above, since the `result` event also counts subagents' calls.
    steps: list[RunStep] | None = None
    output_chars: OptionalCount = None
    output_kind: Annotated[OutputKind | None, BeforeValidator(_output_kind)] = None
    tool_signature: list[str] | None = None
    # The runner cut steps, tools or targets beyond its caps.
    truncated: bool = False
    # Additive (epic f8e061c6, D8/D10, no protocol bump): only on card executions of a runner that measures its prompt.
    # Anything not entirely valid is None.
    prompt_parts: Annotated[RunPromptParts | None, BeforeValidator(_prompt_parts)] = None


# `owner/repo` of a clone under the runner's root folder, as the runner normalizes its `origin` (D17).
RepoSlug = Annotated[str, Field(min_length=3, max_length=300)]


class RunnerRegister(_Msg):
    """First message of a session (v8, D5): one machine, authenticated by its owner's runner-scoped token."""

    type: Literal["RUNNER_REGISTER"]
    token: str
    runner_name: str = Field(min_length=1, max_length=200)
    version: str | None = Field(default=None, max_length=50)
    # `root_dir` holds the clones; v8 runners no longer send a single `repo_path`.
    system_info: dict[str, Any] = Field(default_factory=dict)
    repos: list[RepoSlug] = Field(default_factory=list)
    harnesses: list[str] | None = None
    protocol_version: int = 1
    # v15: identifies the runner process across reconnections (informational) and lists the jobs it still
    # has in flight. The cloud keeps those card jobs reserved for a grace window instead of failing them.
    session_id: str | None = Field(default=None, max_length=100)
    active_jobs: list[uuid.UUID] = Field(default_factory=list, max_length=200)


class RunnerRepos(_Msg):
    """The clones under the root folder changed (D17): replaces the set of projects the machine serves."""

    type: Literal["RUNNER_REPOS"]
    repos: list[RepoSlug]
    harnesses: list[str] | None = None


class RunnerDraining(_Msg):
    """`agentic-runner stop` is waiting for the machine's jobs (D9): no new job goes to this session.

    Additive, no protocol bump: older runners never send it. Lasts until the session ends."""

    type: Literal["RUNNER_DRAINING"]


class Heartbeat(_Msg):
    type: Literal["HEARTBEAT"]


class JobStarted(_Msg):
    type: Literal["JOB_STARTED"]
    task_id: uuid.UUID
    job_id: uuid.UUID | None = None


class LogStreamMsg(_Msg):
    type: Literal["LOG_STREAM"]
    task_id: uuid.UUID | None = None
    job_id: uuid.UUID | None = None
    # Activity of an epic job (feature 029).
    epic_id: uuid.UUID | None = None
    # Activity of a discover turn (with `job_id`), relayed to browsers as DISCOVER_LOG.
    idea_id: uuid.UUID | None = None
    stream: LogStream = LogStream.STDOUT
    chunk: str


class JobFinished(_Msg):
    type: Literal["JOB_FINISHED"]
    task_id: uuid.UUID
    job_id: uuid.UUID | None = None
    status: Literal["success", "failed", "cancelled"]
    commit_hash: str | None = None
    summary: str | None = None
    error: str | None = None
    # Feature 029: why a built-in action failed, and the card's pull request. v11 adds `clone_missing` (D1).
    error_code: Literal["merge_conflict", "pr_failed", "clone_missing"] | None = None
    pr_url: str | None = None
    pr_merged: bool | None = None


class EpicFinished(_Msg):
    """End of an epic job (feature 029, contracts/runner-protocol.md)."""

    type: Literal["EPIC_FINISHED"]
    epic_id: uuid.UUID
    job_id: uuid.UUID
    action: EpicAction
    status: Literal["success", "failed", "cancelled"]
    error: str | None = None
    # v11 (D1): the project's clone vanished from the machine.
    error_code: Literal["clone_missing"] | None = None
    pr_url: str | None = None
    pr_state: Literal["open", "closed", "merged"] | None = None
    output: str | None = None
    # v21 (epic 3d2480e6, D3): the outcome of the single ADR comment on the feature PR; absent from runners below
    # 21 and when the epic writes ADR files. `deleted`/`skipped`: the comment was removed / there was nothing to do.
    adr_comment_status: Literal["published", "failed", "deleted", "skipped"] | None = None
    adr_comment_error: str | None = None
    adr_comment_id: int | None = None
    adr_comment_url: str | None = None


class DiscoverFinished(_Msg):
    type: Literal["DISCOVER_FINISHED"]
    job_id: uuid.UUID
    idea_id: uuid.UUID
    turn_id: uuid.UUID
    status: Literal["success", "failed", "cancelled"]
    # The agent's final answer, uninterpreted: the cloud parses the envelope.
    output: str = ""
    error: str | None = None
    # v11 (D1): the project's clone vanished from the machine.
    error_code: Literal["clone_missing"] | None = None
    # From the `system/init` event of the run that produced `output`; None if it never started.
    session_id: str | None = None
    # The session could not be resumed and the turn was replayed from the transcript (R3).
    session_reset: bool = False
    usage: RunUsage | None = None
    # v22 (epic 3d2a411e, D2/D5): only when the primary failed for an eligible reason and the step had a fallback.
    # `usage` above is then the fallback attempt's, `primary_attempt.usage` the primary's.
    fallback: "FallbackReport | None" = None
    primary_attempt: "PrimaryAttemptReport | None" = None


class AgentRunStarted(_Msg):
    type: Literal["AGENT_RUN_STARTED"]
    job_id: uuid.UUID
    step_index: int
    started_at: datetime | None = None


class AgentRunFinished(_Msg):
    type: Literal["AGENT_RUN_FINISHED"]
    job_id: uuid.UUID
    step_index: int
    status: Literal["success", "failed", "cancelled"]
    output: str = ""
    skills_called: list[str] = Field(default_factory=list)
    warnings: list[RunWarning] = Field(default_factory=list)
    # v23 (epic 04edd5a0, D10): the run this message closes; resending it after a reconnection is idempotent by it.
    agent_run_id: uuid.UUID | None = None
    error: str | None = None
    finished_at: datetime | None = None
    usage: RunUsage | None = None
    # Feature 027: only on the last step of a producing column, status "success" — the block the runner
    # extracted and validated; the cloud validates it again before keeping it.
    # v19: the dict may carry `refs`, the agent references the runner already checked (same shape as HandoffRefs).
    handoff: dict[str, Any] | None = None
    # v23 (D12): the system references (PR, files, commits, checks) the runner collected for a producing step; a dict so
    # a malformed value never drops the message; consumers revalidate with `parse_refs`.
    handoff_system_refs: dict[str, Any] | None = None
    # Feature 039: only when the runner saw a valid `<agent_status>` block. `outcome="error"` means the
    # declared verdict stopped the chain; `status`/`error` carry the same failure. Absent when no block.
    outcome: Literal["success", "error"] | None = None
    outcome_reason: str | None = None
    # v17 (epic f80aaa16, D2/D4): only when the primary failed for an eligible reason and the step had a
    # fallback. `fallback` tells what happened to the single fallback attempt; `primary_attempt` describes the
    # failed primary. `usage` above is then the fallback attempt's, `primary_attempt.usage` the primary's.
    fallback: "FallbackReport | None" = None
    primary_attempt: "PrimaryAttemptReport | None" = None


class FallbackReport(BaseModel):
    """The fallback attempt of a step (v17, D2): `success`/`failed`/`cancelled` once it ran; `unavailable_harness`
    or `profile_unavailable` when it could not start; `outdated_runner` is set by the cloud for runners below v17."""

    model_config = ConfigDict(extra="ignore")

    status: FallbackStatus
    model: str | None = None
    title: str | None = None
    harness: str | None = None
    effort: str | None = None
    error: str | None = None


class PrimaryAttemptReport(BaseModel):
    """The primary attempt that failed for an eligible reason (v17, D2/D3)."""

    model_config = ConfigDict(extra="ignore")

    model: str | None = None
    harness: str | None = None
    error: str | None = None
    reason_code: str | None = None
    reason_summary: str | None = None
    usage: RunUsage | None = None
    # The primary attempt's redacted logs (the tail of at most 256 KB), sent only when the fallback was
    # triggered (D5); the cloud redacts and cuts them again before keeping them for on-demand reading.
    logs: str | None = None
    logs_truncated: bool = False


AgentRunFinished.model_rebuild()


CloneOutcome = Literal["success", "failed"]


class _RepoScopedMsg(_Msg):
    """Runner -> Cloud message carrying `repository_id` (v16) or `project_id` (v14/v15 compat)."""

    repository_id: uuid.UUID | None = None
    project_id: uuid.UUID | None = None

    @model_validator(mode="after")
    def _require_target_id(self) -> "_RepoScopedMsg":
        if self.repository_id is None and self.project_id is None:
            raise ValueError("Either repository_id or project_id is required")
        return self

    @property
    def resolved_repository_id(self) -> uuid.UUID:
        target = self.repository_id or self.project_id
        assert target is not None
        return target


class CloneProgress(_RepoScopedMsg):
    """Progress of a clone (v9/v16, RF-14): the phase as git reports it and its percentage, at most ~1 per second."""

    type: Literal["CLONE_PROGRESS"]
    request_id: uuid.UUID
    phase: str | None = Field(default=None, max_length=200)
    percent: int | None = Field(default=None, ge=0, le=100)


class CloneResult(_RepoScopedMsg):
    """End of a clone request (v9/v16). `cloned` is False when `<root>/<repo>` already was a clone of the same
    `origin` (RNF-08); a failure carries its `category` and the runner's message (RF-13)."""

    type: Literal["CLONE_RESULT"]
    request_id: uuid.UUID
    status: CloneOutcome
    cloned: bool = False
    path: str | None = Field(default=None, max_length=1000)
    category: str | None = Field(default=None, max_length=40)
    message: str | None = Field(default=None, max_length=4000)


CloneDeleteStatus = Literal["deleted", "not_found", "blocked_active_jobs", "blocked_git_pending", "error"]


class CloneDeleteActiveJob(BaseModel):
    """A job still running on the project when a deletion was asked for (v11, D4): it blocks the deletion."""

    model_config = ConfigDict(extra="ignore")

    job_id: uuid.UUID
    kind: str = Field(min_length=1, max_length=40)
    label: str = Field(min_length=1, max_length=300)


class CloneGitIssue(BaseModel):
    """Uncommitted or unpushed state found before a deletion without `force` (v11, D4)."""

    model_config = ConfigDict(extra="ignore")

    path: str = Field(min_length=1, max_length=1000)
    scope: Literal["clone", "worktree"]
    dirty: bool = False
    unpushed_branches: list[str] = Field(default_factory=list)
    stash_count: int = Field(default=0, ge=0)


class CloneDeleteResult(_RepoScopedMsg):
    """End of a CLONE_DELETE (v11/v16, D1, D4): the correlated answer to its `request_id`. Blocked statuses carry
    what stood in the way; `error` means the runner could not complete the deletion."""

    type: Literal["CLONE_DELETE_RESULT"]
    request_id: uuid.UUID
    status: CloneDeleteStatus
    active_jobs: list[CloneDeleteActiveJob] = Field(default_factory=list)
    git_issues: list[CloneGitIssue] = Field(default_factory=list)
    message: str | None = Field(default=None, max_length=4000)


CloneMissingReason = Literal["missing", "invalid_git", "origin_mismatch"]


class CloneMissing(_RepoScopedMsg):
    """The repository's clone under the runner's root folder is gone or unusable (v11/v16, D1, D6)."""

    type: Literal["CLONE_MISSING"]
    repo_url: str | None = Field(default=None, max_length=1000)
    reason: CloneMissingReason
    path: str | None = Field(default=None, max_length=1000)


class RepoStats(_RepoScopedMsg):
    """Size of a repository's clone, measured in the background (v9/v16, D13, RF-31)."""

    type: Literal["REPO_STATS"]
    size_bytes: int = Field(ge=0)
    measured_at: datetime
    dirty: bool | None = None
    branch: str | None = Field(default=None, max_length=255)
    worktrees_size_bytes: int | None = Field(default=None, ge=0)
    path: str | None = Field(default=None, max_length=1000)


RunnerMessage = Annotated[
    RunnerRegister
    | RunnerRepos
    | RunnerDraining
    | Heartbeat
    | JobStarted
    | LogStreamMsg
    | JobFinished
    | EpicFinished
    | DiscoverFinished
    | AgentRunStarted
    | AgentRunFinished
    | CloneProgress
    | CloneResult
    | CloneDeleteResult
    | CloneMissing
    | RepoStats,
    Field(discriminator="type"),
]
runner_message_adapter: TypeAdapter[RunnerMessage] = TypeAdapter(RunnerMessage)


# ---------- Cloud -> Runner ----------


class RunnerRegistered(_Msg):
    type: Literal["RUNNER_REGISTERED"] = "RUNNER_REGISTERED"
    runner_id: uuid.UUID
    heartbeat_interval_seconds: float
    # Card and epic jobs the machine may run at once, across every project (D6); it calls slots.set_limit with it.
    max_parallel: int


class RunnerConfig(_Msg):
    """The machine's `max_parallel` changed (D6); the session has no project (v8, D5)."""

    type: Literal["RUNNER_CONFIG"] = "RUNNER_CONFIG"
    max_parallel: int


class WorktreeSync(_Msg):
    """Sent right after RUNNER_REGISTERED: the runner removes job worktrees of ids not listed (feature 028)."""

    type: Literal["WORKTREE_SYNC"] = "WORKTREE_SYNC"
    project_id: uuid.UUID
    repository_id: uuid.UUID | None = None
    # Non-archived cards of the project/repository.
    cards: list[uuid.UUID]
    # Non-archived epics of the project.
    epics: list[uuid.UUID]


class WorktreeRelease(_Msg):
    """A card or epic ended its cycle: the runner removes its worktree (feature 028)."""

    type: Literal["WORKTREE_RELEASE"] = "WORKTREE_RELEASE"
    project_id: uuid.UUID
    repository_id: uuid.UUID | None = None
    kind: Literal["card", "epic"]
    id: uuid.UUID


class DispatchDecision(BaseModel):
    key: str
    title: str


class DispatchEpic(BaseModel):
    """The epic of a card job (feature 029): the prompt cites it and the decisions the card implements."""

    id: uuid.UUID
    title: str
    feature_branch: str | None
    feature_pr_body: str | None = None
    decisions: list[DispatchDecision] = Field(default_factory=list)


class PlatformNotice(BaseModel):
    """An instruction of the platform for the agents of a card (epic 04edd5a0, D8): it reaches them whatever their
    context manifest says, and it is not part of the recorded variable text."""

    kind: Literal["merge_conflict"]
    text: str


class JobDispatch(_Msg):
    type: Literal["JOB_DISPATCH"] = "JOB_DISPATCH"
    # v8 (D5): the session serves many projects; v16 adds repository_id.
    project_id: uuid.UUID
    repository_id: uuid.UUID | None = None
    repo_url: str
    task_id: uuid.UUID
    job_id: uuid.UUID
    # None for standalone cards; the runner does not read it for card jobs.
    epic_id: uuid.UUID | None = None
    # Key of the card's column on its board; the names are optional for the runner, which
    # falls back to the key (feature 026, contracts/runner-protocol.md).
    column: ColumnKey
    column_name: str | None = None
    board_name: str | None = None
    branch_name: str
    base_branch: str
    title: str
    description: str
    steps: list[StepSpec]
    # Column-specific built-in actions the runner performs before the agents (e.g. ensure a PR exists).
    actions: list[str] = Field(default_factory=list)
    # v23 (D5, D11): the rendered context of the first step of `steps` (a restart starts at its own index), composed by
    # the backend from the newest handoff versions; the next steps get theirs in STEP_CONTEXT. None: nothing to deliver.
    context_text: str | None = None
    # v23 (D8): platform instructions for the first step of `steps` (only the steps that write in the column, or the
    # first one when none does); the next steps get theirs in STEP_CONTEXT.
    platform_notices: list[PlatformNotice] = Field(default_factory=list)
    # Feature 028: projects.worktree_setup_command, run in a new card worktree before the agents.
    setup_command: str | None = None
    # Feature 029: the card's epic, when it has one.
    epic: DispatchEpic | None = None
    # Epic ebeccf26 (D3): optional GitHub issue number for `Closes #XXX` in the card PR body.
    github_issue_number: int | None = None
    # v25 (issue #664): the card's readable key (e.g. AD-500), shown in the prompt of every agent.
    card_key: str | None = None


class JobCancel(_Msg):
    type: Literal["JOB_CANCEL"] = "JOB_CANCEL"
    # None for jobs without a card (discover turns): the runner cancels by `job_id`.
    task_id: uuid.UUID | None
    job_id: uuid.UUID | None
    # v23 (D17): why the cloud cancels a job on its own (`HANDOFF_INVALID`) and the operator's message in pt-BR.
    reason: str | None = None
    error: str | None = None

    @model_serializer(mode="wrap")
    def _omit_unset(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        """A plain cancellation keeps the wire shape it always had: `reason` and `error` only travel when set."""
        data: dict[str, Any] = handler(self)
        for key in ("reason", "error"):
            if data.get(key) is None:
                data.pop(key, None)
        return data


class StepContext(_Msg):
    """Cloud -> Runner (v23, D5): the variable context of the next step of a card job, answer of AGENT_RUN_FINISHED.

    `context_text` is the exact text recorded in `agent_run_contexts` (None when nothing was composed); the Runner
    injects it without cutting."""

    type: Literal["STEP_CONTEXT"] = "STEP_CONTEXT"
    task_id: uuid.UUID
    job_id: uuid.UUID
    # The step this context is for and its run.
    step_index: int
    agent_run_id: uuid.UUID
    context_text: str | None = None
    # D8: the platform instructions of this step (not recorded in `agent_run_contexts`).
    platform_notices: list[PlatformNotice] = Field(default_factory=list)


class EpicAdrFile(BaseModel):
    path: str
    content: str


class EpicPullRequest(BaseModel):
    title: str
    body: str


class DispatchRepository(BaseModel):
    """A repository of the project's planning workspace (v16, D4): the runner checks it out, detached at
    `origin/<base_branch>`, in `<workspace>/<folder>/`. `folder` is unique in the project, case-insensitively."""

    repository_id: uuid.UUID
    repo_url: str
    base_branch: str
    label: str
    folder: str


class EpicDispatch(_Msg):
    """A job on an epic's feature branch (feature 029, contracts/runner-protocol.md). A prepare/update_adrs job
    works on one affected repository (`repository_id`, epic 1e9a218d, D12): its base branch, `adr_dir`, setup
    command, ADRs and PR body are that repository's."""

    type: Literal["EPIC_DISPATCH"] = "EPIC_DISPATCH"
    project_id: uuid.UUID
    repository_id: uuid.UUID | None = None
    # How the repository is named in the runner's log; runners before this field ignore it.
    repository_label: str | None = None
    repo_url: str
    epic_id: uuid.UUID
    job_id: uuid.UUID
    action: EpicAction
    base_branch: str
    feature_branch: str
    setup_command: str | None = None
    # The repository's ADR folder; every path in `adrs` is inside it (D13).
    adr_dir: str | None = None
    adrs: list[EpicAdrFile] = Field(default_factory=list)
    commit_message: str | None = None
    pr: EpicPullRequest | None = None
    # v21 (epic 3d2480e6, D3): False writes no ADR file; the ADRs go in `adr_comment`, the single comment of the
    # feature PR (None when no ADR applies), updated in place through `adr_comment_id` when known.
    write_adrs: bool = True
    adr_comment: str | None = None
    adr_comment_id: int | None = None
    # v21, `comment_adrs` (epic 3d2480e6, D5): the repository's feature PR that receives the comment.
    pr_url: str | None = None
    steps: list[StepSpec] = Field(default_factory=list)
    context: dict[str, Any] = Field(default_factory=dict)
    # v16 (D4): the project's planning workspace. For a card generation, only the affected repositories, each
    # with `base_branch` set to the feature branch it is checked out at (D14); runners before v16 ignore it and
    # run the generation in the epic's worktree of `repository_id`.
    repositories: list[DispatchRepository] = Field(default_factory=list)


class DiscoverDispatch(_Msg):
    type: Literal["DISCOVER_DISPATCH"] = "DISCOVER_DISPATCH"
    project_id: uuid.UUID
    repository_id: uuid.UUID | None = None
    repo_url: str
    job_id: uuid.UUID
    idea_id: uuid.UUID
    turn_id: uuid.UUID
    kind: Literal["chat", "close", "tech_close"]
    # Feature 029: a technical conversation refines an epic; `context` then holds its PRD and decisions.
    conversation_kind: Literal["product", "technical"] = "product"
    context: dict[str, Any] = Field(default_factory=dict)
    project_name: str
    base_branch: str
    # Resumed with `--resume` when set (R3).
    session_id: str | None = None
    # chat: the user's text or the rendered answers; close: DISCOVER_CLOSE_INSTRUCTION.
    message: str
    # The history without `message`, only used when the session cannot be resumed.
    transcript: str
    step: StepSpec
    # v16 (D4): every active repository of the project, each read in its own folder of the read-only
    # workspace. Runners before v16 ignore it and read `repo_url` alone.
    repositories: list[DispatchRepository] = Field(default_factory=list)
    # v18 (D8): the files and links the idea was registered with, rendered as reference material. Only a product
    # idea with context has it, in every turn; the runner puts it in the prompt of a new session only. Never logged.
    idea_context: str | None = None


class RunnerRescanProject(BaseModel):
    """A repository/project whose clone the rescan must verify and measure (v11/v16, D1, D5)."""

    model_config = ConfigDict(extra="ignore")

    project_id: uuid.UUID | None = None
    repository_id: uuid.UUID | None = None
    repo_url: str = Field(min_length=1, max_length=1000)


class RunnerRescan(_Msg):
    """"Verificar agora" (v9/v16, D5, RF-26): the runner scans its root now and answers with RUNNER_REPOS."""

    type: Literal["RUNNER_RESCAN"] = "RUNNER_RESCAN"
    projects: list[RunnerRescanProject] = Field(default_factory=list)
    repositories: list[RunnerRescanProject] = Field(default_factory=list)


class CloneRequestMsg(_Msg):
    """Clones the repository at `<root>/<repo>` (v9/v16, D5, D6). No credential travels here (RNF-01)."""

    type: Literal["CLONE_REQUEST"] = "CLONE_REQUEST"
    request_id: uuid.UUID
    project_id: uuid.UUID
    repository_id: uuid.UUID | None = None
    repo_url: str
    attempt: int = 1


class CloneDelete(_Msg):
    """Deletes the repository's clone on the machine (v11/v16, D1, D4)."""

    type: Literal["CLONE_DELETE"] = "CLONE_DELETE"
    request_id: uuid.UUID
    project_id: uuid.UUID
    repository_id: uuid.UUID | None = None
    repo_url: str | None = Field(default=None, max_length=1000)
    force: bool = False


class ErrorMsg(_Msg):
    type: Literal["ERROR"] = "ERROR"
    detail: str


# ---------- Cloud -> Browser ----------


class RunnerStatusEvent(_Msg):
    """The recipient's own machines online (D8): those serving `project_id` on a project's socket, all of
    them on a socket without a project (the /runner page, D12). Never sent to another user's sockets."""

    type: Literal["RUNNER_STATUS"] = "RUNNER_STATUS"
    project_id: uuid.UUID | None
    online: bool
    runners: list[str]


class CardEvent(_Msg):
    type: Literal["CARD_UPDATED"] = "CARD_UPDATED"
    card: dict[str, Any]


class CardDeletedEvent(_Msg):
    type: Literal["CARD_DELETED"] = "CARD_DELETED"
    card_id: uuid.UUID
    epic_id: uuid.UUID | None


class CardLogEvent(_Msg):
    type: Literal["LOG_STREAM"] = "LOG_STREAM"
    task_id: uuid.UUID
    job_id: uuid.UUID | None
    stream: LogStream
    chunk: str


class EpicLogEvent(_Msg):
    """Output of an epic job (feature 029)."""

    type: Literal["EPIC_LOG"] = "EPIC_LOG"
    epic_id: uuid.UUID
    stream: LogStream
    chunk: str


class EpicEvent(_Msg):
    """An epic changed; clients refetch it."""

    type: Literal["EPIC_UPDATED"] = "EPIC_UPDATED"
    epic_id: uuid.UUID
    status: str
    archived: bool = False
    # The product conversation is reopened (recomeçar conversas, D6).
    product_in_review: bool = False
    # The epic's job state, same as GET /epics/{id} (epic 3a00a718, D15): `waiting_clone` tells the browser
    # the job waits for the project's clone (RF-05).
    job_state: Literal["queued", "waiting_clone", "running"] | None = None


class EpicDeletedEvent(_Msg):
    type: Literal["EPIC_DELETED"] = "EPIC_DELETED"
    epic_id: uuid.UUID


class JobStatusEvent(_Msg):
    type: Literal["JOB_STATUS"] = "JOB_STATUS"
    task_id: uuid.UUID
    status: CardStatus


class AgentRunUpdated(_Msg):
    type: Literal["AGENT_RUN_UPDATED"] = "AGENT_RUN_UPDATED"
    run: AgentRunRead


class AgentsChanged(_Msg):
    type: Literal["AGENTS_CHANGED"] = "AGENTS_CHANGED"
    project_id: uuid.UUID


class AgentTagsChanged(_Msg):
    """The global agent tag catalog or agent-tag links changed (epic b88e5fc2, D5)."""

    type: Literal["AGENT_TAGS_CHANGED"] = "AGENT_TAGS_CHANGED"
    project_id: uuid.UUID


class BoardsUpdatedEvent(_Msg):
    """A board of the project was created, edited, made default or deleted, or its columns changed."""

    type: Literal["BOARDS_UPDATED"] = "BOARDS_UPDATED"
    project_id: uuid.UUID


class ProjectUpdatedEvent(_Msg):
    """The project or one of its repository links changed (epic 1e9a218d, D2); clients refetch it."""

    type: Literal["PROJECT_UPDATED"] = "PROJECT_UPDATED"
    project_id: uuid.UUID


class CardHandoffEvent(_Msg):
    """A new handoff version was saved for a card (feature 027); clients refetch its handoffs."""

    type: Literal["CARD_HANDOFF"] = "CARD_HANDOFF"
    card_id: uuid.UUID
    column_key: str
    version: int


class SlotQueueEvent(_Msg):
    """The project's slot queue changed (feature 028); same items as GET /projects/{id}/slot-queue."""

    type: Literal["SLOT_QUEUE"] = "SLOT_QUEUE"
    project_id: uuid.UUID
    items: list[SlotQueueItem]


class DiscoverUpdatedEvent(_Msg):
    """An idea, its messages or its turns changed; clients refetch it (R12)."""

    type: Literal["DISCOVER_UPDATED"] = "DISCOVER_UPDATED"
    idea_id: uuid.UUID
    # The idea's active turn, or null when none is active: `waiting_clone` lets the browser show the wait
    # without refetching (epic 3a00a718, RF-05).
    turn_status: DiscoverTurnStatus | None = None


class DiscoverLogEvent(_Msg):
    type: Literal["DISCOVER_LOG"] = "DISCOVER_LOG"
    idea_id: uuid.UUID
    turn_id: uuid.UUID | None
    chunk: str


class CloneStateEvent(_Msg):
    """The project's clone on one of the user's machines changed (epic 3a00a718, D11): sent to every socket
    of the machine's owner, with the same row GET /projects/{id}/clones returns."""

    type: Literal["CLONE_STATE"] = "CLONE_STATE"
    project_id: uuid.UUID
    # The repository link the row describes (v16, D3): the browser updates that repository's row only (R8).
    repository_id: uuid.UUID | None = None
    runner_id: uuid.UUID
    machine: MachineCloneRead


class CloneRequestStateEvent(_Msg):
    """A clone request a dispatch opened changed (epic 3a00a718, D9, D11): sent to every socket of its requester,
    whatever project each one follows, so the modal opens and closes in all their tabs. `confirmation` is set
    while the request waits for the confirmation; any other status closes the modal."""

    type: Literal["CLONE_REQUEST_STATE"] = "CLONE_REQUEST_STATE"
    project_id: uuid.UUID
    request_id: uuid.UUID
    status: CloneStatus
    confirmation: CloneConfirmationRead | None = None
