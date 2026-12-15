# ADR: Contrato Usage multi-projeto e bloqueio global de exclusão

## Contexto
Em `backend/app/services/agents.py:57`, `usages_for` executa `board_service.list_boards(session, steps[0].project_id)`, assumindo que todos os `PipelineStep`s de um agente pertencem ao mesmo projeto. Com agentes globais, um agente pode estar vinculado a pipelines de projetos diferentes, o que causaria `KeyError` em `boards[s.board_id]` ao tentar visualizar ou excluir o agente. Além disso, o schema `Usage` não inclui identificação do projeto, impedindo atender `RF-06` e `US-04`.

## Decisão
1. Adicionar `project_id: uuid.UUID` e `project_name: str` ao schema `Usage` (e `AgentUsage` no frontend).
2. Refatorar `usages_for(session, agent_id, *, current_project_id: uuid.UUID | None = None)` para:
   - Buscar todos os `PipelineStep` do `agent_id`;
   - Carregar em lote todos os `Project`, `KanbanBoard` e `BoardColumn` referenciados pelos `project_id` encontrados (em vez de apenas `steps[0].project_id`);
   - Ordenar de forma determinística: projeto atual primeiro (quando `current_project_id` é informado), depois demais projetos em ordem alfabética de `project_name`, e dentro de cada projeto a ordem de lifecycle atual (estágios de projeto seguidos de boards/colunas).
3. `delete_agent` consulta `usages_for(session, agent.id)` globalmente e levanta `ConflictError("Agent is used by pipelines", usages=...)` quando não vazio.
4. `to_detail(session, agent, project_id)` popula `usages` com todos os usos globais e `usage_count` com a contagem de passos onde `u.project_id == project_id`, mantendo coerência com `AgentRead.usage_count` em `list_agents`.
5. No frontend, `usageLabel(usage, currentProjectId?)` inclui o prefixo `"${usage.project_name} · "` quando o uso pertence a outro projeto (ou quando `currentProjectId` não é informado e `project_name` existe).

## Consequências
- Elimina o risco de `KeyError` para agentes usados em múltiplos projetos.
- A mensagem de erro ao bloquear exclusão mostra claramente projeto, quadro/pipeline e posição de cada dependência.
- O contrato é puramente aditivo em `Usage`, mantendo compatibilidade com consumidores existentes.

## Alternativas
- **Retornar apenas usos do projeto atual em `AgentDetail.usages`**: descartada por ocultar dependências reais de exclusão em `GET /agents/{id}` e na tool MCP `get_agent`.
- **Agrupar usos por projeto em uma estrutura aninhada nova**: descartada por quebrar o formato plano de `usages: list[Usage]` já consumido por frontend e MCP.