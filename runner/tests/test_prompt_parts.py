"""Sizes of the card prompt's parts (epic 04edd5a0, D15): the prompt stays byte for byte the same and each part is
measured with the fixed delimitation `scheme: 2`."""

from pathlib import Path
from typing import Any

import pytest

import agentic_runner.executor as executor_module
from agentic_runner.executor import (
    FALLBACK_CONTINUATION_INSTRUCTION,
    Executor,
    PROMPT_PART_NAMES,
    WRITE_AGENT_INSTRUCTION,
    build_card_prompt,
    build_card_prompt_parts,
    column_label,
    prompt_part_sizes,
    render_epic_details,
    render_pr_target,
    render_platform_notices,
)
from agentic_runner.handoff import DEFAULT_PRODUCE, build_handoff_instruction

from agentic_runner.verdict import VERDICT_INSTRUCTION
from tests.conftest import Recorder, card_job
from tests.test_executor_handoff import FakeHandoffClaude, stream_turn

HANDOFF_INSTRUCTION = build_handoff_instruction(DEFAULT_PRODUCE)

# The context the backend composed and rendered for a step (epic 04edd5a0, D11): the runner injects it as it is.
CONTEXT = "## Contexto recebido\n\n### Resumo\nPlano pronto\n\n### Decisões\n- JWT\n\n### Riscos\n- Prazo"
EPIC = {"title": "Auth", "feature_branch": "epic/e-1-auth", "decisions": [{"key": "D1", "title": "Tokens"}]}
# What the epic block renders as (platform part, always sent) and (optional part, `read.epic`): epic 04edd5a0, D8.
PR_TARGET = "Seu PR aponta para a feature branch `epic/e-1-auth`."
EPIC_DETAILS = "## Épico: Auth\nEste card faz parte do épico.\nDecisões técnicas que este card implementa:\n- D1: Tokens"
NOTICES = [{"kind": "merge_conflict", "text": "O merge do PR teve conflito. Resolva."}]
NOTICES_TEXT = "## Avisos da plataforma\n- O merge do PR teve conflito. Resolva."
NO_EPIC_MANIFEST = {"schema_version": 1, "read": {"card": True, "epic": False}}


def frozen_build_card_prompt(
    job: dict[str, Any], step: dict[str, Any], context: str | None, warnings: list[dict[str, str]]
) -> str:
    """The prompt as the agent reads it, fixed part first (epic 1cc2aba3, D10): a frozen copy, so measuring the parts
    can never change what the agent receives."""
    fixed = [step.get("prompt") or f"You are {step['name']}."]
    if step.get("can_write"):
        fixed.append(WRITE_AGENT_INSTRUCTION)
    if step.get("produces"):
        fixed.append(HANDOFF_INSTRUCTION)
    fixed.append(VERDICT_INSTRUCTION)
    card_line = ""
    if job.get("card_key"):
        card_line = f"Card: {job['card_key']}"
        if job.get("github_issue_number"):
            card_line += f" · Issue: #{job['github_issue_number']}"
    variable = [
        f"## Task: {job['title']}",
        card_line,
        job.get("description") or "",
        f"Work on git branch `{job['branch_name']}`.",
    ]
    if job.get("epic"):
        variable.append(PR_TARGET)
        if (step.get("context_manifest") or {}).get("read", {}).get("epic", True):
            variable.append(EPIC_DETAILS)
    if step.get("skills"):
        variable.append("Allowed skills: " + ", ".join(step["skills"]))
    if context:
        variable.append(context)
    if step.get("platform_notices"):
        variable.append(NOTICES_TEXT)
    return "\n\n".join(p for p in [*fixed, *variable] if p)


CASES: dict[str, dict[str, Any]] = {
    "minimal": {"specs": [{"name": "Dev"}]},
    "full": {
        "specs": [{"name": "Dev", "prompt": "Be careful.", "can_write": True, "skills": ["a", "b"]}, {"name": "Rev"}],
        "extra": {"epic": EPIC, "produce_handoff": True, "board_name": "Kanban"},
        "context": CONTEXT,
    },
    "no description": {"specs": [{"name": "Dev"}], "extra": {"description": ""}},
    "long context": {"specs": [{"name": "Dev"}], "context": "## Contexto recebido\n" + "x" * 150_000},
}


@pytest.mark.parametrize("name", CASES)
def test_prompt_is_identical_to_the_frozen_reference(name: str) -> None:
    case = CASES[name]
    job = card_job(case["specs"], **case.get("extra", {}))
    for step in job["steps"]:
        frozen_warnings: list[dict[str, str]] = []
        warnings: list[dict[str, str]] = []
        expected = frozen_build_card_prompt(job, step, case.get("context"), frozen_warnings)
        assert build_card_prompt(job, step, case.get("context"), warnings).joined() == expected
        assert warnings == frozen_warnings


def sizes_of(job: dict[str, Any], step: dict[str, Any], context: str | None = None) -> dict[str, int]:
    return prompt_part_sizes(build_card_prompt_parts(job, step, context, []))


