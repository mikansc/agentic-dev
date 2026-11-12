"""Column handoff in card jobs (feature 027, contracts/runner-protocol.md)."""

import json
import shlex
from pathlib import Path
from typing import Any

from agentic_runner.executor import MAX_CHAIN_CHARS, Executor, build_card_prompt
from agentic_runner.handoff import HANDOFF_INSTRUCTION
from tests.conftest import Recorder, card_job

CONTENT = {"summary": "Built the login", "decisions": ["JWT"], "pending": ["tests"], "risks": []}
HANDOFF = {"column_key": "doing", "column_name": "Doing", "version": 2, "content": CONTENT}


def emits(content: dict[str, Any]) -> str:
    return "printf '%s' " + shlex.quote("Done.\n<handoff>" + json.dumps(content) + "</handoff>")


def count_in_prompt(text: str) -> str:
    return f'echo "$AGENTIC_PROMPT" | grep -c {shlex.quote(text)} || true'


def test_instruction_only_for_the_last_step_of_a_producing_column() -> None:
    job = card_job([{"name": "A"}, {"name": "B"}], produce_handoff=True)
    first, last = job["steps"]
    assert HANDOFF_INSTRUCTION not in build_card_prompt(job, first)
    assert build_card_prompt(job, last).endswith(HANDOFF_INSTRUCTION)


def test_consumed_handoff_only_for_step_zero() -> None:
    job = card_job([{"name": "A"}, {"name": "B"}], handoff=HANDOFF)
    first, second = job["steps"]
    assert "## Handoff da coluna Doing" in build_card_prompt(job, first)
    assert "### Decisões\n- JWT" in build_card_prompt(job, first)
    assert "Handoff da coluna" not in build_card_prompt(job, second)


def test_columns_without_handoff_keep_the_same_prompt() -> None:
    job = card_job([{"name": "A"}])
    plain = build_card_prompt(job, job["steps"][0])
    flagged = card_job([{"name": "A"}], produce_handoff=False, handoff=None)
    assert build_card_prompt(flagged, flagged["steps"][0]) == plain
    assert "Handoff" not in plain


async def test_valid_block_is_reported_on_the_last_step(repo: Path) -> None:
    rec = Recorder()
    await Executor(repo.parent, rec).run_card_job(
        card_job(
            [{"name": "A", "command": count_in_prompt("<handoff>")}, {"name": "B", "command": emits(CONTENT)}],
            produce_handoff=True,
        )
    )
    first, last = rec.of("AGENT_RUN_FINISHED")
    assert first["output"] == "0" and "handoff" not in first
    assert last["status"] == "success" and last["handoff"] == CONTENT
    assert rec.of("JOB_FINISHED")[0]["status"] == "success"


async def test_missing_block_fails_the_step_and_keeps_its_answer(repo: Path) -> None:
    rec = Recorder()
    await Executor(repo.parent, rec).run_card_job(card_job([{"name": "A", "command": "echo all done"}], produce_handoff=True))
    run = rec.of("AGENT_RUN_FINISHED")[0]
    assert run["status"] == "failed"
    assert run["error"] == "Invalid handoff: missing <handoff> block"
    assert run["output"] == "all done"
    assert "handoff" not in run
    assert rec.of("JOB_FINISHED")[0]["status"] == "failed"


async def test_invalid_block_names_the_field(repo: Path) -> None:
    rec = Recorder()
    await Executor(repo.parent, rec).run_card_job(
        card_job([{"name": "A", "command": emits({**CONTENT, "risks": "none"})}], produce_handoff=True)
    )
    assert rec.of("AGENT_RUN_FINISHED")[0]["error"] == "Invalid handoff: field 'risks' missing or invalid"


async def test_non_producing_column_ignores_blocks(repo: Path) -> None:
    rec = Recorder()
    await Executor(repo.parent, rec).run_card_job(card_job([{"name": "A", "command": "echo no block"}]))
    run = rec.of("AGENT_RUN_FINISHED")[0]
    assert run["status"] == "success" and "handoff" not in run


async def test_first_agent_receives_the_handoff_section(repo: Path) -> None:
    rec = Recorder()
    await Executor(repo.parent, rec).run_card_job(
        card_job(
            [
                {"name": "A", "command": count_in_prompt("Handoff da coluna Doing")},
                {"name": "B", "command": count_in_prompt("Handoff da coluna Doing")},
            ],
            handoff=HANDOFF,
        )
    )
    assert [r["output"] for r in rec.of("AGENT_RUN_FINISHED")] == ["1", "0"]


async def test_long_handoff_is_truncated_with_warning(repo: Path) -> None:
    rec = Recorder()
    big = {**HANDOFF, "content": {**CONTENT, "summary": "x" * (MAX_CHAIN_CHARS + 10)}}
    await Executor(repo.parent, rec).run_card_job(card_job([{"name": "A", "command": "echo ok"}], handoff=big))
    run = rec.of("AGENT_RUN_FINISHED")[0]
    assert run["status"] == "success"
    assert [w["code"] for w in run["warnings"]] == ["handoff_truncated"]
