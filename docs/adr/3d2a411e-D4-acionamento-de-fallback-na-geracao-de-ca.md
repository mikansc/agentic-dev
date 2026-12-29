# ADR: Orquestração de fallback na geração de cards e reconciliação pós-execução do épico

## Contexto
Na preparação de épicos (`backend/app/services/epic_execution.py` e `orchestrator.py`), os repositórios afetados são preparados um a um (`prepare` / `update_adrs`, ações determinísticas de Git/GitHub sem LLM) e, ao final, `generate_cards` executa o agente gerador de cards via `EPIC_DISPATCH` no `Executor.run_epic_job`, que já chama `_run_steps` → `_run_step(..., workspace=workspace, force_read_only=True)`. Hoje o fallback não atua na geração de cards apenas porque `dispatch_epic_job` chama `step_specs([step])` sem `include_fallback=True`. Adicionalmente, a validação de `CardsEnvelope` (incluindo `normalize_cards_envelope` e `resolve_card_repositories`) roda em `on_epic_finished` ao receber `EPIC_FINISHED`, depois de `handle_agent_run_finished` já ter gravado `AgentRun`.

## Decisão
1. **Despacho e checagem prévia (`orchestrator.py`):**
   - Em `dispatch_epic_job`, para `epic.job_action == epic_execution.GENERATE_CARDS`, gerar `specs = step_specs([step], include_fallback=True)` (mantendo `restrict=False`).
   - Manter `_epic_required_harnesses` e `required_harnesses(specs)` lendo apenas `spec.harness` (`RF-11`).
   - Resolver credenciais com `provider_profile_service.attach_agent_env(session, specs, include_fallback=runner.supports_fallback)`, tolerando erro no perfil do fallback via `profile_unavailable = True`.
   - Manter `prepare`, `update_adrs` e cards controladores `type == "epic"` sem `FallbackSpec`.
2. **Segurança e redação no Runner (`executor.py`):**
   - Em `run_epic_job`, coletar os segredos de todos os `job["steps"]` e seus respectivos `fallback` para redigir qualquer mensagem emitida no `except Exception` (`EPIC_LOG` e `EPIC_FINISHED.error`, `RNF-01`), mantendo execução na mesma vaga de `self.slots` e reversão integral via `workspace_guard` (`RNF-02`).
3. **Reconciliação de falha de envelope e `outdated_runner` (`epic_execution.py`, `orchestrator.py`):**
   - Se `EPIC_FINISHED` chegar com `status == "failed"` de um runner sem suporte a fallback que gerou `fallback_info.status == "outdated_runner"`, usar o erro composto persistido em `AgentRun.error` para `epic.prepare_error`.
   - Em `on_epic_finished`, quando `msg.status == "success"`, resolver `_card_generator_model` priorizando o modelo efetivo que respondeu (o fallback, quando `last_run.fallback_info` tiver `status == "success"`) para eventual `normalize_cards_envelope`. Se o envelope continuar inválido (`INVALID_CARDS`) ou `resolve_card_repositories` falhar:
     - atualizar `last_run.status = AgentRunStatus.FAILED`, `last_run.outcome = AgentRunOutcome.ERROR` e `last_run.outcome_reason`;
     - se `last_run` havia concluído via fallback (`fallback_info.status == "success"`), atualizar `fallback_info` com `status = "failed"` e `error = <motivo>`, atualizar o `UsageRecord` de `attempt_index = 2` para `run_status = "failed"`, compor `composed = compose_failure(primary_error, fallback_label, <motivo>)` em `last_run.error` e `epic.prepare_error`, e retransmitir `AGENT_RUN_UPDATED`;
     - manter `EpicRepository.prepare_status == PrepareStatus.DONE` inalterado, de modo que **Tentar de novo** (`retry_preparation`) reexecute diretamente `generate_cards` sem repetir repositórios concluídos (`RF-10`).

## Consequências
- **Positivas:** reaproveitamento total da mecânica testada de `_run_step`, `AgentRun` e `_record_run_usage`; consistência exata entre `epic.prepare_error`, o aviso persistente na aba **Tarefas** e a classificação de **Desperdício** em falhas de formato pós-fallback.
- **Negativas / Riscos:** `on_epic_finished` passa a mutar `last_run` e seu `UsageRecord` em falhas semânticas de envelope, exigindo teste dedicado dessa transição.

## Alternativas
- **Validar `CardsEnvelope` dentro do Runner antes de `AGENT_RUN_FINISHED`:** rejeitada porque a normalização estruturada (`Instructor` + modelo configurado na plataforma) e a resolução dos vínculos ativos de repositório do épico pertencem ao plano de controle no backend.