# ADR: Contratos REST, listagem unificada e promoção unilateral de agentes

## Contexto
Os endpoints atuais de catálogo vivem em `/projects/{project_id}/agents` e filtram estritamente `Agent.project_id == project_id`. Nas rotas `GET/PATCH/DELETE /{agent_id}`, a existência do projeto era verificada apenas indiretamente pela comparação `agent.project_id != project_id`. Com agentes globais (`project_id IS NULL`), qualquer projeto deve listar, visualizar, criar, editar, promover e excluir agentes globais (`RF-03`, `RF-04`), preservando o fluxo atual sem área administrativa separada.

## Decisão
1. **Rotas existentes preservadas**: todas as operações permanecem em `/projects/{project_id}/agents`, passando a validar `await project_service.get_project(session, project_id)` também em `GET/PATCH/DELETE /{agent_id}`.
2. **Schemas**:
   - `AgentCreate` ganha `is_global: bool = False`;
   - `AgentUpdate` ganha `is_global: bool | None = None`;
   - `AgentRead` (e `AgentDetail`) expõe `project_id: uuid.UUID | None` e `is_global: bool`;
   - `AgentSummary` expõe `is_global: bool = False` (retrocompatível para pipelines e cadeia do card).
3. **Listagem**: `list_agents` consulta `or_(Agent.project_id == project_id, Agent.project_id.is_(None))` ordenado por `func.lower(Agent.name), Agent.name, Agent.project_id.is_not(None)` (globais primeiro em empate de nome exato), com `usage_count` contando apenas `PipelineStep` com `PipelineStep.project_id == project_id`.
4. **Promoção unilateral**: em `update_agent`, enviar `is_global=False` para um agente já global levanta `ValidationFailed` (HTTP 422, campo `body.is_global`). Enviar `is_global=True` para um agente local valida `_ensure_name_free(session, None, final_name, exclude=agent.id)` (lançando `ConflictError` 409 em colisão global) e define `agent.project_id = None` (também capturando `IntegrityError` em corrida concorrente como `ConflictError`). Alterar apenas `is_global` não incrementa `Agent.version`.

## Consequências
- Clientes existentes que não enviam `is_global` continuam criando/editando agentes locais sem quebra de contrato.
- O cache de frontend (`queryKeys.agents(projectId)`) continua sendo a única fonte de verdade do catálogo e dos seletores de pipeline.
- Empates entre agente local e global de mesmo nome têm ordenação determinística em PostgreSQL e SQLite.

## Alternativas
- **Endpoints globais `/api/v1/agents` separados**: descartados por duplicar rotas, hooks e lógica de autorização/notificação.
- **Retornar HTTP 409 ou ignorar silenciosamente `is_global: false` em agente global**: descartado porque 422 com erro no campo `is_global` comunica claramente violação de regra de entrada, seguindo o padrão de `boards.update_board` (`is_default`).