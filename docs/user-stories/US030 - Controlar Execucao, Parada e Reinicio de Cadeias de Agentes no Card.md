# US030 - Controlar Execução, Parada e Reinício de Cadeias de Agentes no Card

## 1. Identificação e Enquadramento
- **ID:** US030
- **Épico / Domínio:** Quadros Kanban, Cards, Cadeias e Handoffs
- **Prioridade:** P1
- **Superfícies:** Interface Web (`LogViewer` + `CardChain`), API REST (`PATCH /api/v1/cards/{card_id}/agentic-execution`, `POST .../run`, `POST .../retry`, `POST .../cancel`, `POST .../steps/{step_index}/run`, `POST .../steps/{step_index}/restart`, `POST .../steps/{step_index}/stop`), MCP (`set_card_agentic_execution`, `run_card`, `run_card_agent`, `retry_card`, `cancel_card`, `restart_card_agent`, `stop_card_agent`), WebSocket (`JOB_DISPATCH`, `JOB_CANCEL`, `CARD_UPDATED`, `AGENT_RUN_UPDATED`, `SLOT_QUEUE`)
- **Casos de Uso Relacionados:** [UC028](../use-cases/UC028%20-%20Controlar%20Execucao%20de%20Card%20e%20Passos%20da%20Cadeia%20de%20Agentes.md)

## 2. História de Usuário
> **Como** membro acompanhando ou ajustando a execução de um card,
> **Quero** alternar `agentic_execution`, disparar cards parados (`run`), executar só um agente (`run_step`, Play), reexecutar toda a cadeia (`retry`), cancelar espera/execução (`cancel`), parar um agente em andamento (`stop_step`) e reiniciar a cadeia a partir de um passo específico com a versão atual do agente (`restart_step`),
> **Para que** eu não desperdice tokens repetindo passos anteriores já bem-sucedidos quando ajusto um agente ou recupero uma falha pontual.

## 3. Contexto e Motivação
- Em cadeias multi-passo (ex.: Implementador → Revisor → Testador), recomeçar do passo `0` após corrigir o prompt ou falha no passo `2` desperdiça trabalho válido (`specs/016-agent-run-retry-stop`, `adr-0011`).

## 4. Critérios de Aceitação (Dado / Quando / Então)
### CA01 - Parar passo específico ou interromper espera/execução do card
- **Dado** um card com job `running` ou em `waiting_clone`,
- **Quando** o usuário aciona **Parar** (`■`) no passo em execução (`stop_step`), **Interromper** ou **Cancelar espera** (`cancel`),
- **Então** o Runner recebe `JOB_CANCEL` (encerrando com `SIGTERM` e `SIGKILL` após 5s se rodando) e marca os runs pendentes/ativos como `cancelled` liberando a vaga, ou encerra apenas a espera do card em `waiting_clone`.

### CA02 - Reiniciar a partir do passo `idx` preservando passos anteriores e usando versão atual do agente
- **Dado** um card não arquivado onde todos os passos `< idx` terminaram com `success` e a definição de `agent_id` naquela posição da coluna permanece inalterada,
- **Quando** o usuário aciona **Reiniciar** (`↺`) no passo `idx` (`POST .../steps/{idx}/restart` com `{agent_id}`),
- **Então** o backend preserva histórico/consumo dos passos `0..idx-1`, injeta `previous_output` do passo `idx-1` se `chain_previous = true`, instancia novos `AgentRun` usando a definição **atual** do catálogo (`version` atualizado, incluindo `effort` em `StepSpec` e `agent_snapshot`) a partir de `idx` e despacha ao Runner (ou salva `resume_step_index = idx` na fila de vagas).

### CA03 - Controle da flag `agentic_execution` e disparo manual (`run` / `retry`)
- **Dado** um card em `queued`/`waiting_slot` ou em qualquer status sem execução ativa (`idle`, `failed`, `runner_disconnected`, `cancelled`, `success`, `ready_for_review`) com agentes na coluna,
- **Quando** desliga `agentic_execution` na fila ou aciona **Executar agentes** (`run`) / **Tentar novamente** (`retry`),
- **Então** desligar a flag na fila retira o card imediatamente voltando a `idle`; **Executar agentes** fica disponível no detalhe do card independentemente da flag e do status (visível e desabilitado enquanto há execução ativa: `running`, `queued`, `waiting_slot` ou `waiting_clone`), reivindica via CAS um status não ativo para `queued` sem ligar disparos automáticos futuros e despacha a cadeia completa desde `0`; e `retry` reexecuta a cadeia desde `0` limpando qualquer `resume_step_index`.

