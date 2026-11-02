"""Configure projects, agents, pipelines and phases (US4, FR-006)."""

from typing import Annotated, Any

from mcp.server.mcpserver import MCPServer
from pydantic import BaseModel, Field

from agentic_mcp.client import ApiClient, ToolError
from agentic_mcp.tools._common import DESTRUCTIVE, WRITE, AgentId, BoardRef, ColumnParam, ProjectId, tool
from agentic_mcp.tools.boards import resolve_board

CONFIRM_DELETE = "confirme com confirm=true após verificar com o usuário"
RUNNER_SETUP = (
    "O token do runner não é exibido pelo MCP: gere-o na aba Runner do projeto na interface web e inicie o "
    "agentic-runner na máquina com o repositório."
)


class Step(BaseModel):
    agent_id: str = Field(description="ID (UUID) de um agente do catálogo do projeto (list_agents).")
    chain_previous: bool = Field(
        default=False, description="true para o agente receber a resposta do passo anterior (não vale no primeiro)."
    )


class ColumnPipeline(BaseModel):
    steps: list[Step] = Field(description="Agentes da coluna, em ordem de execução; lista vazia remove todos.")
    auto_advance: bool | None = Field(
        default=None, description="Avança o card para a próxima coluna ao terminar com sucesso; omitido, mantém o atual."
    )


class Phase(BaseModel):
    key: str | None = Field(default=None, description="Chave de uma fase existente; omitida para criar uma fase nova.")
    name: str = Field(description="Nome exibido da fase (1 a 60 caracteres).")
    description: str | None = Field(
        default=None,
        description="Descrição curta (até 80 caracteres). Omitida numa fase existente, mantém a atual; null limpa.",
    )


AgentName = Annotated[str, Field(description="Nome do agente, único no projeto.")]
Prompt = Annotated[str, Field(description="Instruções (prompt) que o agente recebe a cada execução.")]
Description = Annotated[str | None, Field(description="Descrição curta do que o agente faz.")]
Model = Annotated[str | None, Field(description="Modelo usado pelo agente (ex.: claude-sonnet-5-5); omitido, o padrão do runner.")]
Skills = Annotated[list[str] | None, Field(description="Skills disponíveis ao agente (nomes).")]
Command = Annotated[str | None, Field(description="Comando customizado que o runner executa no lugar do padrão.")]


