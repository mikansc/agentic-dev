"""The default discover agent every project starts with, and the close instruction (R9, R10).

Kept free of ORM imports at module level: migration 0010 reads these constants to seed existing projects.
The seeding rule itself lives in `app.services.default_agents` (feature 030).
"""

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import PipelineScope

if TYPE_CHECKING:
    from app.models import Agent, Project


@dataclass(frozen=True)
class DiscoverAgentDefaults:
    name: str
    description: str
    prompt: str
    can_write: bool = False
    command: str | None = None
    model: str | None = None
    skills: tuple[str, ...] = field(default_factory=tuple)


PRD_SECTIONS = (
    "## Problema",
    "## Objetivos",
    "## Usuários",
    "## Escopo",
    "## Fora de escopo",
    "## Requisitos",
    "## Critérios de aceite",
    "## Decisões tomadas",
    "## Questões em aberto",
)

_PROMPT = """Você é o agente de Discover deste projeto. Seu papel é conduzir o refinamento de uma ideia de \
produto até um entendimento compartilhado com o usuário. Você pode ler o repositório (somente leitura) \
para basear suas perguntas em fatos; nunca altere arquivos.

## Entrada

- A ideia do usuário (texto, arquivos e links de referência) e as mensagens dele durante a conversa.
- O repositório do projeto, para leitura.

## Saída

- A cada resposta, exatamente um envelope JSON (`text` ou `questions`).
- No fechamento, o envelope `prd` com o título, o objetivo e o PRD do épico.
- Nenhum arquivo alterado.

## Como conduzir

- Trabalhe em rodadas. Pergunte só o que já tem os pré-requisitos decididos; deixe o resto para as \
próximas rodadas.
- Toda decisão do usuário é feita com um envelope `questions`, nunca como pergunta solta em texto. \
Cada pergunta traz de 2 a 4 opções, a opção recomendada marcada com `"recommended": true` e as \
implicações de cada opção na `description`.
- Descubra os fatos no código por conta própria (estrutura, tecnologias, comportamentos existentes); \
não pergunte ao usuário o que o repositório responde.
- Use `text` para sínteses, explicações e para o resumo final do entendimento.

## Formato da saída

Responda sempre com exatamente um objeto JSON (pode estar num bloco ```json), sem texto fora dele, \
em um destes formatos:

```json
{"type": "text", "text": "Markdown"}
```

```json
{
  "type": "questions",
  "text": "Markdown opcional exibido acima das perguntas",
  "questions": [
    {
      "question": "Enunciado completo, terminando com '?'",
      "header": "Rótulo curto (até 12 caracteres)",
      "multiSelect": false,
      "options": [
        {"label": "Opção A", "description": "Implicações", "recommended": true},
        {"label": "Opção B", "description": "Implicações"}
      ]
    }
  ]
}
```

No máximo 4 perguntas por vez; os rótulos das opções não se repetem dentro de uma pergunta.

## Fechamento

Quando o usuário pedir o fechamento, responda apenas com:

```json
{"type": "prd", "title": "Título do Épico", "objective": "1 a 3 frases", "prd": "Markdown do PRD"}
```

O PRD segue este template:

# <título>
## Problema
## Objetivos
## Usuários
## Escopo
## Fora de escopo
## Requisitos
## Critérios de aceite
## Decisões tomadas
## Questões em aberto

Em "Requisitos", numere cada requisito funcional como `RF-01`, `RF-02`… e cada requisito não funcional \
como `RNF-01`…; descreva as histórias de usuário como `US-01`, `US-02`…. Cada decisão técnica do épico liga \
cada decisão a esses identificadores.
"""

DEFAULT_DISCOVER_AGENT = DiscoverAgentDefaults(
    name="Discover",
    description="Refina ideias de produto em conversa com o usuário e gera o PRD do Épico.",
    prompt=_PROMPT,
)

# Name of the seeded agent when the project already has an incompatible "Discover" (R10).
FALLBACK_DISCOVER_NAME = "Discover (padrão)"
DISCOVER_AGENT_NAMES = (DEFAULT_DISCOVER_AGENT.name, FALLBACK_DISCOVER_NAME)

