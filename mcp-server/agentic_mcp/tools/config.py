"""Configure projects, agents and pipelines (US4, FR-006)."""

from typing import Annotated, Any, Literal

from mcp.server.mcpserver import MCPServer
from pydantic import BaseModel, Field

from agentic_mcp.client import ApiClient, ToolError
from agentic_mcp.tools._common import DESTRUCTIVE, WRITE, AgentId, BoardRef, ColumnParam, ProjectId, RepositoryId, tool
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


class ProjectRepositoryInput(BaseModel):
    """One GitHub repository linked to the project."""

    repo_url: str = Field(description="URL do repositório GitHub (https://github.com/<dono>/<repo>).")
    alias: str | None = Field(
        default=None, description="Rótulo curto único do vínculo (ex.: api); omitido, usa dono/repositório."
    )
    default_branch: str = Field(default="main", description="Branch base dos épicos e cards deste repositório.")
    worktree_setup_command: str | None = Field(
        default=None, description="Comando executado dentro de cada worktree nova, antes dos agentes."
    )
    adr_dir: str = Field(
        default="docs/adr", description="Diretório do repositório onde as ADRs dos épicos aprovados são gravadas; só é usado quando write_adrs do projeto é true."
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
CLI_HARNESSES = 'harness de CLI (harness="claude", harness="agy" ou harness="codex")'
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
Skills = Annotated[
    list[str] | None,
    Field(
        description=(
            "Skills do agente (nomes). A lista é regra: o agente usa só as skills listadas; lista vazia significa "
            "nenhuma skill. Em update_agent, omitido mantém as atuais e [] limpa a lista."
        )
    ),
]
Actions = Annotated[
    list[str] | None,
    Field(
        description=(
            "Operações do MCP que o agente pode chamar, pelo nome (list_agent_actions mostra o catálogo). A lista é "
            "regra: o agente chama só as listadas; lista vazia significa nenhuma operação. Nome desconhecido ou "
            "bloqueado retorna erro de validação no campo actions. Em update_agent, omitido mantém a seleção atual e "
            "[] a limpa."
        )
    ),
]
TagColor = Literal["slate", "violet", "indigo", "teal", "pink", "fuchsia", "coral", "lime"]
TagId = Annotated[str, Field(description="ID (UUID) da tag. Use list_agent_tags para descobrir.")]
TagIds = Annotated[
    list[str] | None,
    Field(
        description=(
            "Tags organizacionais do agente (IDs UUID de list_agent_tags, até 20 sem repetir). "
            "Em update_agent, omitido mantém as atuais e [] remove todas."
        )
    ),
]
Command = Annotated[str | None, Field(description="Comando customizado que o runner executa no lugar do padrão.")]


def register(mcp: MCPServer, client: ApiClient) -> None:
    # ---------- projects ----------

    @tool(
        mcp,
        annotations=WRITE,
        description=(
            "Cria um projeto com um ou mais repositórios GitHub vinculados, o quadro e as colunas padrão. Cada item de "
            "repositories aceita repo_url, alias, default_branch, worktree_setup_command e adr_dir; o acesso do usuário "
            "a cada repositório é validado no GitHub. write_adrs (padrão true) define se as ADRs dos épicos aprovados "
            "são gravadas nos repositórios. O MCP não cria token de runner: o campo runner_setup explica como "
            "gerar um na interface."
        ),
    )
    async def create_project(
        name: Annotated[str, Field(description="Nome do projeto (1 a 200 caracteres).")],
        repositories: Annotated[
            list[ProjectRepositoryInput],
            Field(description="Vínculos de repositório GitHub do projeto (ao menos um, sem repositórios repetidos)."),
        ],
        description: Annotated[str | None, Field(description="Descrição do projeto.")] = None,
        write_adrs: Annotated[
            bool, Field(description="Se as ADRs dos épicos aprovados são gravadas nos repositórios (padrão true).")
        ] = True,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {
            "name": name,
            "description": description,
            "write_adrs": write_adrs,
            "repositories": [repository.model_dump(exclude_none=True) for repository in repositories],
        }
        project: dict[str, Any] = await client.post("/projects", json=body)
        return {**project, "runner_setup": RUNNER_SETUP}

    @tool(
        mcp,
        annotations=WRITE,
        description=(
            "Altera o nome, a descrição ou write_adrs (gravação das ADRs dos épicos aprovados) de um projeto; só os campos enviados mudam. Para editar os repositórios "
            "vinculados, use add_project_repository, update_project_repository e unlink_project_repository."
        ),
    )
    async def update_project(
        project_id: ProjectId,
        name: Annotated[str | None, Field(description="Novo nome.")] = None,
        description: Annotated[str | None, Field(description="Nova descrição (texto vazio remove).")] = None,
        write_adrs: Annotated[
            bool | None,
            Field(description="Liga ou desliga a gravação das ADRs dos épicos aprovados; omitido, não altera."),
        ] = None,
    ) -> dict[str, Any]:
        fields: dict[str, Any] = {"name": name, "description": description, "write_adrs": write_adrs}
        body = {key: value for key, value in fields.items() if value is not None}
        result: dict[str, Any] = await client.patch(f"/projects/{project_id}", json=body)
        return result

    @tool(
        mcp,
        annotations=WRITE,
        description=(
            "Adiciona um repositório GitHub ao projeto, validando o acesso do usuário no GitHub. Adicionar de novo um "
            "repositório já desvinculado reativa o mesmo vínculo e preserva o histórico."
        ),
    )
    async def add_project_repository(
        project_id: ProjectId,
        repo_url: Annotated[str, Field(description="URL do repositório GitHub (https://github.com/<dono>/<repo>).")],
        alias: Annotated[
            str | None, Field(description="Rótulo curto único do vínculo (ex.: api); omitido, usa dono/repositório.")
        ] = None,
        default_branch: Annotated[str, Field(description="Branch base dos épicos e cards deste repositório.")] = "main",
        worktree_setup_command: Annotated[
            str | None,
            Field(description="Comando executado dentro de cada worktree nova, antes dos agentes; texto vazio remove."),
        ] = None,
        adr_dir: Annotated[
            str,
            Field(
                description=(
                    "Diretório do repositório onde as ADRs dos épicos aprovados são gravadas (relativo, sem '..'); "
                    "só é usado quando write_adrs do projeto é true."
                )
            ),
        ] = "docs/adr",
    ) -> dict[str, Any]:
        repository = ProjectRepositoryInput(
            repo_url=repo_url,
            alias=alias,
            default_branch=default_branch,
            worktree_setup_command=worktree_setup_command,
            adr_dir=adr_dir,
        )
        result: dict[str, Any] = await client.post(
            f"/projects/{project_id}/repositories", json=repository.model_dump(exclude_none=True)
        )
        return result

    @tool(
        mcp,
        annotations=WRITE,
        description=(
            "Altera o alias, a branch base, o comando de preparo das worktrees ou o diretório de ADRs de um vínculo de "
            "repositório; só os campos enviados mudam e a URL do repositório é imutável. Texto vazio em alias ou "
            "worktree_setup_command remove o valor."
        ),
    )
    async def update_project_repository(
        project_id: ProjectId,
        repository_id: RepositoryId,
        alias: Annotated[
            str | None, Field(description="Novo rótulo curto único do vínculo; texto vazio remove o alias.")
        ] = None,
        default_branch: Annotated[str | None, Field(description="Nova branch base dos épicos e cards.")] = None,
        worktree_setup_command: Annotated[
            str | None,
            Field(description="Novo comando executado dentro de cada worktree nova; texto vazio remove."),
        ] = None,
        adr_dir: Annotated[
            str | None,
            Field(description="Novo diretório de ADRs do repositório (relativo, sem '..'); só é usado quando write_adrs do projeto é true."),
        ] = None,
    ) -> dict[str, Any]:
        fields = {
            "alias": alias,
            "default_branch": default_branch,
            "worktree_setup_command": worktree_setup_command,
            "adr_dir": adr_dir,
        }
        body = {key: value for key, value in fields.items() if value is not None}
        result: dict[str, Any] = await client.patch(
            f"/projects/{project_id}/repositories/{repository_id}", json=body
        )
        return result

    @tool(
        mcp,
        annotations=WRITE,
        description=(
            "Desvincula um repositório do projeto. O vínculo fica somente leitura e preserva histórico e uso; a "
            "resposta lista blockers (cards e épicos abertos) que impedem a operação, assim como o último vínculo "
            "ativo. Para reativar, adicione de novo o mesmo repositório com add_project_repository."
        ),
    )
    async def unlink_project_repository(project_id: ProjectId, repository_id: RepositoryId) -> None:
        await client.delete(f"/projects/{project_id}/repositories/{repository_id}")

    # ---------- agent tags ----------

    @tool(
        mcp,
        annotations=WRITE,
        description=(
            "Cria uma tag no catálogo global de agentes (compartilhado por todos os projetos). "
            "O nome é único sem diferenciar espaços nas pontas, maiúsculas ou acentos (1 a 40 caracteres); "
            "se color for omitida, o servidor escolhe a cor menos usada da paleta."
        ),
    )
    async def create_agent_tag(
        name: Annotated[str, Field(description="Nome da tag (1 a 40 caracteres, único sem acentos/maiúsculas).")],
        color: Annotated[
            TagColor | None,
            Field(description="Cor da paleta fixa (slate, violet, indigo, teal, pink, fuchsia, coral ou lime)."),
        ] = None,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {"name": name, "color": color}
        result: dict[str, Any] = await client.post("/agent-tags", json=body)
        return result

    @tool(
        mcp,
        annotations=WRITE,
        description=(
            "Atualiza o nome e/ou a cor de uma tag do catálogo global de agentes. "
            "Informe ao menos um de name ou color; apenas os campos enviados mudam."
        ),
    )
    async def update_agent_tag(
        tag_id: TagId,
        name: Annotated[
            str | None, Field(description="Novo nome da tag (1 a 40 caracteres, único sem acentos/maiúsculas).")
        ] = None,
        color: Annotated[
            TagColor | None,
            Field(description="Nova cor da paleta fixa (slate, violet, indigo, teal, pink, fuchsia, coral ou lime)."),
        ] = None,
    ) -> dict[str, Any]:
        if name is None and color is None:
            raise ToolError(
                "validacao",
                "informe ao menos um de name ou color",
                detalhes={"campos": [{"campo": "name", "regra": "name ou color é obrigatório"}]},
            )
        body: dict[str, Any] = {"name": name, "color": color}
        result: dict[str, Any] = await client.patch(f"/agent-tags/{tag_id}", json=body)
        return result

    @tool(
        mcp,
        annotations=DESTRUCTIVE,
        description=(
            "Exclui uma tag do catálogo global de agentes (operação irreversível). "
            "Se a tag não estiver vinculada a nenhum agente, exclui diretamente mesmo sem confirm=true. "
            "Se estiver em uso e confirm=false, retorna conflito (tag_in_use) com agent_count, global_agent_count e project_count; "
            "confirme com o usuário e então chame com confirm=true para excluir e desvincular."
        ),
    )
    async def delete_agent_tag(
        tag_id: TagId,
        confirm: Annotated[
            bool,
            Field(description="true para confirmar a exclusão mesmo quando a tag está vinculada a agentes."),
        ] = False,
    ) -> None:
        await client.delete(f"/agent-tags/{tag_id}", params={"confirm": "true" if confirm else "false"})

    # ---------- agents ----------

    @tool(
        mcp,
        annotations=WRITE,
        description=(
            "Cadastra um agente no catálogo do projeto (ou global para todos os projetos com is_global=true; project_id continua obrigatório na chamada). "
            "Depois, coloque-o num pipeline do projeto ou numa coluna com set_pipeline. "
            f"can_write=true permite que o agente altere arquivos e faça commits; model_id aceita apenas modelos com {CLI_HARNESSES}. "
            "fallback_model_id e fallback_effort definem o modelo de fallback e o esforço dele, validados pela API como na interface web. "
            "tag_ids vincula tags do catálogo global (list_agent_tags) sem afetar a execução. "
            "skills e actions são regra: o agente usa só o que está listado, e um agente novo nasce sem nenhuma ação nem skill."
        ),
    )
    async def create_agent(
        project_id: ProjectId,
        name: AgentName,
        prompt: Prompt,
        description: Description = None,
        model_id: ModelId = None,
        skills: Skills = None,
        actions: Actions = None,
        command: Command = None,
        fallback_model_id: FallbackModelId = None,
        fallback_effort: FallbackEffort = None,
        can_write: Annotated[bool, Field(description="true para o agente poder escrever no repositório.")] = False,
        is_global: Annotated[
            bool,
            Field(description="true para criar agente global reutilizável em todos os projetos; omitido ou false, fica restrito ao projeto."),
        ] = False,
        tag_ids: TagIds = None,
    ) -> dict[str, Any]:
        body = {
            "name": name,
            "prompt": prompt,
            "description": description,
            "model_id": model_id,
            "skills": skills,
            "actions": actions,
            "command": command,
            "fallback_model_id": fallback_model_id,
            "fallback_effort": fallback_effort,
            "can_write": can_write,
            "is_global": is_global,
            "tag_ids": tag_ids,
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
            "clear_fallback_effort=true os removem. As regras do fallback são validadas pela API como na interface web. "
            "tag_ids substitui as tags vinculadas (omitido mantém as atuais e [] remove todas), sem criar nova versão do agente. "
            "skills e actions são regra e valem para todos os projetos em agente global; alterá-las cria nova versão do agente, e actions=[] limpa a seleção."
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
        actions: Actions = None,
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
        tag_ids: TagIds = None,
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
            "actions": actions,
            "command": command,
            "fallback_model_id": fallback_model_id,
            "fallback_effort": fallback_effort,
            "can_write": can_write,
            "is_global": is_global,
            "tag_ids": tag_ids,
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
            "faz todos os agentes da coluna receberem o handoff da última coluna que produziu, com as referências "
            "(arquivos, commits, PR e checks). Só as flags enviadas mudam; envie ao menos uma. A coluna "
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