def test_parts_without_epic_nor_context_are_zero() -> None:
    job = card_job([{"name": "Dev", "prompt": "abc"}])
    step = job["steps"][0]
    sizes = sizes_of(job, step)
    assert list(sizes) == list(PROMPT_PART_NAMES)
    assert sizes["agent"] == 3
    assert sizes["epic"] == sizes["context"] == sizes["platform_notices"] == 0
    # Title heading, description and branch line, with no separator between them.
    assert sizes["card"] == len("## Task: Setup") + len("Do it") + len(
        "Work on git branch `feature/abc-setup`."
    )
    assert sizes["instructions"] == len(VERDICT_INSTRUCTION)


def test_the_card_key_line_counts_in_the_card_part_and_is_sent_even_without_the_card_read() -> None:
    manifest = {"read": {"card": False}}
    job = card_job([{"name": "Dev", "prompt": "abc", "context_manifest": manifest}], card_key="AD-500", github_issue_number=7)
    step = job["steps"][0]
    sizes = sizes_of(job, step)
    assert sizes["card"] == len("## Task: Setup") + len("Card: AD-500 · Issue: #7") + len("Do it") + len(
        "Work on git branch `feature/abc-setup`."
    )
    assert build_card_prompt(job, step).joined() == frozen_build_card_prompt(job, step, None, [])


def test_each_part_counts_its_own_text_without_separators() -> None:
    job = card_job(
        [{"name": "Dev", "prompt": "abc", "can_write": True, "skills": ["x", "y"]}],
        epic=EPIC, produce_handoff=True,
    )
    step = job["steps"][0]
    sizes = sizes_of(job, step, CONTEXT)
    assert sizes["epic"] == len(EPIC_DETAILS)
    assert sizes["card"] == len("## Task: Setup") + len("Do it") + len(
        "Work on git branch `feature/abc-setup`."
    ) + len(PR_TARGET)
    assert sizes["context"] == len(CONTEXT)
    assert sizes["platform_notices"] == 0
    assert sizes["instructions"] == (
        len(WRITE_AGENT_INSTRUCTION) + len("Allowed skills: x, y") + len(HANDOFF_INSTRUCTION) + len(VERDICT_INSTRUCTION)
    )
    total = sum(sizes.values())
    # The prompt joins its segments with "\n\n": the sizes are the prompt minus those separators.
    segments = build_card_prompt_parts(job, step, CONTEXT, [])
    assert len(build_card_prompt(job, step, CONTEXT).joined()) == total + 2 * (len(segments) - 1)


def test_a_long_context_counts_whole() -> None:
    case = CASES["long context"]
    built = card_job(case["specs"])
    sizes = sizes_of(built, built["steps"][0], case["context"])
    assert sizes["context"] == len(case["context"])


# ---------- what the runner reports with each attempt ----------

WIRE_KEYS = {"scheme", *PROMPT_PART_NAMES}
RATE_LIMITED = {"stderr": "API Error: 429 rate limit exceeded", "events": stream_turn("limit"), "exit_code": 1}
FALLBACK = {"model": "fallback-model", "title": "Fallback", "harness": "claude", "effort": None}


def prompt_sent(fake: FakeHandoffClaude, call: int) -> str:
    """What the agent received: the system prompt (the fixed part, D10), then the message."""
    received = fake.calls()[call]
    return "\n\n".join(p for p in (received.get("system_prompt"), str(received["prompt"])) if p)