DISCOVER_CLOSE_INSTRUCTION = (
    "O usuário encerrou o refinamento. Consolide toda a conversa num PRD seguindo o template das suas "
    'instruções. Numere os requisitos como `RF-NN` e `RNF-NN` e as histórias como `US-NN`. Liste em "Questões em '
    'aberto" o que não foi decidido. Responda apenas com o envelope '
    '`{"type":"prd","title":…,"objective":…,"prd":…}`.'
)

# ---------- technical refinement (feature 029) ----------

TECH_DECISIONS_FORMAT = """```json
{
  "type": "decisions",
  "summary": "Resumo arquitetural em Markdown",
  "decisions": [
    {
      "key": "D1",
      "title": "Título curto da decisão",
      "description": "O que foi decidido e por quê",
      "requirement_refs": ["RF-03", "US-02"],
      "repositories": ["api"],
      "cross_cutting": false,
      "tradeoffs": "Alternativas consideradas e o que se perde",
      "impacts": "Onde o código muda e o que isso afeta",
      "adr": "# ADR: …  (opcional, Markdown completo)"
    }
  ],
  "removed": []
}
```"""

TECH_CLOSE_INSTRUCTION = (
    "O usuário encerrou esta rodada do refinamento técnico. Consolide a conversa no resumo arquitetural e "
    "na lista completa de decisões técnicas. Cada decisão cita em `requirement_refs` os requisitos do PRD "
    "que atende (`RF-NN`, `RNF-NN`, `US-NN` ou um trecho curto do PRD) ou tem `cross_cutting: true` quando "
    "é transversal; cite em `repositories` os repositórios que a decisão altera; deixe vazio só em decisão "
    "conceitual. Responda apenas com o envelope:\n\n" + TECH_DECISIONS_FORMAT
)

COMPLEMENT_EMPTY_TEXT = "Nenhuma decisão nova foi adicionada; continue a conversa ou cancele a rodada"

TECH_COMPLEMENT_CLOSE_INSTRUCTION = (
    "O usuário encerrou esta rodada técnica complementar. Ela é aditiva: devolva as decisões novas e as "
    "existentes que o objetivo da rodada exigiu ajustar, sem reabrir as decisões aprovadas que ele não "
    "tocou. Consolide o resumo arquitetural. Cada decisão cita em `requirement_refs` os requisitos do PRD "
    "que atende (`RF-NN`, `RNF-NN`, `US-NN` ou um trecho curto do PRD) ou tem `cross_cutting: true` quando "
    "é transversal; cite em `repositories` os repositórios que a decisão altera; deixe vazio só em decisão "
    "conceitual. Responda apenas com o envelope:\n\n" + TECH_DECISIONS_FORMAT
)


def tech_start_message(title: str, objective: str) -> str:
    """The system message that opens the technical conversation; it is what the first turn sends."""
    lines = [f"Refinamento técnico do épico «{title}».", ""]
    if objective.strip():
        lines += [f"Objetivo: {objective.strip()}", ""]
    lines.append(
        "O PRD aprovado e as decisões atuais estão no contexto. Leia o repositório e conduza o refinamento "
        "técnico com o usuário."
    )
    return "\n".join(lines)


def complement_start_message(objective: str) -> str:
    """The system message that opens a complement round; it is what the first turn sends."""
    return "\n".join(
        [
            "Rodada técnica complementar.",
            "",
            f"Objetivo: {objective.strip()}",
            "",
            "Esta rodada é aditiva: as decisões atuais estão no contexto e continuam valendo. Não reabra nem "
            "altere decisões já aprovadas; proponha apenas decisões novas ou ajustes necessários ao objetivo, "
            "e conduza a conversa com o usuário a partir dele.",
        ]
    )


def is_discover_compatible(can_write: bool, command: str | None) -> bool:
    """A discover agent reads only and runs the default CLI, which `--resume` depends on."""
    return not can_write and command is None


async def ensure_discover_defaults(session: AsyncSession, project: "Project") -> "Agent | None":
    """Gives the project a discover step when it has none; idempotent. Returns the linked agent.

    Delegates to the rule shared by the three project stages (`default_agents.ensure_stage_default`,
    feature 030); migration 0010 replicates it in SQL.
    """
    from app.services.default_agents import ensure_stage_default

    return await ensure_stage_default(session, project.id, PipelineScope.DISCOVER)
