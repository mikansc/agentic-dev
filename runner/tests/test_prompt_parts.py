"""Sizes of the card prompt's parts (epic f8e061c6, D8): the prompt stays byte for byte the same and each part is
measured with the fixed delimitation `scheme: 1`."""

from typing import Any

import pytest

from agentic_runner.executor import (
    MAX_CHAIN_CHARS,
    PROMPT_PART_NAMES,
    WRITE_AGENT_INSTRUCTION,
    build_card_prompt,
    build_card_prompt_parts,
    column_label,
    is_last_step,
    prompt_part_sizes,
    render_epic_context,
    truncate_section,
)
from agentic_runner.handoff import HANDOFF_INSTRUCTION, render_handoff
from agentic_runner.verdict import VERDICT_INSTRUCTION
from tests.conftest import card_job

HANDOFF = {
    "column_key": "todo",
    "column_name": "To Do",
    "content": {"summary": "Plano pronto", "decisions": ["JWT"], "pending": [], "risks": ["Prazo"]},
}
EPIC = {"title": "Auth", "feature_branch": "epic/e-1-auth", "decisions": [{"key": "D1", "title": "Tokens"}]}


def frozen_build_card_prompt(
    job: dict[str, Any], step: dict[str, Any], chained: str | None, warnings: list[dict[str, str]]
) -> str:
    """The prompt as `build_card_prompt` assembled it before it was split into parts: a frozen copy, so the split can
    never change what the agent receives."""
    board = f", board: {job['board_name']}" if job.get("board_name") else ""
    parts = [
        step.get("prompt") or f"You are {step['name']}.",
        f"## Task: {job['title']}",
        job.get("description") or "",
        f"Work on git branch `{job['branch_name']}` (Kanban column: {column_label(job)}{board}).",
    ]
    if job.get("epic"):
        parts.append(render_epic_context(job["epic"], job["base_branch"]))
    if step.get("can_write"):
        parts.append(WRITE_AGENT_INSTRUCTION)
    if step.get("skills"):
        parts.append("Allowed skills: " + ", ".join(step["skills"]))
    if job.get("handoff") and step["step_index"] == 0:
        parts.append(truncate_section(render_handoff(job["handoff"]), warnings, "handoff_truncated", "Handoff"))
    if chained is not None:
        parts.append(f"## Output of the previous agent\n{chained}")
    if job.get("produce_handoff") and is_last_step(job, step):
        parts.append(HANDOFF_INSTRUCTION)
    parts.append(VERDICT_INSTRUCTION)
    return "\n\n".join(p for p in parts if p)


CASES: dict[str, dict[str, Any]] = {
    "minimal": {"specs": [{"name": "Dev"}]},
    "full": {
        "specs": [{"name": "Dev", "prompt": "Be careful.", "can_write": True, "skills": ["a", "b"]}, {"name": "Rev"}],
        "extra": {"epic": EPIC, "handoff": HANDOFF, "produce_handoff": True, "board_name": "Kanban"},
        "chained": "previous answer",
    },
    "no description": {"specs": [{"name": "Dev"}], "extra": {"description": ""}},
    "long handoff": {"specs": [{"name": "Dev"}], "extra": {"handoff": {**HANDOFF, "content": {
        "summary": "x" * (MAX_CHAIN_CHARS + 10), "decisions": [], "pending": [], "risks": []}}}},
}


@pytest.mark.parametrize("name", CASES)
def test_prompt_is_identical_to_the_frozen_reference(name: str) -> None:
    case = CASES[name]
    job = card_job(case["specs"], **case.get("extra", {}))
    for step in job["steps"]:
        frozen_warnings: list[dict[str, str]] = []
        warnings: list[dict[str, str]] = []
        expected = frozen_build_card_prompt(job, step, case.get("chained"), frozen_warnings)
        assert build_card_prompt(job, step, case.get("chained"), warnings) == expected
        assert warnings == frozen_warnings


def sizes_of(job: dict[str, Any], step: dict[str, Any], chained: str | None = None) -> dict[str, int]:
    return prompt_part_sizes(build_card_prompt_parts(job, step, chained, []))


def test_parts_without_epic_nor_handoff_nor_chain_are_zero() -> None:
    job = card_job([{"name": "Dev", "prompt": "abc"}])
    step = job["steps"][0]
    sizes = sizes_of(job, step)
    assert list(sizes) == list(PROMPT_PART_NAMES)
    assert sizes["agent"] == 3
    assert sizes["epic"] == sizes["handoff"] == sizes["chained"] == 0
    # Title heading, description and branch line, with no separator between them.
    assert sizes["card"] == len("## Task: Setup") + len("Do it") + len(
        "Work on git branch `feature/abc-setup` (Kanban column: doing)."
    )
    assert sizes["instructions"] == len(VERDICT_INSTRUCTION)


def test_each_part_counts_its_own_text_without_separators() -> None:
    job = card_job(
        [{"name": "Dev", "prompt": "abc", "can_write": True, "skills": ["x", "y"]}],
        epic=EPIC, handoff=HANDOFF, produce_handoff=True,
    )
    step = job["steps"][0]
    sizes = sizes_of(job, step, "out")
    assert sizes["epic"] == len(render_epic_context(EPIC, "main"))
    assert sizes["handoff"] == len(render_handoff(HANDOFF))
    assert sizes["chained"] == len("## Output of the previous agent\nout")
    assert sizes["instructions"] == (
        len(WRITE_AGENT_INSTRUCTION) + len("Allowed skills: x, y") + len(HANDOFF_INSTRUCTION) + len(VERDICT_INSTRUCTION)
    )
    total = sum(sizes.values())
    # The prompt joins its segments with "\n\n": the sizes are the prompt minus those separators.
    segments = build_card_prompt_parts(job, step, "out", [])
    assert len(build_card_prompt(job, step, "out")) == total + 2 * (len(segments) - 1)


def test_truncated_handoff_counts_what_is_sent() -> None:
    job = CASES["long handoff"]
    built = card_job(job["specs"], **job["extra"])
    sizes = sizes_of(built, built["steps"][0])
    assert sizes["handoff"] == MAX_CHAIN_CHARS
