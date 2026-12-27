# ADR: Classificador conservador de falhas elegíveis para fallback

## Contexto
Hoje `_run_step` em `runner/agentic_runner/executor.py` não coleta `stderr` do processo filho (apenas `_retry_handoff` e `_discover_attempt` coletam `stderr`) e converte falhas da CLI em exceções genéricas `AgentFailed("Agent '...' exited with code ...")`. O PRD exige precisão estrita: acionar fallback apenas em cota/limite, indisponibilidade/sobrecarga/timeout do provedor ou modelo, modelo indisponível/sem acesso ou credencial/login inválido/expirado (`RF-11`), e **nunca** acionar em cancelamento manual, bloqueio de permissão, reprovação intencional de revisor, queda de Runner, erro de ambiente/ferramenta principal ausente, resposta fora de formato, recusa por política, contexto grande demais ou erro genérico sem causa identificável (`RF-12`).

## Decisão
1. **Coleta de sinais nos parsers e no executor:**
   - `_run_step` passa `stderr: list[str]` a `_run_agent`, mantendo todo o conteúdo sob redação de segredos (`redact_secrets`).
   - `OutputParser` (`harnesses/base.py`), `AgentOutputParser` (`tools/agent_output.py`) e `AgyOutputParser` (`harnesses/agy.py`) passam a expor `error_subtype: str | None` e `error_details: list[str]` extraídos dos eventos `result`/`error` do stream NDJSON (além de `error_text` e `is_error`).
   - Exceções internas distinguem explicitamente origem: erro de ambiente/binário principal ausente, `permission_denials`, veredito `error`, `HandoffError`/`VerdictError` e `CancelledError` são marcados como não classificáveis para fallback antes mesmo da análise textual.
2. **Pipeline de classificação em duas fases (`runner/agentic_runner/fallback.py`):**
   - **Fase 1 — Exclusões rígidas (`RF-12`):** além das causas estruturais acima, rejeitar explicitamente padrões de recusa por política/segurança (`content_policy`, `policy violation`, `safety`, `refusal`) e estouro de contexto (`context_length_exceeded`, `prompt is too long`, `maximum context length`, `input is too long`, `context window`, `too many tokens`).
   - **Fase 2 — Allowlist de 4 códigos canônicos (`RF-11`):**
     - `quota_or_rate_limit`: HTTP 429, `rate_limit_error`, `rate limit`, `quota exceeded`, `usage limit`, `insufficient_quota`, `credit balance`, `billing`, `resource_exhausted`;
     - `provider_or_model_unavailable`: HTTP 500/502/503/504/529, `overloaded_error`, `overloaded`, `service unavailable`, `bad gateway`, `api_error`, `internal server error`, timeout reportado pelo provedor/upstream (`request timed out`, `gateway timeout`, `upstream timeout`, `read timeout`, `connection reset`, `ETIMEDOUT`, `ECONNRESET`);
     - `model_unavailable_or_no_access`: `model_not_found`, `model not found`, `model unavailable`, `no access to model`, `not authorized to use model`, `deprecated model`;
     - `auth_invalid_or_expired`: HTTP 401/403 de autenticação, `authentication_error`, `invalid_api_key`, `invalid api key`, `token expired`, `expired token`, `unauthorized`, `login required`, `not logged in`, `credentials expired`.
   - Qualquer falha que não case com a Fase 2 retorna `None` (não elegível).
3. **Saída estruturada:** o classificador devolve `FallbackTrigger(reason_code, summary_pt_br)` com descrição curta e sanitizada (máx. 300 chars) para uso na aba **Respostas** e em métricas operacionais. O módulo puro `backend/app/services/fallback_errors.py` compartilha as mesmas tabelas de padrões para avaliação conservadora em runners pré-v16.

## Consequências
- **Positivas:** zero falsos positivos em erros de domínio, veredito, permissão ou falhas genéricas; extensível por harness à medida que novos adapters CLI forem adicionados; motivos padronizados para UI e métricas.
- **Negativas / Riscos:** mudanças futuras no formato de mensagens de erro das CLIs `claude` ou `agy` exigem atualizar a tabela de padrões com testes de regressão.

## Alternativas
- **Denylist aberta (fallback em qualquer erro não excluído):** rejeitada por violar diretamente `RF-12` quanto a erro genérico sem causa identificável.
- **Classificação por chamada LLM no backend:** rejeitada por custo, latência e não determinismo.