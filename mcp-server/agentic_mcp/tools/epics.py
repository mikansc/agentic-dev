"""Create and archive epics (feature 029). The rules (the PRD of a new epic is approved by its creator,
archived epics are read-only, …) are the API's; refusals are passed on unchanged."""

from typing import Annotated, Any

from mcp.server.mcpserver import MCPServer
from pydantic import Field

from agentic_mcp.client import ApiClient, ToolError
from agentic_mcp.tools._common import DESTRUCTIVE, WRITE, EpicId, ProjectId, tool

CONFIRM_ARCHIVE = "arquivar é permanente; confirme com confirm=true após verificar com o usuário"


def _base(project_id: str, epic_id: str) -> str:
    return f"/projects/{project_id}/epics/{epic_id}"


def register(mcp: MCPServer, client: ApiClient) -> None:
    @tool(
        mcp,
        annotations=WRITE,
        description=(
            "Cria um épico no projeto com o PRD informado, que fica aprovado por quem cria (o primeiro gate). "
            "Para partir de uma ideia, prefira o Discover (confirm_idea), que cria o épico com o PRD revisado. "
            "Devolve o épico criado, com o id usado nas outras operações."
        ),
    )
    async def create_epic(
        project_id: ProjectId,
        title: Annotated[str, Field(description="Título do épico (1 a 300 caracteres).")],
        objective: Annotated[str | None, Field(description="Objetivo do épico, em texto livre.")] = None,
        prd: Annotated[str | None, Field(description="PRD do épico em markdown.")] = None,
    ) -> dict[str, Any]:
        result: dict[str, Any] = await client.post(
            f"/projects/{project_id}/epics", json={"title": title, "objective": objective, "prd": prd}
        )
        return result

    @tool(
        mcp,
        annotations=DESTRUCTIVE,
        description=(
            "Arquiva o épico: ele sai da lista e do quadro e fica somente leitura. É PERMANENTE (não existe "
            "desarquivar). Confirme com o usuário e só então chame com confirm=true; sem isso a operação é recusada."
        ),
    )
    async def archive_epic(
        project_id: ProjectId,
        epic_id: EpicId,
        reason: Annotated[str, Field(description="Motivo do arquivamento (1 a 1000 caracteres), registrado no histórico.")],
        confirm: Annotated[
            bool, Field(description="Precisa ser true, depois de o usuário confirmar que quer arquivar.")
        ] = False,
    ) -> dict[str, Any]:
        if not confirm:
            raise ToolError("validacao", CONFIRM_ARCHIVE, detalhes={"campos": [{"campo": "confirm", "regra": "deve ser true"}]})
        result: dict[str, Any] = await client.post(f"{_base(project_id, epic_id)}/archive", json={"reason": reason})
        return result
