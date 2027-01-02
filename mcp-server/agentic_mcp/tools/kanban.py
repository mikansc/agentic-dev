"""Operate the Kanban (US3, FR-005). Moving a card goes through the same route as the UI, so the
column's agents are dispatched and auto-advance applies exactly as on the web. Cards can also be
created, edited and deleted straight on the board, with or without an epic (feature 014)."""

from typing import Annotated, Any

from mcp.server.mcpserver import MCPServer
from pydantic import Field

from agentic_mcp.client import ApiClient, ToolError
from agentic_mcp.tools.boards import resolve_board, resolve_board_ref, resolve_card, resolve_repository_ref
from agentic_mcp.tools._common import (
    DESTRUCTIVE,
    READ_ONLY,
    WRITE,
    BoardRef,
    CardId,
    CardProjectId,
    ChainAgentId,
    ColumnParam,
    ProjectId,
    StepIndex,
    tool,
)

HandoffAgentId = Annotated[
    str, Field(description="ID (UUID) do agente produtor do handoff. Veja get_card_handoff ou get_agent.")
]
HandoffItems = Annotated[
    list[str] | None,
    Field(description="Itens da lista (texto não vazio cada); pode ser vazia ou omitida conforme o manifesto do agente."),
]

DecisionKeys = Annotated[
    list[str] | None,
    Field(
        description=(
            "Chaves das decisões do épico técnico vinculadas ao card (ex.: D2). Lista vazia limpa o vínculo; "
            "omitida, não muda (no update) ou fica sem vínculo manual (no create)."
        )
    ),
]
RequirementRefs = Annotated[
    list[str] | None,
    Field(
        description=(
            "Referências de requisitos do PRD vinculadas ao card (ex.: RF-18). Lista vazia limpa o vínculo; "
            "omitida, não muda (no update) ou fica sem vínculo manual (no create)."
        )
    ),
]

CONFIRM_DELETE = "excluir é definitivo; confirme com confirm=true após verificar com o usuário"
NOT_EDITABLE = "só cards no Backlog, sem execução em andamento ou em fila; caso contrário a resposta é conflito/card_not_editable"
TYPE_VALUES = "task (Tarefa), epic (Épico), bug (Bug) e study (Estudo)"


