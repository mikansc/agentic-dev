# US030 - Controlar Execução, Parada e Reinício de Cadeias de Agentes no Card

## 1. Identificação e Enquadramento
- **ID:** US030
- **Épico / Domínio:** Quadros Kanban, Cards, Cadeias e Handoffs
- **Prioridade:** P1
- **Superfícies:** Interface Web (`LogViewer` + `CardChain` com **Parar** `■`, **Executar agente** `▶` e **Reiniciar** `↺`, histórico com rótulo "execução isolada do passo N"), API REST (`PATCH /api/v1/cards/{card_id}/agentic-execution`, `POST .../run`, `POST .../retry`, `POST .../cancel`, `POST .../steps/{step_index}/run`, `POST .../steps/{step_index}/restart`, `POST .../steps/{step_index}/stop`), MCP (`set_card_agentic_execution`, `run_card`, `run_card_agent`, `retry_card`, `cancel_card`, `restart_card_agent`, `stop_card_agent`), WebSocket (`JOB_DISPATCH`, `JOB_CANCEL`, `CARD_UPDATED`, `AGENT_RUN_UPDATED`, `SLOT_QUEUE`; nenhum evento novo para o Play)
- **Casos de Uso Relacionados:** [UC028](../use-cases/UC028%20-%20Controlar%20Execucao%20de%20Card%20e%20Passos%20da%20Cadeia%20de%20Agentes.md)

## 2. História de Usuário
> **Como** membro acompanhando ou ajustando a execução de um card,
> **Quero** alternar `agentic_execution`, disparar cards parados (`run`), reexecutar toda a cadeia (`retry`), cancelar espera/execução (`cancel`), parar um agente em andamento (`stop_step`), executar um único agente isolado da cadeia (`run_step` / **Executar agente** `▶`, `run_card_agent` no MCP) e reiniciar a cadeia a partir de um passo específico com a versão atual do agente (`restart_step`),
> **Para que** eu não desperdice tokens repetindo passos anteriores já bem-sucedidos ou a cadeia inteira quando só preciso rodar ou ajustar um agente específico.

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

### CA05 - Executar um agente isolado da cadeia (Play) com fila e rótulo no histórico
- **Dado** um card não arquivado e não Épico, sem execução ativa, cujo passo em `Não executado` (`not_run` ou `skipped`) ou `Cancelado` (`cancelled`) retorna `can_run = true` em `GET /cards/{id}/chain` (inclusive card `idle` com agentes `not_run`),
- **Quando** o usuário aciona **Executar agente** (`▶`) na `CardChain` (`POST /cards/{id}/steps/{idx}/run` com `{agent_id}`) ou `run_card_agent` no MCP (`card_id`, `step_index`, `agent_id`),
- **Então** a `CardChain` mostra apenas o botão **Executar agente** (sem **Reiniciar**; precedência **Parar** `can_stop` → **Executar agente** `can_run` → **Reiniciar** `can_restart` com status `success`/`failed`); o backend grava runs `isolated = true` no passo original sem `retry_of_run_id`, despacha só aquele `StepSpec` (ou mantém em `queued`/`waiting_slot`/`waiting_clone`) e `CardChain` exibe "O agente {N} executa quando o runner conectar" nesses três status quando `isolated_step_index` está definido; ao concluir com sucesso o card fica `ready_for_review` na coluna atual, e o histórico (`AgentRunList`) rotula o job como "execução isolada do passo {N}" (inclusive no passo 1).

### CA06 - Runner desatualizado mantém o card na fila
- **Dado** um usuário cujos runners falam um protocolo abaixo de 20,
- **Quando** dispara ou move um card para uma coluna com agentes,
- **Então** o card fica em `queued` com a mensagem "Runner desatualizado: para executar cards, o servidor exige o protocolo 20. Atualize o agentic-runner; …" em `last_error` e roda quando um runner atualizado conectar; Discover e épicos não são afetados.

### CA07 - Ações, skills e avisos da execução
- **Dado** um passo de card no Claude,
- **Quando** o runner aplica a seleção de ações e a lista de skills do agente,
- **Então** as ações não selecionadas e as bloqueadas somem do primeiro turno, as skills fora da lista são desligadas e a aba **Respostas** mostra os avisos `skill_not_found` (skill listada inexistente, sem falhar o passo) e `tool_flags_missing` (comando do runner sem `{tool_flags}`).

### CA08 - Atalho para editar o agente a partir da execução do card
- **Dado** a cadeia de agentes e a lista de execuções de um card,
- **Quando** o usuário clica no nome do agente,
- **Então** abre `?agent=<uuid>` em Propriedades → Agentes, sem acionar Play, retry ou parada; sem UUID válido o nome é texto.

