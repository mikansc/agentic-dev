# ADR: Persistência de fallback em `agent_runs`, `UsageRecord` por tentativa e logs sob demanda

## Contexto
No schema atual:
- `agent_runs` tem 1 linha por `(job_id, step_index)` e `usage_records.agent_run_id` possui restrição `UNIQUE` (`uq_usage_records_agent_run_id`, migração `0011`, alterada para `SET NULL` na `0023`);
- `candidates.py` calcula **Desperdício** via `UsageRecord.run_status.in_(("failed", "cancelled")) | UsageRecord.retry_of_run_id.is_not(None)`;
- `usage.py` consulta preços do catálogo por `(harness, identifier)` usando um único `harness`;
- `agent_run_logs` armazena chunks por `(card_id, job_id, seq)` sem `step_index` nem identificador de tentativa.

O PRD exige simultaneamente: passo único na cadeia (`RF-17`, `RF-18`), logs e consumo da tentativa falha consultáveis nos detalhes do passo (`RF-17`), e contabilização normal das duas tentativas no painel de **Consumo** por modelo mantendo **Desperdício** na tentativa falha sem qualquer marcação especial de fallback (`RF-19`).

## Decisão
1. **Migração `0049_agent_fallback.py`:**
   - Em `agent_runs`: adicionar `fallback_info` (`JSONType`, nullable) e `fallback_primary_logs` (`Text`, nullable; mapeada como `deferred` no ORM para nunca trafegar em listagens de runs/chain/relatórios).
   - Em `usage_records`: adicionar `attempt_index` (`Integer`, `nullable=False`, `server_default="1"`), remover `uq_usage_records_agent_run_id` e criar `UniqueConstraint("agent_run_id", "attempt_index", name="uq_usage_records_agent_run_attempt")`. No `downgrade`, desvincular (`SET agent_run_id = NULL`) linhas com `attempt_index > 1` antes de restaurar a unicidade antiga para preservar o histórico de consumo.
2. **Gravação de dois `UsageRecord` independentes (`backend/app/services/usage.py`, `orchestrator.py`):**
   - `record_usage` passa a aceitar `attempt_index: int = 1` e `harness_override: str | None = None`, checando idempotência por `(agent_run_id, attempt_index)`.
   - Quando `AGENT_RUN_FINISHED` traz `primary_attempt`, o backend grava:
     - tentativa 1 (`attempt_index=1`): `run_status="failed"`, `usage=msg.primary_attempt.usage`, `harness_override=primary_harness`, `retry_of_run_id=run.retry_of_run_id` (entra automaticamente em **Desperdício** por `run_status="failed"`);
     - tentativa 2 (`attempt_index=2`, quando o fallback efetivamente executou): `run_status=msg.status`, `usage=msg.usage`, `harness_override=fallback_harness`, `retry_of_run_id=run.retry_of_run_id` (em execução normal com sucesso no fallback, `retry_of_run_id` é `None` e `run_status="success"`, não contando como desperdício).
   - `AgentRun.usages` (`list[UsageRecord]`, `order_by=UsageRecord.attempt_index`) substitui internamente o relacionamento 1:1. `AgentRunRead` mantém `usage` e `usage_record_id` apontando para a tentativa final/efetiva (retrocompatível) e expõe `fallback.primary_usage` (`RunUsageRead | None`) e `fallback.primary_usage_record_id` (`UUID | None`) derivados da tentativa 1.
3. **Captura e consulta de logs da tentativa falha:**
   - Ambas as tentativas continuam emitindo `LOG_STREAM` normalmente para a aba **Logs** (com linha de sistema separando a virada para o fallback).
   - Durante a tentativa principal, `_run_step` mantém um buffer em memória limitado (máx. 256 KB, já redigido) e só o inclui em `AGENT_RUN_FINISHED.primary_attempt` quando o fallback é acionado (zero tráfego extra em execuções normais).
   - Novo endpoint `GET /api/v1/cards/{card_id}/runs/{run_id}/fallback-logs` (mesma autorização de `GET /cards/{card_id}/runs`, valida `run.card_id == card_id`, `FallbackLogsRead`) retorna `{logs: str, truncated: bool}` (ou `404` quando o card/run não existe, o run pertence a outro card ou não há logs de fallback persistidos) para carregamento sob demanda na aba **Respostas**.
   - `fallback_info` armazena enums fixos (`status` e `reason_code`, descartando `reason_code` desconhecido), modelos/harnesses/esforços das duas tentativas, `primary_usage_record_id`, `primary_logs_available` e `primary_logs_truncated`; `fallback_primary_logs` é truncada no **tail** de 256 KB e redigida no runner (com os segredos de ambas as tentativas) e novamente no backend.

## Consequências
- **Positivas:** `candidates.py`, `usage.py` (dashboard/sumário/lista de chamadas) e toda a UI de `components/usage/` permanecem 100% intactos (`RF-19`); precificação por `(harness, identifier)` funciona com precisão mesmo em fallbacks cross-harness (`claude` ↔ `agy`); payloads de `CardChain` e `AGENT_RUN_UPDATED` permanecem leves.
- **Negativas / Riscos:** `list_runs` precisa de `selectinload(AgentRun.usages)` (mesmo número de queries de antes); logs da tentativa principal acima de 256 KB são truncados com indicador explícito (o log completo do job continua disponível na aba **Logs**).

## Alternativas
- **Mesclar `usage` das duas tentativas com `merge_usage`:** rejeitada por quebrar **Desperdício** e precificação multi-harness.
- **Duas linhas em `agent_runs` por passo:** rejeitada por quebrar a invariante 1:1 de passo na cadeia e exigir reescrita de `card_chain.py` e `epic_report.py`.
- **Tabela filha `agent_run_attempts` completa:** considerada, mas superdimensionada dado o limite rígido de 1 fallback no PRD; os dois campos em `agent_runs` + `attempt_index` em `usage_records` entregam o mesmo isolamento com menor complexidade.