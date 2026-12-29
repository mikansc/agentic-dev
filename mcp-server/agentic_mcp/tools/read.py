"""Read operations (US1, FR-003): every one is readOnlyHint and works with a `read` token."""

from typing import Annotated, Any, Literal

from mcp.server.mcpserver import MCPServer
from pydantic import Field

from agentic_mcp.client import ApiClient, ToolError
from agentic_mcp.results import LOG_LIMITS, paginate, truncate_fields
from agentic_mcp.tools._common import (
    CLI_HARNESSES,
    READ_ONLY,
    AgentId,
    BoardRef,
    CardId,
    CardProjectId,
    ColumnParam,
    EpicId,
    Limit,
    Offset,
    ProjectId,
    tool,
)
from agentic_mcp.tools.boards import resolve_board, resolve_card

PROJECT_FIELDS = ("id", "name", "description", "write_adrs", "repositories")
MODEL_FIELDS = ("id", "title", "identifier", "harness", "instructor_mode", "available_efforts")
# Scalar fields of a run's fallback (backend FallbackInfo, epic f80aaa16 D5/D10): no usage and no primary logs,
# which stay in the UI (GET /cards/{card_id}/runs/{run_id}/fallback-logs).
FALLBACK_FIELDS = (
    "status",
    "reason_code",
    "reason_summary",
    "model",
    "title",
    "harness",
    "effort",
    "error",
    "primary_model",
    "primary_harness",
    "primary_effort",
    "primary_error",
    "primary_logs_available",
    "primary_logs_truncated",
)
# The API returns at most this many log lines (the most recent ones).
LOG_FETCH = 2000
UI_HINT = "o texto completo está na interface web do Agentic Dev."
# Column order of a board without custom columns, used when the cards do not say their board.
DEFAULT_COLUMNS = ("backlog", "todo", "doing", "review", "staging", "production")
# Stable API keys of the card type; the UI shows the Portuguese labels.
CARD_TYPE_VALUES = "task (Tarefa), epic (Épico), bug (Bug) e study (Estudo)"


def _board_order(columns: list[str]) -> Any:
    """Cards by the position of their column on the board (feature 026), then by position in it."""

    def key(card: dict[str, Any]) -> tuple[int, int]:
        column = card.get("column")
        rank = columns.index(column) if column in columns else len(columns)
        return rank, int(card.get("position") or 0)

    return key


