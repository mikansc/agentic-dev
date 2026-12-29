# ADR: Contratos REST dedicados para avisos e logs sob demanda de fallback com isolamento do MCP e Relatório

## Contexto
No `mcp-server`, ferramentas como `get_idea` (`agentic_mcp/tools/discover.py`) e `get_epic` (`agentic_mcp/tools/read.py`), além das mutações de conversa e preparação de épico, retornam diretamente os JSONs de `GET /api/v1/ideas/{idea_id}` e `GET /api/v1/projects/{project_id}/epics/{epic_id}`. O PRD determina explicitamente em `RF-15` manter inalterados tanto o **Relatório do épico** quanto as consultas de assistentes externos para ideias, refinamento técnico e geração de cards, ao mesmo tempo em que exige persistência após reload na interface web (`RF-06`..`RF-09`) e carregamento estritamente sob demanda dos registros de 256 KB (`RNF-05`).

## Decisão
1. **Conversas (`backend/app/api/v1/discover.py`, `schemas/discover.py`):**
   - `GET /api/v1/ideas/{idea_id}/turn-fallbacks` → `list[IdeaTurnFallbackItem]`, onde cada item traz `turn_id: UUID` e `fallback: IdeaTurnFallbackRead` (`status`, `reason_code`, `reason_summary`, `model`, `title`, `harness`, `effort`, `error`, `primary_model`, `primary_harness`, `primary_effort`, `primary_error`, `primary_logs_available`, `primary_logs_truncated` — sem `primary_usage`, tokens ou custo, `RF-06`). Consulta apenas `SELECT id, fallback_info FROM discover_turns WHERE idea_id = :idea_id AND fallback_info IS NOT NULL ORDER BY started_at, id` (lista vazia `[]` em conversas sem fallback).
   - `GET /api/v1/ideas/{idea_id}/turns/{turn_id}/fallback-logs` → `FallbackLogsRead` (`{logs: str, truncated: bool}`), fazendo `undefer(DiscoverTurn.fallback_primary_logs)`, validando `turn.idea_id == idea_id` e retornando `404` se a ideia/turno não existir ou `fallback_primary_logs is None`.
2. **Geração de cards (`backend/app/api/v1/epics.py`, `services/epics.py`):**
   - `GET /api/v1/projects/{project_id}/epics/{epic_id}/card-generation-run` → `AgentRunRead | None`: valida `epic.project_id == project_id` e busca o `AgentRun` mais recente (`AgentRun.epic_id == epic_id`, `AgentRun.scope == PipelineScope.CARD_GENERATION`, `order_by(AgentRun.created_at.desc(), AgentRun.id.desc()).limit(1)`, com `selectinload(AgentRun.usages)`), retornando `null` quando ainda não houve geração de cards.
   - `GET /api/v1/projects/{project_id}/epics/{epic_id}/runs/{run_id}/fallback-logs` → `FallbackLogsRead`: valida `epic.project_id == project_id`, `run.id == run_id`, `run.epic_id == epic_id` e `run.scope == PipelineScope.CARD_GENERATION`, carrega `undefer(AgentRun.fallback_primary_logs)` e retorna `404` quando ausente.
3. **Matriz de invalidação WebSocket (`frontend/src/hooks/useWebSocket.ts`):**
   - `ideaTurnFallbacks(ideaId)`: invalidada por `DISCOVER_UPDATED`.
   - `ideaTurnFallbackLogs(ideaId, turnId)`: imutável após finalizado (`staleTime: Infinity`), sem polling.
   - `epicCardGenerationRun(projectId, epicId)`: invalidada por `EPIC_UPDATED`, atualizada/invalidada por `AGENT_RUN_UPDATED` (quando `run.epic_id` está preenchido e `run.scope === 'card_generation'`) e removida por `EPIC_DELETED`.
   - `epicRunFallbackLogs(projectId, epicId, runId)`: removida por `EPIC_DELETED` (`staleTime: Infinity`).
4. **Inalteração de `EpicReport` e MCP (`RF-15`):**
   - `GET /api/v1/ideas/{idea_id}`, `GET /api/v1/projects/{project_id}/epics/{epic_id}`, `GET /api/v1/projects/{project_id}/epics/{epic_id}/report` e todas as tools de `mcp-server/agentic_mcp/tools/` permanecem sem qualquer campo novo.

## Consequências
- **Positivas:** conformidade por construção com `RF-15` (zero risco de vazar campos novos para assistentes externos em rotas compartilhadas); zero sobrecarga em `getEpic` fora da aba **Tarefas** e zero tráfego de logs até a expansão explícita pelo usuário (`RNF-05`); nenhuma permissão nova (`RNF-03`).
- **Negativas / Riscos:** `IdeaChatPage`/`TechnicalChat` e `TasksTab` disparam uma query paralela leve ao montar, sincronizada automaticamente pelos eventos `DISCOVER_UPDATED`, `EPIC_UPDATED` e `AGENT_RUN_UPDATED`.

## Alternativas
- **Adicionar campos em `IdeaRead` e `EpicRead` e filtrá-los no `mcp-server`:** rejeitada porque assistentes externos ou automações autenticadas por PAT direto na API REST ainda veriam a mudança de contrato e qualquer nova rota MCP precisaria lembrar de remover os campos.
- **Listar todos os `AgentRun` de geração de cards do épico e filtrar no frontend:** rejeitada por trafegar histórico desnecessário quando `RF-09` exige exibir apenas a execução mais recente na aba **Tarefas**.