async def test_usage_of_a_card_step_carries_the_sizes_of_the_prompt_parts(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = FakeHandoffClaude(tmp_path, monkeypatch, plan=[{"events": stream_turn("done")}])
    job = card_job([{"name": "Dev", "prompt": "abc", "skills": ["x"]}], epic=EPIC)
    rec = Recorder()
    await Executor(repo.parent, rec, agent_command=fake.command).run_card_job(job)

    run = rec.of("AGENT_RUN_FINISHED")[0]
    assert prompt_sent(fake, 0) == frozen_build_card_prompt(job, job["steps"][0], None, [])
    parts = run["usage"]["prompt_parts"]
    assert set(parts) == WIRE_KEYS
    assert parts["scheme"] == 2
    assert parts["agent"] == 3
    assert parts["epic"] == len(EPIC_DETAILS)
    assert parts["instructions"] == len("Allowed skills: x") + len(VERDICT_INSTRUCTION)
    assert parts["context"] == parts["platform_notices"] == 0


async def test_card_without_epic_reports_the_epic_part_as_zero(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = FakeHandoffClaude(tmp_path, monkeypatch, plan=[{"events": stream_turn("done")}])
    rec = Recorder()
    await Executor(repo.parent, rec, agent_command=fake.command).run_card_job(card_job([{"name": "Dev"}]))

    parts = rec.of("AGENT_RUN_FINISHED")[0]["usage"]["prompt_parts"]
    assert parts["epic"] == 0
    assert parts["card"] > 0


async def test_each_attempt_reports_its_own_parts_and_the_continuation_counts_as_instructions(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = FakeHandoffClaude(
        tmp_path, monkeypatch, plan=[RATE_LIMITED, {"events": stream_turn("done", session_id="sess-fb")}]
    )
    rec = Recorder()
    job = card_job([{"name": "Dev", "can_write": True, "model": "primary-model", "fallback": FALLBACK}])
    await Executor(repo.parent, rec, agent_command=fake.command).run_card_job(job)

    run = rec.of("AGENT_RUN_FINISHED")[0]
    assert run["fallback"]["status"] == "success"
    primary, fallback = run["primary_attempt"]["usage"]["prompt_parts"], run["usage"]["prompt_parts"]
    assert prompt_sent(fake, 1) == prompt_sent(fake, 0) + "\n\n" + FALLBACK_CONTINUATION_INSTRUCTION
    assert primary["instructions"] == len(WRITE_AGENT_INSTRUCTION) + len(VERDICT_INSTRUCTION)
    assert fallback["instructions"] == primary["instructions"] + len(FALLBACK_CONTINUATION_INSTRUCTION)
    assert {k: v for k, v in fallback.items() if k != "instructions"} == {
        k: v for k, v in primary.items() if k != "instructions"
    }


async def test_a_failure_measuring_the_parts_leaves_the_field_out_and_the_run_goes_on(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(_segments: Any) -> dict[str, int]:
        raise RuntimeError("simulated")

    monkeypatch.setattr(executor_module, "prompt_part_sizes", broken)
    fake = FakeHandoffClaude(tmp_path, monkeypatch, plan=[{"events": stream_turn("done")}])
    job = card_job([{"name": "Dev"}])
    rec = Recorder()
    await Executor(repo.parent, rec, agent_command=fake.command).run_card_job(job)

    run = rec.of("AGENT_RUN_FINISHED")[0]
    assert run["status"] == "success"
    assert "prompt_parts" not in run["usage"]
    assert prompt_sent(fake, 0) == frozen_build_card_prompt(job, job["steps"][0], None, [])
    assert rec.of("JOB_FINISHED")[0]["status"] == "success"



def test_the_pr_target_is_sent_even_when_the_manifest_turns_the_epic_off() -> None:
    job = card_job([{"name": "Dev", "context_manifest": NO_EPIC_MANIFEST}], epic=EPIC)
    step = job["steps"][0]
    text = build_card_prompt(job, step).joined()
    assert PR_TARGET in text and "## Task: Setup" in text and "Work on git branch `feature/abc-setup`" in text
    assert VERDICT_INSTRUCTION in text
    assert "## Épico" not in text and "D1: Tokens" not in text
    assert sizes_of(job, step)["epic"] == 0


def test_a_card_of_a_repository_without_the_feature_branch_targets_its_base_branch() -> None:
    assert render_pr_target({"title": "Auth", "feature_branch": None}, "develop") == (
        "O repositório deste card não tem a feature branch do épico: seu PR aponta para a branch base `develop`."
    )
    assert render_epic_details(EPIC) == EPIC_DETAILS


def test_platform_notices_go_in_the_platform_notices_part_after_the_context() -> None:
    job = card_job([{"name": "Dev", "platform_notices": NOTICES, "context_manifest": NO_EPIC_MANIFEST}])
    step = job["steps"][0]
    plain = {k: v for k, v in step.items() if k != "platform_notices"}
    assert render_platform_notices(NOTICES) == NOTICES_TEXT and render_platform_notices([]) == ""
    text = build_card_prompt(job, step, CONTEXT).joined()
    assert text.endswith(CONTEXT + "\n\n" + NOTICES_TEXT)
    assert sizes_of(job, step, CONTEXT)["instructions"] == len(VERDICT_INSTRUCTION)
    assert sizes_of(job, step, CONTEXT)["platform_notices"] == len(NOTICES_TEXT)
    assert sizes_of(job, step, CONTEXT)["context"] == len(CONTEXT)  # the notice is not part of the context text
    assert NOTICES_TEXT not in build_card_prompt(job, plain, CONTEXT).joined()


def test_injected_prompt_text_is_neutral_and_omits_gh_pr_create() -> None:
    """Issue #683: no platform/runner-injected text mentions column, next column, other agent or `gh pr create`."""
    job = card_job(
        [{"name": "Dev", "prompt": "Be Dev.", "can_write": True}],
        column="c_1a2b3c4d",
        column_name="Spec review",
        board_name="Speckit",
        produce_handoff=True,
    )
    step = job["steps"][0]
    injected = "\n\n".join(
        [
            WRITE_AGENT_INSTRUCTION,
            HANDOFF_INSTRUCTION,
            VERDICT_INSTRUCTION,
            build_card_prompt(job, step, CONTEXT).joined(),
        ]
    ).lower()
    for forbidden in ("column", "coluna", "next column", "próxima coluna", "other agent", "outro agente", "gh pr create"):
        assert forbidden not in injected, f"Texto injetado cita '{forbidden}'"
    assert "spec review" not in injected
    assert "speckit" not in injected