### CA04 - Parada da cadeia por veredito de erro do agente
- **Dado** um passo cujo agente termina a resposta com `<agent_status>{"status":"error","reason":"…"}</agent_status>`,
- **Quando** o `AGENT_RUN_FINISHED` chega ao backend com `outcome = "error"`,
- **Então** a cadeia é interrompida, os passos seguintes não executam, o card fica `failed` com `last_error` igual ao motivo (`outcome_reason`, truncado em 500 caracteres) e o `auto_advance` é bloqueado; para reprocessar, o usuário roda **Tentar novamente** (`retry`).

### CA05 - Executar só um agente (Play) sem rodar a cadeia
- **Dado** um card não arquivado e não do tipo épico, sem execução ativa, com o passo `idx` elegível (`can_run = true` em `GET /cards/{id}/chain`) e `agent_id` inalterado,
- **Quando** o usuário aciona `POST .../steps/{idx}/run` com `{agent_id}` ou `run_card_agent` no MCP,
- **Então** o backend despacha apenas o passo `idx` (`isolated_step_index` e runs `isolated = true`), sem rodar os passos anteriores ou seguintes, e o card vai para `ready_for_review` no sucesso; fora das condições, retorna `409` (`card_busy`, `chain_changed`, `step_not_runnable`, `epic_card_agent_forbidden` ou `card_not_restartable`).

## 5. Regras e Restrições de Negócio
- **RN01:** `agentic_execution` governa apenas automações de entrada/avanço; `run`, `run_step`, `retry` e `restart_step` executam sempre que solicitados pelo usuário, com a flag ligada ou desligada, **exceto** em cards `type = "epic"` (vinculados ou eventuais registros legados sem épico), que nunca podem disparar agentes nem ligar `agentic_execution` (`409 epic_card_agent_forbidden`, `can_restart = false`, `can_run = false` e controles ocultos no `LogViewer`).
- **RN02:** Reinícios parciais (`start_index > 0`) nunca reenviam o handoff da coluna anterior, pois este pertence exclusivamente ao passo `0`.
- **RN03:** Compare-and-set no banco impede dois jobs simultâneos para o mesmo card (`409 card_busy`).

## 6. Cenários de Borda e Segurança
- **CB01 - Cadeia alterada antes do restart (`409 chain_changed`) ou passo anterior incompleto (`409 previous_step_not_done`):** Operação recusada claramente antes de despachar; em reinícios enfileirados cuja cadeia mudou enquanto aguardavam vaga, o card falha orientando **Tentar novamente**.
- **CB02 - Permissão de acesso ao repositório:** `run`, `run_step`, `retry` e `restart_step` validam `require_dispatch_access` no GitHub App e rodam nos Runners do usuário que acionou.
- **CB03 - Card do tipo Épico (`409 epic_card_agent_forbidden`):** Tentativas via API/MCP de executar (`run`, `run_step`, `retry`, `restart_step`) ou ativar `agentic_execution = true` em card `type = "epic"` são rejeitadas com `409 epic_card_agent_forbidden`; na UI, `LogViewer` oculta **Execução Agêntica**, **Executar agentes**, **Tentar novamente** e `CardChain`.

## 7. Definição de Pronto e Evidências de Referência
- **Critérios de Verificação:** Flag `agentic_execution` na fila/em execução, CAS em `run`, Play (`run_step`/`run_card_agent`) isolado e seus erros, `retry` completo, `stop_step`/`cancel`, e `restart_step` preservando `0..idx-1` e versão mais recente.
- **Referências no Código:** `backend/app/api/v1/cards.py`, `backend/app/services/orchestrator.py`, `backend/app/services/card_chain.py`, `frontend/src/components/runs/CardChain.tsx`, `frontend/src/components/terminal/LogViewer.tsx`.
- **Specs e ADRs Associados:** `specs/016-agent-run-retry-stop/spec.md`, `specs/016-agent-run-retry-stop/adr-0011-agent-step-restart.md`, `docs/adr/fefb9785-D3-bloqueio-total-de-agentes-automatico-e-m.md`.