def _chronological(runs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The API lists the most recent job first (steps in order); reverse the jobs, keep the steps."""
    jobs: dict[Any, list[dict[str, Any]]] = {}
    for run in runs:
        jobs.setdefault(run.get("job_id"), []).append(run)
    return [run for job in reversed(list(jobs.values())) for run in job]


def _fallback_view(fallback: dict[str, Any] | None) -> dict[str, Any] | None:
    return None if fallback is None else {k: fallback.get(k) for k in FALLBACK_FIELDS}


def _run_view(run: dict[str, Any]) -> dict[str, Any]:
    snapshot = run.get("agent_snapshot") or {}
    return {
        "id": run.get("id"),
        "job_id": run.get("job_id"),
        "step_index": run.get("step_index"),
        "target": run.get("target"),
        "agent": snapshot.get("name"),
        "agent_id": run.get("agent_id"),
        "status": run.get("status"),
        "response": run.get("output", ""),
        "error": run.get("error"),
        "outcome": run.get("outcome"),
        "outcome_reason": run.get("outcome_reason"),
        "warnings": run.get("warnings", []),
        "skills_called": run.get("skills_called", []),
        "fallback": _fallback_view(run.get("fallback")),
        "started_at": run.get("started_at"),
        "finished_at": run.get("finished_at"),
    }


def register(mcp: MCPServer, client: ApiClient) -> None:
    # ---------- user, projects and settings ----------

    @tool(
        mcp,
        annotations=READ_ONLY,
        description=(
            "Mostra quem é o usuário do token: login do GitHub, nome, email, papel (admin ou member), permissões, "
            "método de autenticação e escopo do token (read = somente leitura, write = leitura e escrita). "
            "Use para saber o que o token permite."
        ),
    )
    async def get_current_user() -> dict[str, Any]:
        result: dict[str, Any] = await client.get("/me")
        return result

    @tool(
        mcp,
        annotations=READ_ONLY,
        description=(
            "Lista os projetos do Agentic Dev com id, nome, descrição, write_adrs (se as ADRs dos épicos aprovados "
            "são gravadas nos repositórios) e repositórios vinculados (cada um com URL, rótulo, branch base, comando "
            "de preparo das worktrees e diretório de ADRs, usado só quando write_adrs é true). Comece por aqui para descobrir "
            "o project_id usado nas outras operações."
        ),
    )
    async def list_projects(limit: Limit = None, offset: Offset = 0) -> dict[str, Any]:
        projects = await client.get("/projects")
        return paginate([{k: p.get(k) for k in PROJECT_FIELDS} for p in projects], limit, offset)

    @tool(
        mcp,
        annotations=READ_ONLY,
        description=(
            "Detalhes de um projeto: nome, descrição, write_adrs (se as ADRs dos épicos aprovados são gravadas nos "
            "repositórios) e a lista de repositórios vinculados, cada um com URL, rótulo, branch base, comando de "
            "preparo das worktrees e diretório de ADRs (usado só quando write_adrs é true)."
        ),
    )
    async def get_project(project_id: ProjectId) -> dict[str, Any]:
        result: dict[str, Any] = await client.get(f"/projects/{project_id}")
        return result

    @tool(
        mcp,
        annotations=READ_ONLY,
        description=(
            "Lista os repositórios ativos vinculados ao projeto, em ordem de exibição: URL, slug, rótulo (alias ou "
            "dono/repositório), branch base, comando de preparo das worktrees e diretório de ADRs (usado só quando "
            "o write_adrs do projeto é true)."
        ),
    )
    async def list_project_repositories(
        project_id: ProjectId, limit: Limit = None, offset: Offset = 0
    ) -> dict[str, Any]:
        return paginate(await client.get(f"/projects/{project_id}/repositories"), limit, offset)

    @tool(
        mcp,
        annotations=READ_ONLY,
        description=(
            "Configurações globais da instância: nome da instância, o avanço automático padrão de cada coluna "
            "para novos projetos e o modelo padrão opcional para saídas estruturadas "
            "(structured_output_model_id e structured_output_model). Somente leitura pelo MCP."
        ),
    )
    async def get_global_settings() -> dict[str, Any]:
        result: dict[str, Any] = await client.get("/settings")
        return result

    # ---------- epics ----------

    @tool(
        mcp,
        annotations=READ_ONLY,
        description=(
            "Lista os épicos de um projeto, com o estado de cada um (planning, preparing, executing, "
            "completed…) e o progresso dos cards. Por padrão mostra só os ativos; use "
            "archived=true para ver os arquivados."
        ),
    )
    async def list_epics(
        project_id: ProjectId,
        archived: Annotated[bool, Field(description="true para listar os épicos arquivados em vez dos ativos.")] = False,
        limit: Limit = None,
        offset: Offset = 0,
    ) -> dict[str, Any]:
        suffix = "/archived" if archived else ""
        return paginate(await client.get(f"/projects/{project_id}/epics{suffix}"), limit, offset)

    @tool(
        mcp,
        annotations=READ_ONLY,
        description=(
            "Abre um épico: objetivo, PRD, épico técnico (resumo e decisões, cada uma com os requisitos que "
            "atende), aprovações, os cards do Kanban, write_adrs (modo de ADRs congelado no épico) e o estado do "
            "comentário de ADRs de cada repositório (adr_comment_*). Textos muito longos vêm cortados (truncated: true)."
        ),
    )
    async def get_epic(project_id: ProjectId, epic_id: EpicId) -> dict[str, Any]:
        result: dict[str, Any] = truncate_fields(await client.get(f"/projects/{project_id}/epics/{epic_id}"), hint=UI_HINT)
        return result

    @tool(
        mcp,
        annotations=READ_ONLY,
        description=(
            "Relatório de uma página do épico: PRD, decisões técnicas, resumo das execuções, último resultado de "
            "cada agente e cards. Para épicos arquivados, devolve o retrato salvo no arquivamento."
        ),
    )
    async def get_epic_report(project_id: ProjectId, epic_id: EpicId) -> dict[str, Any]:
        result: dict[str, Any] = truncate_fields(
            await client.get(f"/projects/{project_id}/epics/{epic_id}/report"), hint=UI_HINT
        )
        return result

    # ---------- Kanban and cards ----------

    @tool(
        mcp,
        annotations=READ_ONLY,
        description=(
            "Um quadro Kanban do projeto (board_id; omitido, o quadro padrão): cards ativos dos épicos ativos e "
            "cards avulsos (sem épico), ordenados por coluna e posição, com chave (ex.: SPEC-7), tipo (type: "
            f"{CARD_TYPE_VALUES}), status, branch e a flag Execução Agêntica (agentic_execution). "
            "Filtre por épico (epic_id), só avulsos (standalone) e/ou por coluna (column); "
            "include_archived=true inclui os cards já implantados."
        ),
    )
    async def get_kanban_board(
        project_id: ProjectId,
        board_id: BoardRef = None,
        epic_id: Annotated[str | None, Field(description="Mostra só os cards deste épico (UUID).")] = None,
        column: Annotated[ColumnParam | None, Field(description="Mostra só os cards desta coluna.")] = None,
        standalone: Annotated[bool, Field(description="true para mostrar só os cards avulsos (sem épico).")] = False,
        include_archived: Annotated[
            bool, Field(description="true para incluir os cards arquivados (já implantados em Production).")
        ] = False,
        limit: Limit = None,
        offset: Offset = 0,
    ) -> dict[str, Any]:
        # Omitted, the API answers with the default board.
        board = await resolve_board(client, project_id, board_id) if board_id is not None else None
        params = {
            "board_id": board,
            "epic_id": epic_id,
            "standalone": standalone or None,
            "include_archived": include_archived or None,
        }
        cards = await client.get(f"/projects/{project_id}/board", params=params)
        if column is not None:
            cards = [card for card in cards if card.get("column") == column]
        columns = list(DEFAULT_COLUMNS)
        board_of_cards = board or (cards[0].get("board_id") if cards else None)
        if board_of_cards is not None:
            columns = [c["key"] for c in (await client.get(f"/boards/{board_of_cards}/columns"))["columns"]]
        return paginate(sorted(cards, key=_board_order(columns)), limit, offset)

    @tool(
        mcp,
        annotations=READ_ONLY,
        description=(
            "Lista os cards de um épico, em qualquer quadro, com o tipo (type: "
            f"{CARD_TYPE_VALUES}), os requisitos (requirement_refs), as decisões "
            "(decision_keys) que cada um atende, o PR do card (pr_url) e a flag Execução Agêntica "
            "(agentic_execution); inclui os arquivados (já implantados) por "
            "padrão. Use include_archived=false para ver só os que estão no quadro."
        ),
    )
    async def list_epic_cards(
        epic_id: EpicId,
        include_archived: Annotated[bool, Field(description="Inclui os cards arquivados (padrão true).")] = True,
        limit: Limit = None,
        offset: Offset = 0,
    ) -> dict[str, Any]:
        params = {"include_archived": "true" if include_archived else "false"}
        return paginate(await client.get(f"/epics/{epic_id}/cards", params=params), limit, offset)

    @tool(
        mcp,
        annotations=READ_ONLY,
        description=(
            "Detalhes de um card: tipo (type: "
            f"{CARD_TYPE_VALUES}), título, descrição, coluna, status, branch, commit, último resumo, último erro "
            "e se a Execução Agêntica está ligada (agentic_execution); "
            "cards de épico trazem os requisitos (requirement_refs), as decisões (decision_keys) e o PR (pr_url)."
        ),
    )
    async def get_card(card_id: CardId, project_id: CardProjectId = None) -> dict[str, Any]:
        card_id = await resolve_card(client, card_id, project_id)
        result: dict[str, Any] = await client.get(f"/cards/{card_id}")
        return result

    @tool(
        mcp,
        annotations=READ_ONLY,
        description=(
            "Histórico de execuções dos agentes em um card, em ordem cronológica: agente, status, resposta, "
            "avisos, outcome/outcome_reason e job_id. Um run com `outcome=\"error\"` parou a cadeia (o agente "
            "declarou erro ou a execução falhou). fallback, nulo quando o modelo de fallback não foi acionado, resume "
            "a tentativa de fallback (status, reason_code, modelo, esforço e erro do principal e do fallback) sem os "
            "logs do principal, visíveis só na interface. Use o job_id em get_card_logs para ver os logs de uma execução."
        ),
    )
    async def list_card_runs(card_id: CardId, limit: Limit = None, offset: Offset = 0, project_id: CardProjectId = None) -> dict[str, Any]:
        card_id = await resolve_card(client, card_id, project_id)
        runs = await client.get(f"/cards/{card_id}/runs")
        page = paginate([_run_view(run) for run in _chronological(runs)], limit, offset)
        result: dict[str, Any] = truncate_fields(page, hint=UI_HINT)
        return result

    @tool(
        mcp,
        annotations=READ_ONLY,
        description=(
            "Agentes da coluna atual do card, na ordem da cadeia, com o status da execução mais recente de cada um "
            "(incluindo `outcome`/`outcome_reason` e o resumo `fallback`, como em list_card_runs) e se podem ser executados isoladamente (can_run, com o motivo "
            "em run_blocked_reason), reiniciados (can_restart) ou parados (can_stop); isolated_step_index indica o "
            "Play pendente ou em execução. Use antes de run_card_agent (Play de um agente), restart_card_agent "
            "(reiniciar do passo até o fim) ou stop_card_agent."
        ),
    )
    async def get_card_chain(card_id: CardId, project_id: CardProjectId = None) -> dict[str, Any]:
        card_id = await resolve_card(client, card_id, project_id)
        chain: dict[str, Any] = await client.get(f"/cards/{card_id}/chain")
        steps = [
            {**step, "latest_run": None if step.get("latest_run") is None else _run_view(step["latest_run"])}
            for step in chain.get("steps", [])
        ]
        result: dict[str, Any] = truncate_fields({**chain, "steps": steps}, hint=UI_HINT)
        return result
    @tool(
        mcp,
        annotations=READ_ONLY,
        description=(
            "Logs (stdout, stderr e sistema) das execuções de um card, em ordem. Traz as 2000 linhas mais recentes, "
            "paginadas de 200 em 200; filtre por job_id para uma execução. older_available=true indica que há "
            "linhas mais antigas, visíveis só na interface."
        ),
    )
    async def get_card_logs(
        card_id: CardId,
        project_id: CardProjectId = None,
        job_id: Annotated[str | None, Field(description="Só os logs desta execução (job_id de list_card_runs).")] = None,
        limit: Annotated[int | None, Field(description="Linhas por página (padrão 200, máximo 2000).")] = None,
        offset: Offset = 0,
    ) -> dict[str, Any]:
        card_id = await resolve_card(client, card_id, project_id)
        lines = await client.get(f"/cards/{card_id}/logs", params={"limit": LOG_FETCH, "job_id": job_id})
        page = paginate(lines, limit, offset, limits=LOG_LIMITS)
        page["older_available"] = len(lines) >= LOG_FETCH
        hint = "use job_id para ver uma execução por vez ou veja o log completo na interface."
        result: dict[str, Any] = truncate_fields(page, hint=hint)
        return result

    # ---------- agents and pipelines ----------

    @tool(
        mcp,
        annotations=READ_ONLY,
        description=(
            "Lista o catálogo global de tags de agentes compartilhado por todos os projetos: id, name, color e "
            "contagens reais de uso (agent_count, global_agent_count e project_count). Use para descobrir tag_id "
            "ao filtrar list_agents ou vincular tags em create_agent e update_agent."
        ),
    )
    async def list_agent_tags(limit: Limit = None, offset: Offset = 0) -> dict[str, Any]:
        return paginate(await client.get("/agent-tags"), limit, offset)

    @tool(
        mcp,
        annotations=READ_ONLY,
        description=(
            "Lista o catálogo de agentes disponíveis para o projeto (locais do projeto e agentes globais com is_global=true e project_id nulo; project_id continua obrigatório na chamada): "
            "nome, descrição, modelo (model_id e o objeto model, nulos no modelo padrão), modelo de fallback e esforço dele "
            "(fallback_model_id, fallback_model e fallback_effort, nulos sem fallback), tags, skills e actions (a seleção é regra: só o que está listado), se pode escrever, is_global, project_id e quantos usos tem no projeto. "
            "Aceita filtros opcionais: scope (all, project ou global), q (busca textual), tag_ids (UUIDs), tag_mode (and ou or) e untagged (somente agentes sem tags; não combina com tag_ids)."
        ),
    )
    async def list_agents(
        project_id: ProjectId,
        scope: Annotated[
            Literal["all", "project", "global"],
            Field(description="Escopo dos agentes: all (padrão), project (locais) ou global (globais)."),
        ] = "all",
        q: Annotated[
            str | None,
            Field(description="Busca textual (sem diferenciar maiúsculas ou acentos) em nome, descrição, modelo e skills."),
        ] = None,
        tag_ids: Annotated[
            list[str] | None,
            Field(description="Filtra agentes pelas tags (IDs UUID de list_agent_tags). Não combina com untagged=true."),
        ] = None,
        tag_mode: Annotated[
            Literal["and", "or"],
            Field(description="Como combinar tag_ids: and (todas as tags, padrão) ou or (qualquer uma)."),
        ] = "and",
        untagged: Annotated[
            bool,
            Field(description="true para listar apenas agentes sem nenhuma tag. Não combina com tag_ids."),
        ] = False,
        limit: Limit = None,
        offset: Offset = 0,
    ) -> dict[str, Any]:
        if untagged and tag_ids:
            raise ToolError(
                "validacao",
                "não combine untagged=true com tag_ids",
                detalhes={"campos": [{"campo": "untagged", "regra": "não combina com tag_ids"}]},
            )
        params: dict[str, Any] = {
            "scope": scope if scope != "all" else None,
            "q": q,
            "tag_ids": tag_ids or None,
            "tag_mode": tag_mode if tag_mode != "and" else None,
            "untagged": "true" if untagged else None,
        }
        return paginate(await client.get(f"/projects/{project_id}/agents", params=params), limit, offset)

    @tool(
        mcp,
        annotations=READ_ONLY,
        description=(
            "Detalhes de um agente (local ou global, com is_global e project_id nulo quando global; project_id continua obrigatório na chamada), "
            "com o prompt completo, o modelo (model_id e o objeto model, nulos no modelo padrão), o modelo de fallback e o esforço dele "
            "(fallback_model_id, fallback_model e fallback_effort, nulos sem fallback), as tags vinculadas (tags), as skills e as actions selecionadas (a lista é regra) e onde ele é usado (usages, incluindo pipelines e colunas de outros projetos quando global)."
        ),
    )
    async def get_agent(project_id: ProjectId, agent_id: AgentId) -> dict[str, Any]:
        result: dict[str, Any] = await client.get(f"/projects/{project_id}/agents/{agent_id}")
        return result

    @tool(
        mcp,
        annotations=READ_ONLY,
        description=(
            "Lista o catálogo de modelos da instância: ID, título, identificador, harness, instructor_mode e os níveis "
            "de esforço aceitos (available_efforts, vazio quando o modelo não aceita esforço). "
            f"Apenas modelos com {CLI_HARNESSES} podem ser informados como model_id ou "
            "fallback_model_id em create_agent e update_agent, e fallback_effort deve ser um dos available_efforts do "
            'modelo de fallback (modelos com harness="litellm" não servem para agentes: são exclusivos da API de saídas estruturadas da plataforma).'
        ),
    )
    async def list_models(limit: Limit = None, offset: Offset = 0) -> dict[str, Any]:
        models = await client.get("/models")
        return paginate([{k: m.get(k) for k in MODEL_FIELDS} for m in models], limit, offset)

    @tool(
        mcp,
        annotations=READ_ONLY,
        description=(
            "Catálogo das operações do Agentic Dev: os grupos selecionáveis (id, rótulo e as operações de cada um) "
            "e as operações sempre bloqueadas, cada uma com o motivo (irreversivel, configuracao ou aprovacao). "
            "Use para saber o que cada grupo libera e o que nenhum agente pode chamar."
        ),
    )
    async def list_agent_actions() -> dict[str, Any]:
        result: dict[str, Any] = await client.get("/agent-actions")
        return result

    @tool(
        mcp,
        annotations=READ_ONLY,
        description=(
            "Pipelines do projeto: o agente do Discover (discover), do refinamento técnico (technical) e da geração "
            "de cards (card_generation) e, de um quadro Kanban (board_id; omitido, o quadro padrão), os agentes de "
            "cada coluna, em ordem, se a coluna avança automaticamente (auto_advance) e se ela produz e consome "
            "handoff (handoff_produces, handoff_consumes)."
        ),
    )
    async def get_pipeline(project_id: ProjectId, board_id: BoardRef = None) -> dict[str, Any]:
        result: dict[str, Any] = await client.get(f"/projects/{project_id}/pipeline")
        board = await resolve_board(client, project_id, board_id)
        steps = (await client.get(f"/boards/{board}/pipeline"))["columns"]
        columns = (await client.get(f"/boards/{board}/columns"))["columns"]
        result["board_id"] = board
        result["columns"] = {
            c["key"]: {
                "name": c["name"],
                "steps": steps.get(c["key"], []),
                "auto_advance": c["auto_advance"],
                "handoff_produces": c.get("handoff_produces", False),
                "handoff_consumes": c.get("handoff_consumes", False),
            }
            for c in columns
        }
        return result
