"""Ready-made agents: the PR writer preset (feature 027, US7, research R12) and the default epic agents'
instructions (feature 030, contracts/agent-prompts.md)."""

import pytest
from fastapi.testclient import TestClient

from app.services.agent_presets import CARD_GENERATOR, CARD_PLANNER, PR_WRITER, TECHNICAL_ARCHITECT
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


def test_pr_writer_reads_the_card_and_every_default_field_and_produces_nothing(client: TestClient) -> None:
    project = make_project(client)
    agent = client.post(f"/api/v1/projects/{project['id']}/agents/presets/pr-writer").json()
    manifest = agent["context_manifest"]
    assert manifest["produce"] is None
    assert (manifest["read"]["card"], manifest["read"]["epic"]) == (True, False)
    assert manifest["read"]["default_fields"] == ["summary", "decisions", "pending", "risks", "refs"]
    assert manifest["read"]["extras"] == ["verificacao_negativa", "como_testar"]


def test_planner_delivers_the_plan_only_as_extras() -> None:
    assert CARD_PLANNER.can_write is False
    produce = CARD_PLANNER.context_manifest.produce if CARD_PLANNER.context_manifest else None
    assert produce is not None
    assert [(e.key, e.max_chars) for e in produce.extras] == [("estrategia", 6000), ("pontos_de_atencao", 2000)]
    # The plan is never a file: the prompt says so and sends the plan to the extras.
    assert "Não crie arquivo de plano" in CARD_PLANNER.prompt
    assert "`estrategia`" in CARD_PLANNER.prompt and "`pontos_de_atencao`" in CARD_PLANNER.prompt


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
    for passage in (
        '"recommended": true',
        "requirement_refs",
        "repositories",
        "cross_cutting",
        "impacts",
        '"type": "decisions"',
        "cite em `repositories` os repositórios que a decisão altera; deixe vazio só em decisão conceitual".capitalize(),
    ):
        assert passage in TECHNICAL_ARCHITECT.prompt
    assert TECHNICAL_ARCHITECT.can_write is False and TECHNICAL_ARCHITECT.command is None


@pytest.mark.parametrize(("rule", "passage"), CARD_RULES.items())
def test_card_generator_prompt_has_the_rule(rule: str, passage: str) -> None:
    assert passage in CARD_GENERATOR.prompt, rule


def test_card_generator_prompt_has_the_card_sections() -> None:
    for passage in ("## Objetivo", "## Escopo", "## Dependências", "Fora do escopo", "## Repositório do card", "`repository`"):
        assert passage in CARD_GENERATOR.prompt
    assert CARD_GENERATOR.can_write is False and CARD_GENERATOR.command is None


def test_pr_writer_preset_reuses_compatible_global_agent(client: TestClient) -> None:
    proj_a = make_project(client, name="A")
    proj_b = make_project(client, name="B")
    global_pr = make_agent(
        client, proj_a["id"], name="PR writer", prompt="global pr", can_write=True, command=None, is_global=True
    )

    resp = client.post(f"/api/v1/projects/{proj_b['id']}/agents/presets/pr-writer")
    assert resp.status_code == 200, resp.text
    agent = resp.json()
    assert (agent["id"], agent["is_global"], agent["prompt"]) == (global_pr["id"], True, "global pr")

    listed = client.get(f"/api/v1/projects/{proj_b['id']}/agents").json()
    assert [a for a in listed if a["name"] == "PR writer" and not a["is_global"]] == []


def test_pr_writer_preset_prefers_local_over_global(client: TestClient) -> None:
    proj_a = make_project(client, name="A")
    proj_b = make_project(client, name="B")
    make_agent(client, proj_a["id"], name="PR writer", prompt="global pr", can_write=True, is_global=True)
    local_pr = make_agent(client, proj_b["id"], name="PR writer", prompt="local pr", can_write=False)

    resp = client.post(f"/api/v1/projects/{proj_b['id']}/agents/presets/pr-writer")
    assert resp.status_code == 200, resp.text
    agent = resp.json()
    assert (agent["id"], agent["is_global"], agent["prompt"]) == (local_pr["id"], False, "local pr")


@pytest.mark.parametrize(
    "overrides",
    [{"can_write": False}, {"can_write": True, "command": "custom-pr"}],
)
def test_pr_writer_preset_ignores_incompatible_global_and_creates_local(
    client: TestClient, overrides: dict[str, object]
) -> None:
    proj_a = make_project(client, name="A")
    proj_b = make_project(client, name="B")
    global_pr = make_agent(client, proj_a["id"], name="PR writer", is_global=True, **overrides)

    resp = client.post(f"/api/v1/projects/{proj_b['id']}/agents/presets/pr-writer")
    assert resp.status_code == 200, resp.text
    agent = resp.json()
    assert agent["id"] != global_pr["id"]
    assert (agent["name"], agent["is_global"], agent["can_write"], agent["command"], agent["prompt"]) == (
        "PR writer",
        False,
        True,
        None,
        PR_WRITER.prompt,
    )