def register(mcp: MCPServer, client: ApiClient) -> None:
    # ---------- projects ----------

    @tool(
        mcp,
        annotations=WRITE,
        description=(
            "Cria um projeto ligado a um repositório GitHub, com as fases e colunas padrão. O token do runner não é "
            "devolvido: o campo runner_setup explica como gerá-lo na interface."
        ),
    )
    async def create_project(
        name: Annotated[str, Field(description="Nome do projeto (1 a 200 caracteres).")],
        repo_url: Annotated[str, Field(description="URL do repositório GitHub (https://github.com/<dono>/<repo>).")],
        description: Annotated[str | None, Field(description="Descrição do projeto.")] = None,
        default_branch: Annotated[str, Field(description="Branch base das entregas (padrão main).")] = "main",
    ) -> dict[str, Any]:
        project: dict[str, Any] = await client.post(
            "/projects",
            json={"name": name, "repo_url": repo_url, "description": description, "default_branch": default_branch},
        )
        return {**project, "runner_setup": RUNNER_SETUP}

    @tool(
        mcp,
        annotations=WRITE,
        description=(
            "Altera nome, descrição, repositório, branch padrão, jobs paralelos por runner ou comando de preparo das "
            "worktrees de um projeto; só os campos enviados mudam."
        ),
    )
    async def update_project(
        project_id: ProjectId,
        name: Annotated[str | None, Field(description="Novo nome.")] = None,
        description: Annotated[str | None, Field(description="Nova descrição (texto vazio remove).")] = None,
        repo_url: Annotated[str | None, Field(description="Nova URL do repositório GitHub.")] = None,
        default_branch: Annotated[str | None, Field(description="Nova branch padrão.")] = None,
        max_parallel: Annotated[
            int | None,
            Field(description="Quantos jobs de card e de fase cada runner executa ao mesmo tempo (1 a 8)."),
        ] = None,
        worktree_setup_command: Annotated[
            str | None,
            Field(description="Comando executado dentro de cada worktree nova, antes dos agentes (texto vazio remove)."),
        ] = None,
    ) -> dict[str, Any]:
        body = {
            "name": name,
            "description": description,
            "repo_url": repo_url,
            "default_branch": default_branch,
            "max_parallel": max_parallel,
            "worktree_setup_command": worktree_setup_command,
        }
        result: dict[str, Any] = await client.patch(f"/projects/{project_id}", json=body)
        return result

    # ---------- agents ----------

    @tool(
        mcp,
        annotations=WRITE,
        description=(
            "Cadastra um agente no catálogo do projeto. Depois, coloque-o em uma fase ou coluna com set_pipeline. "
            "can_write=true permite que o agente altere arquivos e faça commits."
        ),
    )
    async def create_agent(
        project_id: ProjectId,
        name: AgentName,
        prompt: Prompt,
        description: Description = None,
        model: Model = None,
        skills: Skills = None,
        command: Command = None,
        can_write: Annotated[bool, Field(description="true para o agente poder escrever no repositório.")] = False,
    ) -> dict[str, Any]:
        body = {
            "name": name,
            "prompt": prompt,
            "description": description,
            "model": model,
            "skills": skills,
            "command": command,
            "can_write": can_write,
        }
        result: dict[str, Any] = await client.post(f"/projects/{project_id}/agents", json=body)
        return result

    @tool(
        mcp,
        annotations=WRITE,
        description="Altera um agente do catálogo; só os campos enviados mudam e as próximas execuções usam a nova versão.",
    )
    async def update_agent(
        project_id: ProjectId,
        agent_id: AgentId,
        name: Annotated[str | None, Field(description="Novo nome.")] = None,
        prompt: Annotated[str | None, Field(description="Novo prompt.")] = None,
        description: Description = None,
        model: Model = None,
        skills: Skills = None,
        command: Command = None,
        can_write: Annotated[bool | None, Field(description="Permite (true) ou impede (false) a escrita.")] = None,
    ) -> dict[str, Any]:
        body = {
            "name": name,
            "prompt": prompt,
            "description": description,
            "model": model,
            "skills": skills,
            "command": command,
            "can_write": can_write,
        }
        result: dict[str, Any] = await client.patch(f"/projects/{project_id}/agents/{agent_id}", json=body)
        return result

    @tool(
        mcp,
        annotations=DESTRUCTIVE,
        description=(
            "Exclui um agente do catálogo (irreversível). Confirme com o usuário e só então chame com confirm=true. "
            "Um agente em uso em alguma fase ou coluna não é excluído: a resposta é conflito, com a lista usages."
        ),
    )
    async def delete_agent(
        project_id: ProjectId,
        agent_id: AgentId,
        confirm: Annotated[
            bool, Field(description="Precisa ser true, depois de o usuário confirmar que quer excluir.")
        ] = False,
    ) -> None:
        if not confirm:
            raise ToolError("validacao", CONFIRM_DELETE, detalhes={"campos": [{"campo": "confirm", "regra": "deve ser true"}]})
        await client.delete(f"/projects/{project_id}/agents/{agent_id}")

    # ---------- pipelines and phases ----------

    @tool(
        mcp,
        annotations=WRITE,
        description=(
            "Define os pipelines de agentes do projeto. Substitui só as fases e colunas enviadas; as demais ficam "
            "como estão. Em cada fase ou coluna, a lista de passos enviada substitui a atual. As colunas são as do "
            "quadro board_id (omitido, o quadro padrão); use as chaves de list_boards."
        ),
    )
    async def set_pipeline(
        project_id: ProjectId,
        phases: Annotated[
            dict[str, list[Step]] | None,
            Field(description="Por chave de fase (get_phases): a lista ordenada de agentes da fase."),
        ] = None,
        columns: Annotated[
            dict[str, ColumnPipeline] | None,
            Field(description="Por chave de coluna do quadro: os agentes da coluna e, opcionalmente, auto_advance."),
        ] = None,
        board_id: BoardRef = None,
    ) -> dict[str, Any]:
        result: dict[str, Any] = await client.put(
            f"/projects/{project_id}/pipeline",
            json={"phases": {key: [step.model_dump() for step in steps] for key, steps in (phases or {}).items()}},
        )
        if columns:
            # Column agents live on each board (feature 026); auto_advance has its own route.
            board = await resolve_board(client, project_id, board_id)
            body = {"columns": {key: [step.model_dump() for step in p.steps] for key, p in columns.items()}}
            result["columns"] = (await client.put(f"/boards/{board}/pipeline", json=body))["columns"]
            for key, pipeline in columns.items():
                if pipeline.auto_advance is not None:
                    await client.put(
                        f"/boards/{board}/columns/{key}/auto-advance", json={"auto_advance": pipeline.auto_advance}
                    )
            result["board_id"] = board
        return result

    @tool(
        mcp,
        annotations=WRITE,
        description=(
            "Liga ou desliga o avanço automático de uma coluna de um quadro Kanban (board_id; omitido, o quadro "
            "padrão): com ele, o card vai para a próxima coluna do quadro quando os agentes terminam com sucesso."
        ),
    )
    async def set_column_auto_advance(
        project_id: ProjectId,
        column: ColumnParam,
        auto_advance: Annotated[bool, Field(description="true para avançar automaticamente.")],
        board_id: BoardRef = None,
    ) -> dict[str, Any]:
        board = await resolve_board(client, project_id, board_id)
        result: dict[str, Any] = await client.put(
            f"/boards/{board}/columns/{column}/auto-advance", json={"auto_advance": auto_advance}
        )
        return result

    @tool(
        mcp,
        annotations=WRITE,
        description=(
            "Salva a lista de fases do projeto: envie a lista completa e ordenada e a version lida em get_phases. "
            "Fases omitidas são removidas; as fases de refinamento podem ser reordenadas; task_breakdown e "
            "execution são fixas e ficam no fim. Com entregas ativas, só é aceito renomear e editar descrições "
            "(mesmas chaves, mesma ordem); adicionar, remover ou reordenar dá conflito/phases_locked. Com version "
            "desatualizada, a resposta é conflito/phases_changed (leia de novo e repita)."
        ),
    )
    async def update_phases(
        project_id: ProjectId,
        version: Annotated[int, Field(description="O version devolvido por get_phases.")],
        phases: Annotated[list[Phase], Field(description="Todas as fases, na ordem desejada.")],
    ) -> dict[str, Any]:
        body = {"version": version, "phases": [phase.model_dump(exclude_unset=True) for phase in phases]}
        result: dict[str, Any] = await client.put(f"/projects/{project_id}/phases", json=body)
        return result
