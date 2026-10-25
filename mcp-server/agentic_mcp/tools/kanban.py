"""Operate the Kanban (US3, FR-005). Moving a card goes through the same route as the UI, so the
column's agents are dispatched and auto-advance applies exactly as on the web."""

from typing import Annotated, Any

from mcp.server.mcpserver import MCPServer
from pydantic import Field

from agentic_mcp.client import ApiClient
from agentic_mcp.tools._common import WRITE, CardId, ColumnParam, tool


def register(mcp: MCPServer, client: ApiClient) -> None:
    @tool(
        mcp,
        annotations=WRITE,
        description=(
            "Move um card para outra coluna do Kanban, o que dispara os agentes configurados nessa coluna no runner "
            "local (sem runner online, o card fica aguardando: status queued). Se houver uma execução em andamento, "
            "a resposta é conflito/job_running: confirme com o usuário e repita com force=true para interrompê-la."
        ),
    )
    async def move_card(
        card_id: CardId,
        column: ColumnParam,
        position: Annotated[
            int | None, Field(description="Posição na coluna de destino (0 = topo); omitida, vai para o fim.")
        ] = None,
        force: Annotated[
            bool, Field(description="true para interromper a execução em andamento do card ao mover.")
        ] = False,
    ) -> dict[str, Any]:
        result: dict[str, Any] = await client.post(
            f"/cards/{card_id}/move", json={"column": column, "position": position, "force": force}
        )
        return result

    @tool(
        mcp,
        annotations=WRITE,
        description=(
            "Executa de novo os agentes da coluna atual do card (após falha, cancelamento ou runner desconectado). "
            "Cria uma nova execução no histórico (veja list_card_runs)."
        ),
    )
    async def retry_card(card_id: CardId) -> dict[str, Any]:
        result: dict[str, Any] = await client.post(f"/cards/{card_id}/retry")
        return result

    @tool(
        mcp,
        annotations=WRITE,
        description="Cancela a execução de agentes em andamento no card; o card fica com status cancelled na mesma coluna.",
    )
    async def cancel_card(card_id: CardId) -> dict[str, Any]:
        result: dict[str, Any] = await client.post(f"/cards/{card_id}/cancel")
        return result

    @tool(
        mcp,
        annotations=WRITE,
        description=(
            "Confirma a implantação de um card em Production e o arquiva (sai do quadro). Só vale para cards na "
            "coluna production; nas demais, a resposta é conflito."
        ),
    )
    async def archive_card(card_id: CardId) -> dict[str, Any]:
        result: dict[str, Any] = await client.post(f"/cards/{card_id}/archive")
        return result
