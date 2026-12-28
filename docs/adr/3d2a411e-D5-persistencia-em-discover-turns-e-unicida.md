# ADR: Persistência de fallback em `discover_turns` e unicidade `(discover_turn_id, attempt_index)` em `usage_records`

## Contexto
A migração `0055_agent_fallback.py` adicionou `fallback_info` e `fallback_primary_logs` (`deferred`) em `agent_runs` e trocou `uq_usage_records_agent_run_id` por `uq_usage_records_agent_run_attempt (agent_run_id, attempt_index)` — o que já atende estruturalmente as execuções de `generate_cards` (`AgentRun` com `epic_id`). Contudo, conversas de **Discover** e **refinamento técnico** persistem cada rodada do agente em `discover_turns` (sem `AgentRun`), e `usage_records.discover_turn_id` ainda mantém `UniqueConstraint("discover_turn_id", name="uq_usage_records_discover_turn_id")` desde a migração `0011`, impedindo o registro independente das duas tentativas no **Consumo** (`RF-12`).

## Decisão
1. **Migração `0065_discover_turn_fallback.py` (com `batch_alter_table`):**
   - Em `discover_turns`: adicionar `fallback_info` (`JSON` / `JSONB`, `nullable=True`) e `fallback_primary_logs` (`Text`, `nullable=True`, `deferred=True` em `DiscoverTurn`).
   - Em `usage_records`: remover `uq_usage_records_discover_turn_id` e criar `UniqueConstraint("discover_turn_id", "attempt_index", name="uq_usage_records_discover_turn_attempt")`.
   - No `downgrade`: executar `UPDATE usage_records SET discover_turn_id = NULL WHERE discover_turn_id IS NOT NULL AND attempt_index > 1` antes de recriar `uq_usage_records_discover_turn_id`, preservando o histórico de consumo.
2. **Gravação de duas chamadas independentes (`backend/app/services/usage.py`, `orchestrator.py`):**
   - Em `record_usage`, alterar a checagem de idempotência de turnos para `where(UsageRecord.discover_turn_id == turn.id, UsageRecord.attempt_index == attempt_index)`.
   - Quando um `DiscoverTurn` não acionar fallback (`msg.fallback is None` e sem `outdated_runner`), gravar um único `UsageRecord` (`attempt_index=1`, `run_status=turn_run_status(turn)`).
   - Quando o fallback for acionado:
     - tentativa 1 (`attempt_index=1`): `run_status="failed"`, `usage=msg.primary_attempt.usage`, `harness_override=primary.harness` (contabilizada automaticamente em **Desperdício** por `run_status in WASTE_STATUSES`);
     - tentativa 2 (`attempt_index=2`, quando `msg.fallback.status in ("success", "failed", "cancelled")` e `msg.fallback.status != "cancelled" or msg.usage is not None`): `run_status=turn_run_status(turn)`, `usage=msg.usage`, `harness_override=msg.fallback.harness` (não entra em **Desperdício** quando o turno termina `SUCCEEDED`);
     - preencher `turn.fallback_info["primary_usage_record_id"] = str(first.id)` para rastreabilidade interna.
3. **Dupla redação e limite de logs (`RNF-01`, `RNF-05`):**
   - Reutilizar `_primary_logs` no backend para aplicar `fallback_errors.redact_text` e truncamento UTF-8 seguro nos últimos `256 KB` antes de gravar `turn.fallback_primary_logs`; em turnos sem fallback, ambas as colunas ficam `NULL`.

## Consequências
- **Positivas:** `usage.summarize`, `usage.epic_usage`, `usage.list_calls`, `candidates.py` (**Desperdício**) e toda a UI de `frontend/src/components/usage/` funcionam sem nenhuma alteração nem filtro/selo adicional (`RF-12`); precificação multi-provedor e multi-harness exata via `_catalog_prices(..., harness=harness_override)`.
- **Negativas / Riscos:** `discover_turns` passa a reter até 256 KB de texto apenas nos turnos em que o fallback foi efetivamente disparado.

## Alternativas
- **Somar tokens das duas tentativas em um único `UsageRecord`:** rejeitada por misturar preços de modelos/provedores distintos e impedir que apenas a tentativa principal falha conte como **Desperdício** (`US-06`, `RF-12`).
- **Criar `AgentRun` sintético para turnos de Discover:** rejeitada por violar a invariante `ck_agent_runs_card_xor_epic` (ideias em Discover ainda não possuem `card_id` nem `epic_id`).