## 5. Regras e Restrições de Negócio
- **RN01:** `agentic_execution` governa apenas automações de entrada/avanço; `run`, `retry`, `restart_step` e `run_step` executam sempre que solicitados pelo usuário, com a flag ligada ou desligada, **exceto** em cards `type = "epic"` (vinculados ou eventuais registros legados sem épico), que nunca podem disparar agentes nem ligar `agentic_execution` (`409 epic_card_agent_forbidden`, `can_restart = false`, `can_run = false` e controles ocultos no `LogViewer`).
- **RN05:** Jobs de card exigem runner com protocolo 20 (`CARD_ACTIONS_PROTOCOL_VERSION`); o texto do agente chega em parte fixa (system prompt via `{system_prompt_flags}`) e parte variável (`{prompt}`), concatenadas quando o template não tem o placeholder, o agente tem comando próprio ou o harness não é o Claude.
- **RN02:** Em coluna que consome handoff, reinícios parciais (`start_index > 0`) e Play entregam o handoff completo, com as referências, ao passo executado, como a cadeia inteira; sem handoff disponível o card falha com "Handoff indisponível".
- **RN03:** Compare-and-set no banco impede dois jobs simultâneos para o mesmo card (`409 card_busy`).
- **RN04 (Play):** `run_step` só aceita passos sem run recente válido (`not_run`, `skipped`, `cancelled`); `success`, `failed`, `running` e `pending` retornam `409 step_not_runnable`. A interface só exibe **Reiniciar** em passos `success`/`failed`; em `cancelled`/`not_run`/`skipped` o botão fica oculto mesmo com `can_restart = true` (`frontend/src/components/runs/CardChain.tsx:96`, D12).

## 6. Cenários de Borda e Segurança
- **CB01 - Cadeia alterada antes do restart (`409 chain_changed`) ou passo anterior incompleto (`409 previous_step_not_done`):** Operação recusada claramente antes de despachar; em reinícios ou Plays enfileirados cuja cadeia mudou enquanto aguardavam vaga, o card falha com `last_error` "Não foi possível retomar a partir do agente {N}: …", a marca isolada é limpa e o usuário usa **Tentar novamente**.
- **CB02 - Permissão de acesso ao repositório:** `run`, `retry`, `restart_step` e `run_step` validam `require_dispatch_access` no GitHub App e rodam nos Runners do usuário que acionou.
- **CB03 - Card do tipo Épico (`409 epic_card_agent_forbidden`):** Tentativas via API de executar (`run`, `retry`, `restart_step`, `run_step`) ou ativar `agentic_execution = true` em card `type = "epic"` são rejeitadas com `409 epic_card_agent_forbidden`; na UI, `LogViewer` oculta **Execução Agêntica**, **Executar agentes**, **Tentar novamente** e `CardChain` (`can_restart = false`, `can_run = false`).
- **CB04 - Limitação aceita de D12:** agente em `Falhou` cujo passo anterior não concluiu com `success` continua sem botão (`can_restart = false` por `previous_step_not_done`, `can_run = false` por `step_not_runnable`); contorno: rodar o passo anterior com **Executar agente** e depois **Reiniciar**.
- **CB05 - Ações inválidas no Play:** `409 card_busy`/`conflict` com execução ativa ou duplo clique, `409 card_not_restartable` em card arquivado, `422` para corpo sem `agent_id` ou UUID inválido; a `CardChain` exibe a mensagem do servidor e invalida a cadeia.
- **CB06 - Acesso negado a repositório (`403 repo_access_denied`):** `run`, `retry`, `run_step` e `restart_step` recusam o disparo quando algum vínculo ativo está negado no GitHub, gravando `DISPATCH_ACCESS_DENIED` e exibindo os repositórios negados via `dispatchErrorMessage`.

## 7. Definição de Pronto e Evidências de Referência
- **Critérios de Verificação:** Flag `agentic_execution` na fila/em execução, CAS em `run`, `retry` completo, `stop_step`/`cancel`, `restart_step` preservando `0..idx-1` e versão mais recente, e Play isolado (`run_step`/`run_card_agent`, inclusive os erros da API) com precedência dos botões, mensagem de fila nos três status, rótulo de execução isolada no histórico e regressão de **Reiniciar** oculto em `cancelled`/`not_run`/`skipped` (`Cancelado`/`Não executado`) (verificação negativa).
- **Referências no Código:** `backend/app/schemas/ws_messages.py`, `runner/agentic_runner/executor.py`, `frontend/src/components/runs/AgentRunList.tsx`, `backend/app/api/v1/cards.py`, `backend/app/services/orchestrator.py`, `backend/app/services/card_chain.py`, `backend/app/services/errors.py`, `backend/tests/test_card_chain.py`, `backend/tests/test_card_step_actions.py`, `frontend/src/components/runs/CardChain.tsx`, `frontend/src/components/runs/CardChain.test.tsx`, `frontend/src/components/runs/AgentRunList.tsx`, `frontend/src/components/runs/AgentRunList.test.tsx`, `frontend/src/components/terminal/LogViewer.tsx`, `frontend/src/services/api.ts`, `frontend/src/types/api.ts`.
- **Specs e ADRs Associados:** `docs/adr/1cc2aba3-D5-aplicacao-no-harness-com-lista-negada-ca.md`, `docs/adr/1cc2aba3-D8-jobs-de-card-so-vao-para-runners-com-pro.md`, `docs/adr/1cc2aba3-D10-prompt-do-card-em-parte-fixa-e-variavel.md`, `specs/016-agent-run-retry-stop/spec.md`, `specs/016-agent-run-retry-stop/adr-0011-agent-step-restart.md`, `specs/016-agent-run-retry-stop/contracts/ui-card-chain.md`, `docs/adr/fefb9785-D3-bloqueio-total-de-agentes-automatico-e-m.md`, `docs/adr/76be5000-D2-contrato-rest-post-steps-i-run-e-campos.md`, `docs/adr/76be5000-D3-intencao-isolada-no-card-e-marca-imutave.md`, `docs/adr/76be5000-D7-play-cria-execucao-nova-sem-vinculo-de-retry.md`.
