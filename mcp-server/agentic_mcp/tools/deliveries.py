"""Drive a delivery through its phases (US2, FR-004). The rules (approve before advancing, archived
deliveries are read-only, …) are the API's; refusals are passed on unchanged."""

from typing import Annotated, Any

from mcp.server.mcpserver import MCPServer
from pydantic import Field

from agentic_mcp.client import ApiClient, ToolError
from agentic_mcp.tools._common import DESTRUCTIVE, WRITE, DeliveryId, PhaseKey, ProjectId, tool

CONFIRM_ARCHIVE = "arquivar é permanente; confirme com confirm=true após verificar com o usuário"


def _base(project_id: str, delivery_id: str) -> str:
    return f"/projects/{project_id}/deliveries/{delivery_id}"


def register(mcp: MCPServer, client: ApiClient) -> None:
    @tool(
        mcp,
        annotations=WRITE,
        description=(
            "Cria uma entrega no projeto. Ela nasce na primeira fase do projeto (veja get_phases), com o conteúdo "
            "vazio. Devolve a entrega criada, com o id usado nas outras operações."
        ),
    )
    async def create_delivery(
        project_id: ProjectId,
        title: Annotated[str, Field(description="Título da entrega (1 a 300 caracteres).")],
        objective: Annotated[str | None, Field(description="Objetivo da entrega, em texto livre.")] = None,
    ) -> dict[str, Any]:
        result: dict[str, Any] = await client.post(
            f"/projects/{project_id}/deliveries", json={"title": title, "objective": objective}
        )
        return result

    @tool(
        mcp,
        annotations=WRITE,
        description=(
            "Grava o conteúdo (markdown) de uma fase da entrega; só a fase atual pode ser editada, e editar uma fase "
            "aprovada a reabre como rascunho. A chave da fase vem de get_phases. Na Lista de Tarefas (task_breakdown), "
            "o conteúdo é a lista de tarefas em checklist (- [ ] tarefa), que vira cards no Backlog ao avançar."
        ),
    )
    async def update_phase_content(
        project_id: ProjectId,
        delivery_id: DeliveryId,
        phase: PhaseKey,
        content: Annotated[str, Field(description="Conteúdo completo da fase em markdown; substitui o atual.")],
    ) -> dict[str, Any]:
        result: dict[str, Any] = await client.put(f"{_base(project_id, delivery_id)}/stages/{phase}", json={"content": content})
        return result

    @tool(
        mcp,
        annotations=WRITE,
        description="Aprova a fase atual da entrega (o conteúdo não pode estar vazio). A aprovação é exigida para avançar.",
    )
    async def approve_phase(project_id: ProjectId, delivery_id: DeliveryId, phase: PhaseKey) -> dict[str, Any]:
        result: dict[str, Any] = await client.post(f"{_base(project_id, delivery_id)}/stages/{phase}/approve")
        return result

    @tool(
        mcp,
        annotations=WRITE,
        description=(
            "Avança a entrega para a próxima fase; exige a fase atual aprovada. Ao sair da Lista de Tarefas, cria um "
            "card no Backlog do Kanban para cada tarefa da lista e a entrega entra em Execução."
        ),
    )
    async def advance_delivery(project_id: ProjectId, delivery_id: DeliveryId) -> dict[str, Any]:
        result: dict[str, Any] = await client.post(f"{_base(project_id, delivery_id)}/advance")
        return result

    @tool(
        mcp,
        annotations=WRITE,
        description=(
            "Dispara o pipeline de agentes de uma fase no runner local do projeto (o mesmo botão da interface). "
            "Sem runner online ou sem agentes na fase, devolve conflito (ex.: conflito/runner_offline)."
        ),
    )
    async def run_phase_pipeline(project_id: ProjectId, delivery_id: DeliveryId, phase: PhaseKey) -> dict[str, Any]:
        result: dict[str, Any] = await client.post(f"{_base(project_id, delivery_id)}/stages/{phase}/run")
        return result

    @tool(
        mcp,
        annotations=DESTRUCTIVE,
        description=(
            "Arquiva a entrega: ela sai da lista e do quadro e fica somente leitura. É PERMANENTE (não existe "
            "desarquivar). Confirme com o usuário e só então chame com confirm=true; sem isso a operação é recusada."
        ),
    )
    async def archive_delivery(
        project_id: ProjectId,
        delivery_id: DeliveryId,
        reason: Annotated[str, Field(description="Motivo do arquivamento (1 a 1000 caracteres), registrado no histórico.")],
        confirm: Annotated[
            bool, Field(description="Precisa ser true, depois de o usuário confirmar que quer arquivar.")
        ] = False,
    ) -> dict[str, Any]:
        if not confirm:
            raise ToolError("validacao", CONFIRM_ARCHIVE, detalhes={"campos": [{"campo": "confirm", "regra": "deve ser true"}]})
        result: dict[str, Any] = await client.post(f"{_base(project_id, delivery_id)}/archive", json={"reason": reason})
        return result

    @tool(
        mcp,
        annotations=WRITE,
        description=(
            "Cria um card avulso no Backlog do Kanban da entrega. Para gerar os cards a partir da Lista de Tarefas, "
            "use update_phase_content + approve_phase + advance_delivery na fase task_breakdown."
        ),
    )
    async def create_card(
        delivery_id: DeliveryId,
        title: Annotated[str, Field(description="Título do card (1 a 300 caracteres).")],
        description: Annotated[str | None, Field(description="Descrição do card, em markdown.")] = None,
    ) -> dict[str, Any]:
        result: dict[str, Any] = await client.post(
            f"/deliveries/{delivery_id}/cards", json={"title": title, "description": description}
        )
        return result
