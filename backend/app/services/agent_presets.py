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


async def ensure_preset(session: AsyncSession, project_id: uuid.UUID, preset: AgentCreate) -> Agent:
    """The project's agent named like the preset, created from it if the project has none."""
    existing = await session.scalar(select(Agent).where(Agent.project_id == project_id, Agent.name == preset.name))
    if existing is not None:
        return existing
    return await agent_service.create_agent(session, project_id, preset)
