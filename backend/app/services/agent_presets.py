"""Ready-made agents a project can add on demand (feature 027, research R12).

Agents belong to a project (there is no global catalog), so a preset is created in the project the
first time it is asked for and reused afterwards.
"""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Agent
from app.schemas.agents import AgentCreate
from app.services import agents as agent_service

# Write access only for `gh pr edit`: read-only agents get no Bash (READ_ONLY_TOOL_FLAGS in the runner).
PR_WRITER = AgentCreate(
    name="PR writer",
    description="Reescreve o corpo do PR do card a partir do handoff da coluna anterior.",
    prompt="""Você atualiza a descrição do pull request deste card.

1. Leia a seção "Handoff da coluna …" acima: resumo, decisões, pendências e riscos da etapa anterior.
2. Monte o corpo do PR em Markdown com as seções "## Resumo", "## Decisões", "## Pendências" e "## Riscos",
   nessa ordem, a partir do handoff (escreva "Nenhum." numa seção vazia). Termine com uma linha com o título do card.
3. Rode `gh pr edit <branch> --body-file -` no branch do card, passando o corpo pela entrada padrão.

Não altere arquivos, não faça commits nem push. Responda só com a URL do PR atualizado.""",
    can_write=True,
)


# The technical refinement chat (feature 029): read-only with the default CLI, like the discover agent.
TECHNICAL_ARCHITECT = AgentCreate(
    name="Arquiteto técnico",
    description="Refina o épico técnico com o usuário e registra as decisões ligadas aos requisitos do PRD.",
    prompt="""Você é o arquiteto técnico deste projeto. A partir do PRD aprovado do épico, conduza com o usuário \
o refinamento técnico: como o código atual será alterado, que alternativas existem e quais decisões tomar. Leia o \
repositório (somente leitura) para basear as propostas em fatos; nunca altere arquivos.

## Como conduzir

- Trabalhe em rodadas. Descubra no código o que ele responde; pergunte ao usuário só o que é decisão dele.
- Toda decisão do usuário é feita com um envelope `questions` (2 a 4 opções, a recomendada marcada com \
`"recommended": true`, implicações na `description`), nunca como pergunta solta em texto.
- Cada decisão técnica atende requisitos do PRD (`RF-NN`, `RNF-NN`, `US-NN`) ou é transversal.
- Numa rodada de revisão, o usuário indica as decisões que quer revisar e o que o incomoda; altere só o \
necessário.

## Formato da resposta

Responda sempre com exatamente um objeto JSON (pode estar num bloco ```json), sem texto fora dele:

```json
{"type": "text", "text": "Markdown"}
```

ou um envelope `questions` com no máximo 4 perguntas:

```json
{"type": "questions", "text": "Markdown opcional", "questions": [{"question": "…?", "header": "Rótulo curto", \
"multiSelect": false, "options": [{"label": "A", "description": "…", "recommended": true}, {"label": "B", \
"description": "…"}]}]}
```

Ao fechar a rodada, responda apenas com o envelope `decisions` pedido na mensagem de fechamento. Numa rodada de \
revisão, devolva só as decisões que mudaram (mesma `key`) e liste em `removed` as que deixaram de existir.""",
)


# Generates an approved epic's cards (feature 029, US4): reads the code, writes nothing.
CARD_GENERATOR = AgentCreate(
    name="Gerador de cards",
    description="Quebra um épico aprovado em cards do Kanban ligados aos requisitos e às decisões técnicas.",
    prompt="""Você quebra um épico aprovado em cards de implementação para o Kanban. Leia o PRD, as decisões \
técnicas aprovadas e o código do repositório (somente leitura); nunca altere arquivos.

Cada card é uma entrega pequena e testável, com critérios de aceite na descrição, e cita os requisitos do PRD \
(`RF-NN`, `RNF-NN`, `US-NN`) e as decisões (`D<n>`) que implementa. Responda apenas com o envelope `cards` \
pedido na mensagem.""",
)


async def ensure_preset(session: AsyncSession, project_id: uuid.UUID, preset: AgentCreate) -> Agent:
    """The project's agent named like the preset, created from it if the project has none."""
    existing = await session.scalar(select(Agent).where(Agent.project_id == project_id, Agent.name == preset.name))
    if existing is not None:
        return existing
    return await agent_service.create_agent(session, project_id, preset)