def register(mcp: MCPServer, client: ApiClient) -> None:
    @tool(
        mcp,
        annotations=WRITE,
        description=(
            "Cria um card no Backlog de um quadro Kanban do projeto (board_id; omitido, o quadro padrão). Informe "
            "epic_id para vinculá-lo a um épico ativo, em qualquer quadro; sem ele, o card é avulso. O tipo do card "
            f"vem em type: {TYPE_VALUES}; omitido, a API cria task (Tarefa). "
            "Um épico ativo (não arquivado e status diferente de completed) aceita no máximo um card type=epic "
            "(conflito/epic_card_already_exists se já houver outro; conflito/epic_state se concluído), e "
            "cards type=epic exigem epic_id válido vinculado (validacao se omitido). "
            "agentic_execution=false cria o card com a Execução Agêntica desligada: os disparos automáticos não "
            "rodam os agentes da coluna até uma execução manual; omitida, a flag fica ligada. "
            "Opcionalmente, informe github_issue_number (inteiro positivo, '#123' ou URL da issue do GitHub) para "
            "vincular uma issue ao card. "
            "decision_keys (chaves de decisões do épico técnico, ex.: D2) e requirement_refs (referências de "
            "requisitos do PRD, ex.: RF-18) vinculam o card manualmente a decisões e requisitos do épico; valem "
            "no modo isolado, em qualquer coluna, e a API valida as chaves e referências com as mesmas regras da web."
        ),
    )
    async def create_card(
        project_id: ProjectId,
        title: Annotated[str, Field(description="Título do card (1 a 300 caracteres).")],
        description: Annotated[str | None, Field(description="Descrição do card, em markdown.")] = None,
        type: Annotated[
            str | None,
            Field(description=f"Tipo do card: {TYPE_VALUES}; omitido, Tarefa (task)."),
        ] = None,
        epic_id: Annotated[
            str | None,
            Field(
                description=(
                    "Épico ativo do projeto ao qual vincular o card (UUID); obrigatório quando type=epic, "
                    "omita para card avulso de outros tipos."
                )
            ),
        ] = None,
        agentic_execution: Annotated[
            bool | None,
            Field(
                description=(
                    "Execução Agêntica: false desliga os disparos automáticos; omitida, fica ligada (true), "
                    "exceto em cards type=epic (sempre false)."
                )
            ),
        ] = None,
        github_issue_number: Annotated[
            int | str | None,
            Field(
                description=(
                    "Número da issue do GitHub associada ao card (inteiro positivo, '#123' ou URL da issue); "
                    "omitido, sem vínculo."
                )
            ),
        ] = None,
        repository_id: Annotated[
            str | None,
            Field(
                description=(
                    "Repositório alvo do card: ID (UUID) ou rótulo do vínculo ativo do projeto. Omitido, usa o "
                    "padrão do quadro ou o único vínculo ativo."
                )
            ),
        ] = None,
        decision_keys: DecisionKeys = None,
        requirement_refs: RequirementRefs = None,
        board_id: BoardRef = None,
    ) -> dict[str, Any]:
        # Omitted, the API uses the default board.
        board = await resolve_board(client, project_id, board_id) if board_id is not None else None
        repo = await resolve_repository_ref(client, project_id, repository_id)
        body = {
            "title": title,
            "description": description,
            "type": type,
            "epic_id": epic_id,
            "agentic_execution": agentic_execution,
            "github_issue_number": github_issue_number,
            "repository_id": repo,
            "board_id": board,
            "decision_keys": decision_keys,
            "requirement_refs": requirement_refs,
        }
        result: dict[str, Any] = await client.post(f"/projects/{project_id}/cards", json=body)
        return result

    @tool(
        mcp,
        annotations=WRITE,
        description=(
            "Edita título, descrição, tipo, vínculo com issue do GitHub (github_issue_number ou "
            "clear_github_issue=true) e o vínculo com um épico ativo (cria, troca ou remove). O tipo vem em "
            f"type: {TYPE_VALUES}. Um payload só com type reclassifica o card em qualquer coluna e status, inclusive "
            "card arquivado, sem confirm — exceto para type=epic, que é recusado em card arquivado ou com job "
            "ativo/em fila (permitido em card idle no Backlog). Cada épico ativo (não concluído) aceita no máximo um "
            "card type=epic (conflito/epic_card_already_exists se já houver outro; conflito/epic_state se concluído), "
            "cards type=epic exigem epic_id válido (unlink=true é recusado enquanto o tipo permanecer epic; "
            "reclassificar um card avulso para epic exige informar epic_id) e a conversão para epic desliga "
            "agentic_execution; "
            f"com type e outro campo, vale {NOT_EDITABLE}. "
            "decision_keys e requirement_refs substituem os vínculos manuais do card com decisões do épico técnico "
            "e requisitos do PRD: lista vazia ([]) limpa o vínculo e omitir mantém; valem no modo isolado, em "
            "qualquer coluna, e são limpos automaticamente ao trocar de épico. A API aplica as mesmas validações "
            "da web. Envie só o que muda."
        ),
    )
    async def update_card(
        card_id: CardId,
        title: Annotated[str | None, Field(description="Novo título (1 a 300 caracteres).")] = None,
        description: Annotated[str | None, Field(description="Nova descrição, em markdown.")] = None,
        type: Annotated[
            str | None,
            Field(
                description=(
                    f"Novo tipo do card: {TYPE_VALUES}. Só type vale em qualquer coluna e status, inclusive card "
                    "arquivado; com outros campos, vale a regra do Backlog."
                )
            ),
        ] = None,
        epic_id: Annotated[
            str | None, Field(description="Épico ativo do mesmo projeto ao qual vincular o card (UUID).")
        ] = None,
        unlink: Annotated[
            bool,
            Field(description="true para desvincular o card do épico (vira card avulso; recusado se o tipo resultante for epic)."),
        ] = False,
        github_issue_number: Annotated[
            int | str | None,
            Field(description="Número da issue do GitHub associada ao card (inteiro positivo, '#123' ou URL da issue)."),
        ] = None,
        clear_github_issue: Annotated[
            bool,
            Field(description="true para remover o vínculo com a issue do GitHub (envia github_issue_number=null)."),
        ] = False,
        repository_id: Annotated[
            str | None,
            Field(
                description=(
                    "Novo repositório alvo do card: ID (UUID) ou rótulo do vínculo ativo do projeto "
                    "(permitido apenas no Backlog)."
                )
            ),
        ] = None,
        decision_keys: DecisionKeys = None,
        requirement_refs: RequirementRefs = None,
        project_id: CardProjectId = None,
    ) -> dict[str, Any]:
        if unlink and epic_id is not None:
            raise ToolError(
                "validacao",
                "use epic_id ou unlink=true, não os dois",
                detalhes={"campos": [{"campo": "unlink", "regra": "não combina com epic_id"}]},
            )
        if clear_github_issue and github_issue_number is not None:
            raise ToolError(
                "validacao",
                "use github_issue_number ou clear_github_issue=true, não os dois",
                detalhes={"campos": [{"campo": "clear_github_issue", "regra": "não combina com github_issue_number"}]},
            )
        body: dict[str, Any] = {
            "title": title,
            "description": description,
            "type": type,
            "epic_id": epic_id,
            "github_issue_number": github_issue_number,
            "repository_id": repository_id,
            "decision_keys": decision_keys,
            "requirement_refs": requirement_refs,
        }
        if unlink:
            body["epic_id"] = None
        if clear_github_issue:
            body["github_issue_number"] = None
        if not unlink and not clear_github_issue and all(value is None for value in body.values()):
            raise ToolError(
                "validacao",
                "informe ao menos um de title, description, type, epic_id, unlink=true, github_issue_number, clear_github_issue=true, repository_id, decision_keys ou requirement_refs",
                detalhes={"campos": [{"campo": "title", "regra": "ao menos um campo"}]},
            )
        card_id = await resolve_card(client, card_id, project_id)
        if repository_id is not None:
            repo_project_id = project_id
            if repo_project_id is None:
                current_card = await client.get(f"/cards/{card_id}")
                repo_project_id = str(current_card["project_id"])
            body["repository_id"] = await resolve_repository_ref(client, repo_project_id, repository_id)
        keep_null: list[str] = []
        if unlink:
            keep_null.append("epic_id")
        if clear_github_issue:
            keep_null.append("github_issue_number")
        result: dict[str, Any] = await client.patch(
            f"/cards/{card_id}", json=body, keep_null=keep_null
        )
        return result

    @tool(
        mcp,
        annotations=DESTRUCTIVE,
        description=(
            "Exclui um card definitivamente, com suas execuções e logs (irreversível). Vale "
            f"{NOT_EDITABLE}. Confirme com o usuário e só então chame com confirm=true."
        ),
    )
    async def delete_card(
        card_id: CardId,
        confirm: Annotated[
            bool, Field(description="Precisa ser true, depois de o usuário confirmar que quer excluir.")
        ] = False,
        project_id: CardProjectId = None,
    ) -> None:
        if not confirm:
            raise ToolError("validacao", CONFIRM_DELETE, detalhes={"campos": [{"campo": "confirm", "regra": "deve ser true"}]})
        card_id = await resolve_card(client, card_id, project_id)
        await client.delete(f"/cards/{card_id}")

    @tool(
        mcp,
        annotations=WRITE,
        description=(
            "Move um card para outra coluna do seu quadro (chave da coluna, veja list_boards), o que dispara os "
            "agentes configurados nessa coluna no runner local (sem runner online, o card fica aguardando: status queued). "
            "Com board_id de outro quadro do projeto, move o card para lá, com nova chave e número, sem disparar "
            "agentes e com a Execução Agêntica desligada. Cards type=epic nunca disparam agentes nem entram na fila "
            "(permanecem idle; na coluna final arquivam o card e concluem o épico se elegível). Se houver uma execução em andamento, "
            "a resposta é conflito/job_running e o card não muda: confirme com o usuário e repita com force=true para "
            "interrompê-la."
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
        board_id: BoardRef = None,
        project_id: CardProjectId = None,
    ) -> dict[str, Any]:
        board = await resolve_board_ref(client, project_id, board_id)
        card_id = await resolve_card(client, card_id, project_id)
        result: dict[str, Any] = await client.post(
            f"/cards/{card_id}/move",
            json={"column": column, "position": position, "force": force, "board_id": board},
        )
        return result

    @tool(
        mcp,
        annotations=WRITE,
        description=(
            "Liga ou desliga a Execução Agêntica do card (agentic_execution), que controla só os disparos "
            "automáticos: entrar numa coluna, o avanço automático e o fim de um job. Vale em qualquer coluna do "
            "card não arquivado, sem exigir o Backlog. Desligar cancela uma espera em fila (o card fica idle na "
            "coluna) e não interrompe um job em execução; ligar não dispara nada por si só. Cards type=epic "
            "recusam enabled=true com conflito/epic_card_agent_forbidden."
        ),
    )
    async def set_card_agentic_execution(
        card_id: CardId,
        enabled: Annotated[
            bool, Field(description="true para ligar e false para desligar a Execução Agêntica do card.")
        ],
        project_id: CardProjectId = None,
    ) -> dict[str, Any]:
        card_id = await resolve_card(client, card_id, project_id)
        result: dict[str, Any] = await client.patch(
            f"/cards/{card_id}/agentic-execution", json={"agentic_execution": enabled}
        )
        return result

    @tool(
        mcp,
        annotations=WRITE,
        description=(
            "Executa a cadeia completa de agentes da coluna atual do card agora, numa execução nova, como ação "
            "manual: roda com a Execução Agêntica ligada ou desligada e não altera a flag. O card precisa estar "
            "numa coluna com agentes e sem execução ativa (idle, failed, runner_disconnected, cancelled, success "
            "ou ready_for_review); com execução ativa (running, queued, waiting_slot ou waiting_clone) a resposta "
            "é conflito e o card não muda. Sem runner online, o card fica na fila (queued). Para reexecutar após "
            "falha mantendo o vínculo de retry, use retry_card; para executar só um agente (Play), use "
            "run_card_agent; para reiniciar a partir de um agente, use restart_card_agent. Cards type=epic nunca "
            "executam agentes (conflito/epic_card_agent_forbidden)."
        ),
    )
    async def run_card(card_id: CardId, project_id: CardProjectId = None) -> dict[str, Any]:
        card_id = await resolve_card(client, card_id, project_id)
        result: dict[str, Any] = await client.post(f"/cards/{card_id}/run")
        return result

    @tool(
        mcp,
        annotations=WRITE,
        description=(
            "Executa de novo a cadeia completa de agentes da coluna atual do card, desde o primeiro agente (após "
            "falha, cancelamento ou runner desconectado). Cria uma nova execução no histórico (veja "
            "list_card_runs). Para executar só um agente (Play), use run_card_agent; para reiniciar a partir de um "
            "agente e seguir até o fim, use restart_card_agent. Cards type=epic nunca executam agentes "
            "(conflito/epic_card_agent_forbidden)."
        ),
    )
    async def retry_card(card_id: CardId, project_id: CardProjectId = None) -> dict[str, Any]:
        card_id = await resolve_card(client, card_id, project_id)
        result: dict[str, Any] = await client.post(f"/cards/{card_id}/retry")
        return result

    @tool(
        mcp,
        annotations=WRITE,
        description="Cancela a execução de agentes em andamento no card; o card fica com status cancelled na mesma coluna.",
    )
    async def cancel_card(card_id: CardId, project_id: CardProjectId = None) -> dict[str, Any]:
        card_id = await resolve_card(client, card_id, project_id)
        result: dict[str, Any] = await client.post(f"/cards/{card_id}/cancel")
        return result

    @tool(
        mcp,
        annotations=WRITE,
        description=(
            "Reinicia a cadeia a partir deste agente e segue até o fim, como no fluxo automático: recebe a saída do "
            "agente anterior, usa a configuração atual dos agentes e aplica o avanço automático da coluna. Os "
            "agentes anteriores não rodam de novo. Só vale se nada estiver rodando no card e todos os agentes "
            "anteriores concluíram com sucesso; sem runner, o card fica na fila. Cada agente da cadeia recebe o "
            "contexto definido no seu manifesto (`context_manifest`). Para executar só este agente "
            "(Play), use run_card_agent; para rodar a cadeia inteira desde o início, use retry_card ou run_card. "
            "Cards type=epic nunca executam agentes (conflito/epic_card_agent_forbidden)."
        ),
    )
    async def restart_card_agent(
        card_id: CardId, step_index: StepIndex, agent_id: ChainAgentId, project_id: CardProjectId = None
    ) -> dict[str, Any]:
        card_id = await resolve_card(client, card_id, project_id)
        result: dict[str, Any] = await client.post(
            f"/cards/{card_id}/steps/{step_index}/restart", json={"agent_id": agent_id}
        )
        return result

    @tool(
        mcp,
        annotations=WRITE,
        description=(
            "Interrompe o agente em execução no card; os agentes seguintes da cadeia não rodam e o card fica "
            "cancelled. Depois, use restart_card_agent para retomar a partir dele e seguir até o fim, ou "
            "run_card_agent para executar só um agente (Play)."
        ),
    )
    async def stop_card_agent(
        card_id: CardId, step_index: StepIndex, agent_id: ChainAgentId, project_id: CardProjectId = None
    ) -> dict[str, Any]:
        card_id = await resolve_card(client, card_id, project_id)
        result: dict[str, Any] = await client.post(
            f"/cards/{card_id}/steps/{step_index}/stop", json={"agent_id": agent_id}
        )
        return result

    @tool(
        mcp,
        annotations=WRITE,
        description=(
            "Executa só este agente da cadeia do card (Play), com a configuração atual e independentemente da "
            "Execução Agêntica: os agentes anteriores e os seguintes não rodam. O agente recebe o contexto definido "
            "no seu manifesto (`context_manifest`). Só vale para passo que não rodou, "
            "foi pulado ou foi cancelado (can_run em get_card_chain) e com o card sem execução ativa; sem runner, "
            "o card fica na fila. Para reiniciar a partir deste agente e seguir até o fim da cadeia, use "
            "restart_card_agent; para rodar a cadeia inteira, use run_card ou retry_card. Cards type=epic nunca "
            "executam agentes (conflito/epic_card_agent_forbidden)."
        ),
    )
    async def run_card_agent(
        card_id: CardId, step_index: StepIndex, agent_id: ChainAgentId, project_id: CardProjectId = None
    ) -> dict[str, Any]:
        card_id = await resolve_card(client, card_id, project_id)
        result: dict[str, Any] = await client.post(
            f"/cards/{card_id}/steps/{step_index}/run", json={"agent_id": agent_id}
        )
        return result

    @tool(
        mcp,
        annotations=WRITE,
        description=(
            "Confirma a implantação de um card na coluna final do quadro (a de role final, em list_boards) e o arquiva (sai "
            "do quadro), mesmo com o arquivamento automático da coluna desligado. Só vale para cards na coluna final; "
            "nas demais, a resposta é conflito."
        ),
    )
    async def archive_card(card_id: CardId, project_id: CardProjectId = None) -> dict[str, Any]:
        card_id = await resolve_card(client, card_id, project_id)
        result: dict[str, Any] = await client.post(f"/cards/{card_id}/archive")
        return result

    @tool(
        mcp,
        annotations=READ_ONLY,
        description=(
            "Lê o handoff (resumo, decisões, pendências, riscos e extras) que os agentes deixaram para um card. "
            "Sem agent_id nem seq, devolve a versão mais recente de cada agente produtor (`agents`, com o histórico de "
            "versões por seq e os extras editáveis) e os produtores do quadro; com seq, devolve aquela versão exata; "
            "com agent_id, devolve a mais recente desse agente (ou a versão `version` desse agente). "
            "Cada versão traz `refs` (arquivos, commits, PR e checks), ou null quando não há referências."
        ),
    )
    async def get_card_handoff(
        card_id: CardId,
        project_id: CardProjectId = None,
        agent_id: Annotated[str | None, Field(description="ID (UUID) do agente produtor do handoff.")] = None,
        seq: Annotated[int | None, Field(ge=1, description="Número sequencial global (seq) da versão de handoff.")] = None,
        version: Annotated[int | None, Field(ge=1, description="Número da versão do agente; exige agent_id.")] = None,
    ) -> dict[str, Any]:
        if seq is not None and version is not None:
            raise ToolError("validacao", "use seq ou version, não os dois")
        if seq is not None and agent_id is not None:
            raise ToolError("validacao", "use seq ou agent_id, não os dois")
        if version is not None and agent_id is None:
            raise ToolError("validacao", "version exige agent_id")
        card_id = await resolve_card(client, card_id, project_id)
        if seq is not None:
            found: dict[str, Any] = await client.get(f"/cards/{card_id}/handoff-versions/{seq}")
            return found
        handoffs: dict[str, Any] = await client.get(f"/cards/{card_id}/handoffs")
        if agent_id is None:
            return handoffs
        # Grouped by producing agent, the most recent first.
        for group in handoffs.get("agents", []):
            if group.get("agent_id") == agent_id:
                if version is None:
                    latest: dict[str, Any] = group["latest"]
                    return latest
                for item in group.get("versions", []):
                    if item.get("version") == version:
                        by_seq: dict[str, Any] = await client.get(f"/cards/{card_id}/handoff-versions/{item['seq']}")
                        return by_seq
                raise ToolError(
                    "nao_encontrado", f"o agente '{agent_id}' não tem versão {version} de handoff neste card"
                )
        raise ToolError("nao_encontrado", f"o card não tem handoff do agente '{agent_id}'")

    @tool(
        mcp,
        annotations=WRITE,
        description=(
            "Grava uma nova versão do handoff de um agente do card (o card não pode estar em execução; senão, "
            "conflito/card_running). Os agentes consumidores recebem a versão mais recente conforme o manifesto de "
            "contexto. Também cria a primeira versão do agente. Não há parâmetro de referências: a nova versão "
            "mantém as `refs` da versão anterior do agente (sem anterior, nasce sem) e enviá-las é recusado "
            "(validacao/handoff_refs_read_only)."
        ),
    )
    async def update_card_handoff(
        card_id: CardId,
        agent_id: HandoffAgentId,
        summary: Annotated[str | None, Field(description="Resumo da etapa, em poucas frases (não vazio).")] = None,
        decisions: HandoffItems = None,
        pending: HandoffItems = None,
        risks: HandoffItems = None,
        extras: Annotated[
            dict[str, str] | None,
            Field(description="Campos extras declarados no manifesto de contexto do agente (chave → texto não vazio)."),
        ] = None,
        project_id: CardProjectId = None,
    ) -> dict[str, Any]:
        card_id = await resolve_card(client, card_id, project_id)
        raw_content: dict[str, Any] = {
            "summary": summary,
            "decisions": decisions,
            "pending": pending,
            "risks": risks,
            "extras": extras,
        }
        content = {key: value for key, value in raw_content.items() if value is not None}
        result: dict[str, Any] = await client.post(
            f"/cards/{card_id}/handoffs", json={"agent_id": agent_id, "content": content}
        )
        return result
