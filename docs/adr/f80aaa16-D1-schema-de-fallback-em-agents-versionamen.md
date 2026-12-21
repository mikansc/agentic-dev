# ADR: Schema de fallback em `agents`, versionamento e regras de validação

## Contexto
A tabela `agents` (`backend/app/models/agent.py`) referencia apenas um modelo principal (`model_id`, `FK -> model_catalog.id`, `ondelete="RESTRICT"`) e um esforço opcional (`effort`). O PRD exige configurar opcionalmente um único modelo de fallback (de qualquer harness CLI do Catálogo de Modelos, inclusive diferente do principal) com esforço próprio opcional, retrocompatível com agentes existentes (`RNF-01`), sem novas permissões (`RNF-02`), incompatível com `command` customizado (`RF-03`), distinto do principal quando este estiver explícito (`RF-04`), versionado em alterações diretas (`RF-05`) e preservado em duplicação/promoção (`RF-06`).

## Decisão
1. Criar a migração `0049_agent_fallback.py` (sobre `0048_card_archived_index.py`) usando `batch_alter_table("agents")` para adicionar:
   - `fallback_model_id`: `Uuid`, nullable, indexada, `ForeignKey("model_catalog.id", ondelete="RESTRICT")`;
   - `fallback_effort`: `String(20)`, nullable.
2. Explicitar `foreign_keys` nos relacionamentos `Agent.model` e `Agent.fallback_model` (ambos `lazy="joined"`) e incluir `"fallback_model_id"` e `"fallback_effort"` em `EXECUTION_FIELDS`.
3. Estender `Agent.snapshot()` para incluir `model_title`, `fallback_model`, `fallback_model_title`, `fallback_harness`, `fallback_effort` e `fallback_provider_profile_id` (sem segredos), preservando a configuração vigente em cada disparo.
4. Aplicar no `backend/app/services/agents.py` as regras de negócio como fonte única da verdade:
   - `fallback_model_id` passa por `_find_model` (deve existir no catálogo e ter `get_harness(entry.harness).kind == "cli"`);
   - `fallback_effort` passa por `_validate_effort` (rejeita esforço sem `fallback_model_id` ou fora de `available_efforts`; ao trocar `fallback_model_id` sem enviar `fallback_effort`, limpa se o nível não constar no novo modelo);
   - normalizar `command` em branco para `None`; se `command` efetivo estiver preenchido, rejeitar `fallback_model_id`/`fallback_effort` explícitos com `422` e, ao ativar `command` em agente que já possuía fallback, limpar `fallback_model_id = None` e `fallback_effort = None` na mesma transação;
   - quando `model_id` e `fallback_model_id` efetivos estiverem preenchidos e forem iguais, retornar `422 validation_error` em vez de limpar silenciosamente;
   - na promoção (`is_global=True`), manter `fallback_model_id` e `fallback_effort` intactos.
5. Estender `AgentCreate`, `AgentUpdate` (aceitando `null` para limpar `fallback_model_id` e `fallback_effort`), `AgentRead` e `AgentDetail` com `fallback_model_id`, `fallback_model: ModelRef | None` e `fallback_effort`.

## Consequências
- **Positivas:** zero impacto em agentes pré-existentes (`NULL` por padrão); integridade referencial garantida no banco (`RESTRICT`) tanto para modelo principal quanto para fallback; validação centralizada compartilhada entre Web UI, REST e MCP; remoção de projeto continua apagando agentes locais e preservando globais com seu fallback.
- **Negativas / Riscos:** `agents` passa a fazer dois `LEFT OUTER JOIN` em `model_catalog` via `lazy="joined"` (custo desprezível pela cardinalidade reduzida do catálogo); se no futuro houver lista priorizada de múltiplos fallbacks, será necessária migração para tabela filha.

## Alternativas
- **Tabela 1:N `agent_fallbacks(agent_id, priority, model_id, effort)`:** rejeitada por superengenharia frente à decisão explícita do PRD de suportar apenas um fallback por agente.
- **Limpeza automática do fallback ao igualar `model_id == fallback_model_id`:** rejeitada para evitar descarte silencioso de configuração em edições acidentais na UI ou chamadas parciais via API/MCP.