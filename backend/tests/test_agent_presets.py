"""Ready-made agents: the PR writer preset (feature 027, US7, research R12) and the default epic agents'
instructions (feature 030, contracts/agent-prompts.md)."""

import pytest
from fastapi.testclient import TestClient

from app.services.agent_presets import CARD_GENERATOR, PR_WRITER, TECHNICAL_ARCHITECT
from tests.conftest import default_board, make_agent, make_project


def test_creates_the_pr_writer_once(client: TestClient) -> None:
    project = make_project(client)
    url = f"/api/v1/projects/{project['id']}/agents/presets/pr-writer"
    first = client.post(url)
    assert first.status_code == 200, first.text
    agent = first.json()
    assert (agent["name"], agent["can_write"], agent["effort"], agent["prompt"]) == (
        "PR writer",
        True,
        None,
        PR_WRITER.prompt,
    )
    again = client.post(url).json()
    assert again["id"] == agent["id"]
    names = [a["name"] for a in client.get(f"/api/v1/projects/{project['id']}/agents").json()]
    assert names.count("PR writer") == 1


def test_keeps_the_users_agent_of_the_same_name(client: TestClient) -> None:
    project = make_project(client)
    own = make_agent(client, project["id"], name="PR writer", prompt="mine")
    agent = client.post(f"/api/v1/projects/{project['id']}/agents/presets/pr-writer").json()
    assert (agent["id"], agent["prompt"]) == (own["id"], "mine")


def test_does_not_touch_pipelines(client: TestClient) -> None:
    project = make_project(client)
    board = default_board(client, project["id"])
    before = client.get(f"/api/v1/boards/{board['id']}/pipeline").json()
    client.post(f"/api/v1/projects/{project['id']}/agents/presets/pr-writer")
    assert client.get(f"/api/v1/boards/{board['id']}/pipeline").json() == before


# ---------- default epic agents (feature 030) ----------

# One key passage per rule of contracts/agent-prompts.md.
TECHNICAL_RULES = {
    "T1": "nunca altere arquivos",
    "T2": "primeira resposta",
    "T3": "decisão dele",
    "T4": "2 a 4 opções",
    "T5": "tradeoffs",
    "T6": "## Contexto",
    "T7": "não cobertos",
    "T8": "fora do escopo",
    "T9": '"type": "questions"',
}
CARD_RULES = {
    "C1": "nunca altere arquivos",
    "C2": "única execução",
    "C3": "fatia vertical",
    "C4": "só de testes",
    "C5": "mesma área",
    "C6": "## Critérios de aceite",
    "C7": "decision_keys",
    "C8": "ordem de execução",
    "C9": "pelo menos um card",
    "C10": "sem número mínimo",
    "C11": "não repita",
    "C12": "envelope `cards`",
}


@pytest.mark.parametrize(("rule", "passage"), TECHNICAL_RULES.items())
def test_technical_architect_prompt_has_the_rule(rule: str, passage: str) -> None:
    assert passage in TECHNICAL_ARCHITECT.prompt, rule


def test_technical_architect_prompt_keeps_the_envelope_fields() -> None:
    for passage in ('"recommended": true', "requirement_refs", "cross_cutting", "impacts", '"type": "decisions"'):
        assert passage in TECHNICAL_ARCHITECT.prompt
    assert TECHNICAL_ARCHITECT.can_write is False and TECHNICAL_ARCHITECT.command is None


@pytest.mark.parametrize(("rule", "passage"), CARD_RULES.items())
def test_card_generator_prompt_has_the_rule(rule: str, passage: str) -> None:
    assert passage in CARD_GENERATOR.prompt, rule


def test_card_generator_prompt_has_the_card_sections() -> None:
    for passage in ("## Objetivo", "## Escopo", "## Dependências", "Fora do escopo"):
        assert passage in CARD_GENERATOR.prompt
    assert CARD_GENERATOR.can_write is False and CARD_GENERATOR.command is None
