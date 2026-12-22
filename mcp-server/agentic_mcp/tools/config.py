"""Configure projects, agents and pipelines (US4, FR-006)."""

from typing import Annotated, Any

from mcp.server.mcpserver import MCPServer
from pydantic import BaseModel, Field

from agentic_mcp.client import ApiClient, ToolError
from agentic_mcp.tools._common import DESTRUCTIVE, WRITE, AgentId, BoardRef, ColumnParam, ProjectId, tool
from agentic_mcp.tools.boards import resolve_board

CONFIRM_DELETE = "confirme com confirm=true após verificar com o usuário"
RUNNER_SETUP = (
    "O MCP não cria tokens de runner: gere um token com escopo Runner em Tokens de acesso na interface web e "
    "inicie o agentic-runner na máquina com o repositório."
)
# The preset agent that rewrites the PR body from the handoff (backend agent_presets.PR_WRITER) and the
# column whose action opens the PR; the UI offers the same agent (ColumnHandoffSettings.PR_WRITER_NAME).
PR_WRITER_NAME = "PR writer"
REVIEW_KEY = "review"
PR_WRITER_WARNING = (
    "A coluna review passou a consumir handoff, mas o primeiro passo dela não é o agente PR writer: sem ele, o corpo "
    "do PR não é reescrito a partir do handoff. Para usá-lo, coloque o PR writer como primeiro passo com set_pipeline."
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


AgentName = Annotated[str, Field(description="Nome do agente, único no projeto ou globalmente se is_global=true.")]
Prompt = Annotated[str, Field(description="Instruções (prompt) que o agente recebe a cada execução.")]
Description = Annotated[str | None, Field(description="Descrição curta do que o agente faz.")]
# Harnesses with kind="cli" in the backend registry (app/core/harnesses.py); litellm is API-only.
CLI_HARNESSES = 'harness de CLI (harness="claude" ou harness="agy")'
ModelId = Annotated[
    str | None,
    Field(description=f"ID (UUID) de um modelo do catálogo com {CLI_HARNESSES} (list_models); omitido, o padrão do runner."),
]
FallbackModelId = Annotated[
    str | None,
    Field(
        description=f"ID (UUID) do modelo de fallback, com {CLI_HARNESSES} e diferente do model_id (list_models); "
        "usado uma única vez quando o modelo principal falha. Não combina com command."
    ),
]
FallbackEffort = Annotated[
    str | None,
    Field(
        description="Esforço de raciocínio do modelo de fallback, um dos available_efforts dele (list_models); "
        "exige fallback_model_id. Não combina com command."
    ),
]
Skills = Annotated[list[str] | None, Field(description="Skills disponíveis ao agente (nomes).")]
Command = Annotated[str | None, Field(description="Comando customizado que o runner executa no lugar do padrão.")]


def register(mcp: MCPServer, client: ApiClient) -> None:
    # ---------- projects ----------

    @tool(
        mcp,
        annotations=WRITE,
        description=(
            "Cria um projeto ligado a um repositório GitHub, com o quadro e as colunas padrão. O MCP não cria token de "
            "runner: o campo runner_setup explica como gerar um na interface."
        ),
    )
    async def create_project(
        name: Annotated[str, Field(description="Nome do projeto (1 a 200 caracteres).")],
        repo_url: Annotated[str, Field(description="URL do repositório GitHub (https://github.com/<dono>/<repo>).")],
        description: Annotated[str | None, Field(description="Descrição do projeto.")] = None,
        default_branch: Annotated[str, Field(description="Branch base dos épicos e cards (padrão main).")] = "main",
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
            "Altera nome, descrição, repositório, branch padrão ou comando de preparo das worktrees de um projeto; só "
            "os campos enviados mudam."
        ),
    )
    async def update_project(
        project_id: ProjectId,
        name: Annotated[str | None, Field(description="Novo nome.")] = None,
        description: Annotated[str | None, Field(description="Nova descrição (texto vazio remove).")] = None,
        repo_url: Annotated[str | None, Field(description="Nova URL do repositório GitHub.")] = None,
        default_branch: Annotated[str | None, Field(description="Nova branch padrão.")] = None,
        worktree_setup_command: Annotated[
            str | None,
            Field(description="Comando executado dentro de cada worktree nova, antes dos agentes (texto vazio remove)."),
        ] = None,
        adr_dir: Annotated[
            str | None,
            Field(description="Diretório do repositório onde as ADRs dos épicos aprovados são gravadas (relativo, sem '..')."),
        ] = None,
    ) -> dict[str, Any]:
        body = {
            "name": name,
            "description": description,
            "repo_url": repo_url,
            "default_branch": default_branch,
            "worktree_setup_command": worktree_setup_command,
            "adr_dir": adr_dir,
        }
        result: dict[str, Any] = await client.patch(f"/projects/{project_id}", json=body)
        return result

    # ---------- agents ----------

    @tool(
        mcp,
        annotations=WRITE,
        description=(
            "Cadastra um agente no catálogo do projeto (ou global para todos os projetos com is_global=true; project_id continua obrigatório na chamada). "
            "Depois, coloque-o num pipeline do projeto ou numa coluna com set_pipeline. "
            f"can_write=true permite que o agente altere arquivos e faça commits; model_id aceita apenas modelos com {CLI_HARNESSES}. "
            "fallback_model_id e fallback_effort definem o modelo de fallback e o esforço dele, validados pela API como na interface web."
        ),
    )
    async def create_agent(
        project_id: ProjectId,
        name: AgentName,
        prompt: Prompt,
        description: Description = None,
        model_id: ModelId = None,
        skills: Skills = None,
        command: Command = None,
        fallback_model_id: FallbackModelId = None,
        fallback_effort: FallbackEffort = None,
        can_write: Annotated[bool, Field(description="true para o agente poder escrever no repositório.")] = False,
        is_global: Annotated[
            bool,
            Field(description="true para criar agente global reutilizável em todos os projetos; omitido ou false, fica restrito ao projeto."),
        ] = False,
    ) -> dict[str, Any]:
        body = {
            "name": name,
            "prompt": prompt,
            "description": description,
            "model_id": model_id,
            "skills": skills,
            "command": command,
            "fallback_model_id": fallback_model_id,
            "fallback_effort": fallback_effort,
            "can_write": can_write,
            "is_global": is_global,
        }
        result: dict[str, Any] = await client.post(f"/projects/{project_id}/agents", json=body)
        return result

    @tool(
        mcp,
        annotations=WRITE,
        description=(
            "Altera um agente do catálogo (local ou global, mantendo project_id na chamada); só os campos enviados mudam e as próximas execuções usam a nova versão. "
            "is_global=true promove um agente local a global de forma unilateral (tentar rebaixar com is_global=false retorna erro de validação 422). "
            f"Sem model_id, o modelo atual é mantido; model_id aceita apenas modelos com {CLI_HARNESSES}; clear_model=true volta ao padrão do runner. "
            "fallback_model_id/fallback_effort trocam o modelo de fallback e o esforço dele; clear_fallback_model=true e "
            "clear_fallback_effort=true os removem. As regras do fallback são validadas pela API como na interface web."
        ),
    )
    async def update_agent(
        project_id: ProjectId,
        agent_id: AgentId,
        name: Annotated[str | None, Field(description="Novo nome.")] = None,
        prompt: Annotated[str | None, Field(description="Novo prompt.")] = None,
        description: Description = None,
        model_id: Annotated[
            str | None,
            Field(description=f"ID (UUID) de um modelo do catálogo com {CLI_HARNESSES} (list_models); omitido, mantém o atual."),
        ] = None,
        clear_model: Annotated[bool, Field(description="true para o agente voltar ao modelo padrão do runner.")] = False,
        skills: Skills = None,
        command: Command = None,
        fallback_model_id: FallbackModelId = None,
        clear_fallback_model: Annotated[
            bool, Field(description="true para remover o modelo de fallback (não combina com fallback_model_id).")
        ] = False,
        fallback_effort: FallbackEffort = None,
        clear_fallback_effort: Annotated[
            bool, Field(description="true para remover o esforço do fallback (não combina com fallback_effort).")
        ] = False,
        can_write: Annotated[bool | None, Field(description="Permite (true) ou impede (false) a escrita.")] = None,
        is_global: Annotated[
            bool | None,
            Field(description="true promove o agente local a global (irreversível; false em agente global falha com 422); omitido, mantém o escopo atual."),
        ] = None,
    ) -> dict[str, Any]:
        if clear_model and model_id is not None:
            raise ToolError(
                "validacao",
                "use model_id ou clear_model=true, não os dois",
                detalhes={"campos": [{"campo": "clear_model", "regra": "não combina com model_id"}]},
            )
        if clear_fallback_model and fallback_model_id is not None:
            raise ToolError(
                "validacao",
                "use fallback_model_id ou clear_fallback_model=true, não os dois",
                detalhes={"campos": [{"campo": "clear_fallback_model", "regra": "não combina com fallback_model_id"}]},
            )
        if clear_fallback_effort and fallback_effort is not None:
            raise ToolError(
                "validacao",
                "use fallback_effort ou clear_fallback_effort=true, não os dois",
                detalhes={"campos": [{"campo": "clear_fallback_effort", "regra": "não combina com fallback_effort"}]},
            )
        cleared = {"model_id": clear_model, "fallback_model_id": clear_fallback_model, "fallback_effort": clear_fallback_effort}
        body = {
            "name": name,
            "prompt": prompt,
            "description": description,
            "model_id": model_id,
            "skills": skills,
            "command": command,
            "fallback_model_id": fallback_model_id,
            "fallback_effort": fallback_effort,
            "can_write": can_write,
            "is_global": is_global,
        }
        result: dict[str, Any] = await client.patch(
            f"/projects/{project_id}/agents/{agent_id}",
            json=body,
            keep_null=tuple(field for field, clear in cleared.items() if clear),
        )
        return result

    @tool(
        mcp,
        annotations=DESTRUCTIVE,
        description=(
            "Exclui um agente do catálogo (local ou global; project_id continua obrigatório na chamada; operação irreversível). "
            "Confirme com o usuário e só então chame com confirm=true. "
            "Um agente em uso em algum pipeline ou coluna (inclusive de outros projetos, no caso de agente global) não é excluído: a resposta é conflito, com a lista usages."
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

    # ---------- pipelines ----------

    @tool(
        mcp,
        annotations=WRITE,
        description=(
            "Define os pipelines de agentes do projeto. Substitui só os pipelines e colunas enviados; os demais "
            "ficam como estão. discover, technical e card_generation aceitam um único agente (lista vazia remove); "
            "os de discover e technical são somente leitura e usam o comando padrão. Em cada coluna, a lista de "
            "passos enviada substitui a atual. As colunas são as do quadro board_id (omitido, o quadro padrão); use "
            "as chaves de list_boards."
        ),
    )
    async def set_pipeline(
        project_id: ProjectId,
        discover: Annotated[
            list[Step] | None, Field(description="O agente do Discover (refina ideias de produto em PRD).")
        ] = None,
        technical: Annotated[
            list[Step] | None, Field(description="O agente do refinamento técnico dos épicos (decisões e ADRs).")
        ] = None,
        card_generation: Annotated[
            list[Step] | None, Field(description="O agente que gera os cards de um épico aprovado.")
        ] = None,
        columns: Annotated[
            dict[str, ColumnPipeline] | None,
            Field(description="Por chave de coluna do quadro: os agentes da coluna e, opcionalmente, auto_advance."),
        ] = None,
        board_id: BoardRef = None,
    ) -> dict[str, Any]:
        pipelines = {"discover": discover, "technical": technical, "card_generation": card_generation}
        body = {key: [step.model_dump() for step in steps] for key, steps in pipelines.items() if steps is not None}
        result: dict[str, Any] = await client.put(f"/projects/{project_id}/pipeline", json=body)
        if columns:
            # Column agents live on each board (feature 026); auto_advance has its own route.
            board = await resolve_board(client, project_id, board_id)
            column_steps = {key: [step.model_dump() for step in p.steps] for key, p in columns.items()}
            result["columns"] = (await client.put(f"/boards/{board}/pipeline", json={"columns": column_steps}))["columns"]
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
            "Liga ou desliga o handoff de uma coluna de um quadro Kanban (board_id; omitido, o quadro padrão): "
            "produces faz os agentes da coluna gravarem um handoff (resumo, decisões, pendências, riscos) e consumes "
            "faz a coluna receber o handoff das anteriores. Só as flags enviadas mudam; envie ao menos uma. A coluna "
            "inicial não aceita handoff e produzir exige agentes na coluna: use junto com set_pipeline, que define os "
            "agentes. Ao ligar consumes na review sem o PR writer como primeiro passo, a resposta traz um warning; a "
            "tool não altera os agentes."
        ),
    )
    async def set_column_handoff(
        project_id: ProjectId,
        column: ColumnParam,
        produces: Annotated[
            bool | None, Field(description="true para a coluna produzir handoff; omitido, mantém o atual.")
        ] = None,
        consumes: Annotated[
            bool | None, Field(description="true para a coluna consumir handoff; omitido, mantém o atual.")
        ] = None,
        board_id: BoardRef = None,
    ) -> dict[str, Any]:
        if produces is None and consumes is None:
            raise ToolError(
                "validacao",
                "informe ao menos um de produces ou consumes",
                detalhes={"campos": [{"campo": "produces", "regra": "produces ou consumes é obrigatório"}]},
            )
        board = await resolve_board(client, project_id, board_id)
        # The PR writer warning only matters when review starts consuming: read the flag before changing it.
        check_writer = column == REVIEW_KEY and consumes is True
        if check_writer:
            columns = (await client.get(f"/boards/{board}/columns"))["columns"]
            check_writer = not any(c["key"] == column and c.get("handoff_consumes") for c in columns)
        body = {
            name: value
            for name, value in (("handoff_produces", produces), ("handoff_consumes", consumes))
            if value is not None
        }
        result: dict[str, Any] = await client.put(f"/boards/{board}/columns/{column}/handoff", json=body)
        if check_writer:
            steps = (await client.get(f"/boards/{board}/pipeline"))["columns"].get(column, [])
            if not steps or steps[0]["agent"]["name"] != PR_WRITER_NAME:
                result["warning"] = PR_WRITER_WARNING
        return result
