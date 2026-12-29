# ADR: Execução do fallback em turnos de Discover e refinamento técnico no Local Runner e protocolo v22

## Contexto
Turnos de **Discover** (`product`: `chat`, `close`) e **refinamento técnico** (`technical`: `chat`, `tech_close`) são despachados via `DISCOVER_DISPATCH` e executados por `Executor.run_discover_job` fora da fila de vagas (`SlotLimiter`), no `PlanningWorkspace` somente leitura do projeto. Diferentemente de `_run_step` (usado em cards e geração de cards), `run_discover_job` hoje ignora `step.fallback`, não bufferiza os registros da tentativa principal e emite `DISCOVER_FINISHED` com um único campo `usage`. Runners existentes nas versões `v19`, `v20` e `v21` continuarão conectados (`MIN_RUNNER_PROTOCOL_VERSION = 19`) e ignorariam silenciosamente um `step.fallback` em `DISCOVER_DISPATCH`.

## Decisão
1. **Protocolo WebSocket `v22` aditivo:**
   - Atualizar `PROTOCOL_VERSION` (`runner/agentic_runner/client.py`) e `RUNNER_PROTOCOL_VERSION` (`backend/app/schemas/ws_messages.py`) para `22`, mantendo `MIN_RUNNER_PROTOCOL_VERSION = 19`.
   - Adicionar `DISCOVER_FALLBACK_PROTOCOL_VERSION = 22` e `RunnerConnection.supports_discover_fallback` (`protocol_version >= 22`) em `backend/app/services/connection_manager.py`.
   - Em `DiscoverDispatch`, preencher `step.fallback = _fallback_spec(turn.agent_snapshot)` quando o agente tiver fallback configurado; chamar `provider_profile_service.attach_agent_env(session, [step], include_fallback=runner.supports_discover_fallback)` para nunca enviar segredos do fallback a runners `< 22` e marcar `profile_unavailable = True` sem abortar o despacho se o perfil do fallback não puder ser descriptografado.
   - Adicionar `fallback: FallbackReport | None = None` e `primary_attempt: PrimaryAttemptReport | None = None` em `DiscoverFinished`.
2. **Execução no Runner (`Executor.run_discover_job`):**
   - Redigir os segredos combinados do principal e do fallback (`_step_secrets` + `_fallback_secrets`) no `LogCoalescer`, em `_PrimaryLogBuffer` (256 KB no tail, instanciado somente quando `step.get("fallback")` está presente) e nos campos finais de `DISCOVER_FINISHED`.
   - Preservar o recomeço automático de `SessionNotFound` no modelo principal (`session_id=None`, `session_reset=True`) antes de classificar falha para fallback.
   - Quando a tentativa principal falhar por motivo elegível (`classify_failure`), após a reversão automática do `workspace_guard.restore_workspace`:
     - emitir no stream `system` (`DISCOVER_LOG`): `↻ Primary model failed (<reason_summary>); trying fallback model <label> once\n`;
     - verificar `profile_unavailable` e `_ensure_adapter_available(fallback_adapter, discover=True)` sob demanda;
     - executar uma única tentativa com `build_fallback_step(step, fallback)` passando obrigatoriamente `session_id=None` (`build_discover_prompt(job, with_context=True)` com `idea_context`, `context` técnico, `transcript` visível completo e `message`), sob novo `workspace_guard.snapshot_workspace` somente leitura;
     - separar `primary_attempt.usage` (consumo da tentativa principal) de `result["usage"]` (consumo exclusivo do fallback) e compor erro duplo/impedimento com `compose_failure`.
   - Em `asyncio.CancelledError` durante o principal, encerrar como `cancelled` sem acionar fallback; durante o fallback, marcar `fallback.status = "cancelled"` e encerrar como `cancelled`.
3. **Verificação prévia e runners pré-`v22` (`RF-11`):**
   - `check_discover_ready` e `required_harnesses([step])` avaliam apenas `step.harness` (principal).
   - Se um runner `< 22` finalizar o turno como `failed` para um passo com `fallback` no snapshot e `classify_pre_v17_failure(error=msg.error, output=msg.output)` retornar gatilho elegível, o backend grava `fallback_info` com `status="outdated_runner"` (`OUTDATED_RUNNER_DETAIL`) e compõe o erro com ambos os motivos.

## Consequências
- **Positivas:** zero espera em fila de vagas; isolamento completo de sessão e credenciais entre provedores diferentes (`claude` ↔ `agy`); zero overhead de memória/rede em turnos sem fallback; compatibilidade retroativa com runners `v19`/`v20`/`v21`.
- **Negativas / Riscos:** runners `v19`/`v20`/`v21` só terão suporte efetivo a fallback em Discover/refinamento técnico após atualização do pacote `agentic-runner` para `v22` (recebendo diagnóstico explícito `outdated_runner` até lá).

## Alternativas
- **Unificar `run_discover_job` dentro de `_run_step` emitindo `AGENT_RUN_STARTED`/`AGENT_RUN_FINISHED`:** rejeitada porque conversas não criam linhas em `agent_runs` (a fonte de verdade é `discover_turns` + `discover_messages`) e exigiriam alterar todo o protocolo de eventos de conversa.
- **Retentar fallback pelo backend criando um segundo `DiscoverTurn`:** rejeitada por poluir o histórico de turnos, duplicar gatilhos e quebrar a atomicidade de cancelamento (**Interromper**).