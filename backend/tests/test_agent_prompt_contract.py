"""Contrato dos prompts de agente (issue #682): todo prompt tem `## Entrada` e `## Saída` e é autossuficiente, sem
citar outro agente, coluna, posição ou "etapa anterior". Vale para os presets, o Discover padrão, os prompts do seed e
os agentes que o seed grava; nenhum deles lê `read.source = previous_step`."""

import asyncio
import re

import pytest
from sqlalchemy import select

import app.seed as seed_module
from app.core.database import db
from app.models import Agent
from app.services.agent_presets import CARD_GENERATOR, CARD_PLANNER, PR_WRITER, TECHNICAL_ARCHITECT
from app.services.discover_defaults import DEFAULT_DISCOVER_AGENT
from tests.test_seed import fresh_database, run_seed  # noqa: F401  (fixture reused)

AGENT_NAMES = (
    "Discover",
    "Arquiteto técnico",
    "Gerador de cards",
    "Planejador",
    "Implementador",
    "Revisor",
    "Desenvolvedor",
    "Orquestrador",
    "Curador",
    "PR writer",
)
# Position and flow expressions that tie a prompt to the board layout; `coluna` is forbidden on its own.
POSITION_TERMS = (
    r"colunas?",
    r"etapa anterior",
    r"etapa seguinte",
    r"pr[óo]xima etapa",
    r"pr[óo]ximo agente",
    r"agente anterior",
    r"agente seguinte",
    r"primeira etapa",
    r"[úu]ltima etapa",
    r"posi[çc](?:ão|ões|ao|oes)",
)

PROMPTS = {
    "PR_WRITER": (PR_WRITER.name, PR_WRITER.prompt),
    "CARD_PLANNER": (CARD_PLANNER.name, CARD_PLANNER.prompt),
    "TECHNICAL_ARCHITECT": (TECHNICAL_ARCHITECT.name, TECHNICAL_ARCHITECT.prompt),
    "CARD_GENERATOR": (CARD_GENERATOR.name, CARD_GENERATOR.prompt),
    "DISCOVER": (DEFAULT_DISCOVER_AGENT.name, DEFAULT_DISCOVER_AGENT.prompt),
    "IMPLEMENTER": ("Implementador", seed_module._IMPLEMENTER_PROMPT),
    "REVIEWER": ("Revisor", seed_module._REVIEWER_PROMPT),
}


def contract_violations(name: str, prompt: str) -> list[str]:
    """What breaks the contract in a prompt of the agent called `name`."""
    problems = [f"falta a seção {h}" for h in ("## Entrada", "## Saída") if not re.search(rf"^{h}\s*$", prompt, re.M)]
    own = name.lower()
    others = [n for n in AGENT_NAMES if n.lower() not in own and own not in n.lower()]
    for term in (*(re.escape(n) for n in others), *POSITION_TERMS):
        match = re.search(rf"\b{term}\b", prompt, re.I)
        if match:
            problems.append(f"cita «{match.group(0)}»")
    return problems


@pytest.mark.parametrize("key", PROMPTS)
def test_prompt_has_entrada_and_saida_and_is_self_sufficient(key: str) -> None:
    name, prompt = PROMPTS[key]
    assert contract_violations(name, prompt) == []


@pytest.mark.parametrize(
    ("prompt", "expected"),
    [
        ("## Entrada\nx\n## Saída\ny", []),
        ("## Entrada\nLeia o handoff da coluna anterior.\n## Saída\ny", ["cita «coluna»"]),
        ("## Entrada\nLeia as colunas do quadro.\n## Saída\ny", ["cita «colunas»"]),
        ("## Entrada\nConsidere as posições dos cards.\n## Saída\ny", ["cita «posições»"]),
        ("## Entrada\nx\nO Planejador entrega o plano.\n## Saída\ny", ["cita «Planejador»"]),
        ("## Entrada\nx", ["falta a seção ## Saída"]),
        ("Sem seções.", ["falta a seção ## Entrada", "falta a seção ## Saída"]),
    ],
)
def test_the_checker_catches_each_violation(prompt: str, expected: list[str]) -> None:
    assert contract_violations("Implementador", prompt) == expected


def test_own_name_is_allowed() -> None:
    assert contract_violations("Revisor", "## Entrada\nVocê é o Revisor.\n## Saída\ny") == []


def test_every_seeded_agent_follows_the_contract_and_never_reads_the_previous_step(fresh_database: str) -> None:  # noqa: F811
    run_seed(fresh_database)

    async def load() -> list[Agent]:
        async with db.session() as session:
            return list((await session.scalars(select(Agent))).all())

    agents = asyncio.run(load())
    assert agents
    for agent in agents:
        assert contract_violations(agent.name, agent.prompt) == [], agent.name
        manifest = agent.context_manifest or {}
        read = manifest.get("read") or {}
        assert read.get("source", "all_producers") != "previous_step", agent.name
