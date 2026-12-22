# ADR: Extensão do Catálogo de Modelos para vínculos de fallback

## Contexto
Atualmente `backend/app/services/model_catalog.py` filtra apenas `Agent.model_id == model_id` em `list_models`, `usages_of`, `update_model` e `delete_model`. Com `Agent.fallback_model_id` (`FK -> model_catalog.id`, `RESTRICT`), excluir um modelo referenciado só como fallback falharia por violação de FK, e edições sensíveis ou remoções de esforço deixariam fallbacks órfãos sem aviso (`RF-20`, `RF-21`). Além disso, `ModelDeleteDialog.tsx` informa hoje que todos os agentes listados voltam ao modelo padrão.

## Decisão
1. **Contrato `ModelUsage`:** adicionar `role: Literal["primary", "fallback"] = "primary"` em `backend/app/schemas/model_catalog.py` e `CatalogModelUsage` em `frontend/src/types/api.ts`.
2. **Consultas e contagem (`model_catalog.py`):**
   - `list_models`: contar agentes distintos com `Agent.model_id == id OR Agent.fallback_model_id == id` para `usage_count`.
   - `usages_of`: consultar `or_(Agent.model_id == model_id, Agent.fallback_model_id == model_id)`, ordenando por `Project.name.asc().nulls_first(), Agent.name.asc()` e definindo `role = "primary"` quando `Agent.model_id == model_id` ou `"fallback"` caso contrário.
3. **Edição atômica (`update_model`, sob lock `FOR UPDATE`):**
   - Carregar todos os agentes com `or_(Agent.model_id == entry.id, Agent.fallback_model_id == entry.id)`.
   - Se `available_efforts` foi enviado: limpar `agent.effort` (quando `model_id == entry.id`) e/ou `agent.fallback_effort` (quando `fallback_model_id == entry.id`) caso o esforço salvo não conste mais no conjunto permitido, incrementando `adjusted_agents` (contagem de agentes ajustados) sem incrementar `agent.version` (`RF-21`).
   - Se `identifier` ou `provider_profile_id` mudou (`runs_differently`): incrementar `agent.version += 1` para todos os agentes afetados (principal ou fallback) e retornar seus `project_id` (incluindo `None` para globais) para broadcast `AgentsChanged` (`RF-20`).
4. **Exclusão atômica (`delete_model`, sob lock `FOR UPDATE`):**
   - Carregar todos os agentes com `or_(Agent.model_id == entry.id, Agent.fallback_model_id == entry.id)`. Havendo qualquer vínculo (principal, fallback ou `used_in_settings`), exigir `confirm_title` igual ao título atual.
   - Confirmada a exclusão: limpar `model_id`/`model`/`effort` nos vínculos principais e limpar `fallback_model_id`/`fallback_model`/`fallback_effort` nos vínculos de fallback, incrementando `agent.version += 1` em todos os afetados antes de `session.flush()` e `session.delete(entry)` (`RF-20`).
5. **Diálogos na UI:** `ModelUsageList` continua agrupando `project_id === null` em **Globais** e acrescenta o sufixo ` (fallback)` nos agentes cujo `role === "fallback"`. `ModelDeleteDialog` adapta o texto de impacto conforme existam vínculos principais, de fallback ou ambos.

## Consequências
- **Positivas:** integridade referencial preservada sob concorrência; administradores veem com precisão quais agentes (locais e globais) dependem do modelo como principal ou fallback; remoção de esforços continua fluida sem diálogo extra nem incremento indevido de versão.
- **Negativas / Riscos:** `usageSummary` e `ModelDeleteDialog` precisam cobrir 3 combinações de cópia (só principal, só fallback, misto), exigindo testes unitários dedicados.

## Alternativas
- **Omitir `role` em `ModelUsage`:** rejeitada por produzir mensagem enganosa na exclusão de modelos usados apenas como fallback.
- **Endpoint separado para uso como fallback:** rejeitada por quebrar atomicidade do payload `409 model_in_use`.