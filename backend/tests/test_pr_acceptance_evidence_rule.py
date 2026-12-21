"""Regression test for issue #420: evidence required by a card's acceptance criteria is a PR
deliverable and must appear in the PR body or a comment, never only under `.agentic-tmp/`."""

import asyncio
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.database import db
from app.models import Agent
from app.seed import seed_database
from tests.conftest import make_project, reset_database

REPO_ROOT = Path(__file__).resolve().parents[2]


def assert_evidence_rule(text: str, surface: str) -> None:
    lowered = text.lower()
    required = {
        "evidence": ("evid",),
        "acceptance criteria": ("critério", "aceite"),
        "publication location": ("corpo", "coment"),
        "not .agentic-tmp": (".agentic-tmp",),
    }
    missing = [
        label
        for label, alternatives in required.items()
        if not all(term in lowered for term in alternatives)
    ]
    assert not missing, f"{surface} does not state the PR acceptance-evidence rule (missing: {missing})"


def test_docs_state_required_acceptance_evidence_is_a_pr_deliverable() -> None:
    docs = "\n".join(
        (REPO_ROOT / relative).read_text(encoding="utf-8")
        for relative in ("AGENTS.md", ".agents/rules/docs-contracts.md")
    )
    assert_evidence_rule(docs, "AGENTS.md / .agents/rules/docs-contracts.md")


def test_pr_writer_preset_prompt_requires_publishing_acceptance_evidence(client: TestClient) -> None:
    project = make_project(client)
    response = client.post(f"/api/v1/projects/{project['id']}/agents/presets/pr-writer")
    assert response.status_code == 200, response.text
    assert_evidence_rule(response.json()["prompt"], "PR writer preset prompt")


def test_seeded_review_and_implementation_prompts_require_publishing_acceptance_evidence(
    database_url: str,
) -> None:
    reset_database(database_url)

    async def seed() -> None:
        await seed_database(db.session, database_url=database_url)

    asyncio.run(seed())

    async def prompts() -> dict[str, str]:
        async with db.session() as session:
            rows = await session.scalars(
                select(Agent).where(Agent.name.in_(("Implementador", "Revisor")))
            )
            return {agent.name: agent.prompt for agent in rows}

    found = asyncio.run(prompts())
    assert set(found) == {"Implementador", "Revisor"}
    for name, prompt in found.items():
        assert_evidence_rule(prompt, f"seeded {name} prompt")
