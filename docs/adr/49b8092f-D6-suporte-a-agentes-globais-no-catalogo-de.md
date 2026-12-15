# ADR: Suporte a agentes globais no Catálogo de Modelos

## Contexto
A inspeção de `backend/app/services/model_catalog.py` revelou dois defeitos latentes assim que `Agent.project_id` se torna anulável:
1. `usages_of` executa `.join(Project, Project.id == Agent.project_id)` (INNER JOIN), omitindo silenciosamente agentes globais do relatório de impacto/exclusão de um modelo (`GET /models/{id}/usage` e erro `409 ModelInUseError`).
2. `update_model` e `delete_model` retornam `{a.project_id for a in agents}`, e `backend/app/api/v1/models.py:_notify` passa cada item a `AgentsChanged(project_id=project_id)`, o que falha com `ValidationError` quando `None` está no conjunto.

## Decisão
1. Em `model_catalog.usages_of`, usar `.outerjoin(Project, Project.id == Agent.project_id)` ordenando com `Project.name.asc().nulls_first(), Agent.name.asc()`.
2. Em `ModelUsage` (`backend/app/schemas/model_catalog.py`), alterar `project_id: uuid.UUID | None` e `project_name: str | None`.
3. Em `update_model` e `delete_model`, retornar `set[uuid.UUID | None]`; em `backend/app/api/v1/models.py:_notify`, se `None in project_ids`, chamar `manager.broadcast_all_projects(lambda pid: AgentsChanged(project_id=pid))`, caso contrário manter o broadcast apenas aos projetos listados.
4. No frontend, `ModelUsageList.tsx` agrupa itens com `project_id === null` sob o título **Globais** e `usageSummary()` em `modelRules.ts` contabiliza projetos não nulos e indica quando há agentes globais (ex.: `"1 agente global"`, `"2 agentes em 1 projeto e globais"`).

## Consequências
- Editar ou excluir um modelo vinculado a agentes globais exibe corretamente o impacto ao administrador e sincroniza todos os projetos conectados via WebSocket.
- Mantém conformidade com o Design System sem novos primitivos.

## Alternativas
- **Retornar string sintética `"Global"` em `project_name` mantendo `project_id` como UUID sentinela**: descartada por poluir o contrato com UUID falso e dificultar tipagem e testes.