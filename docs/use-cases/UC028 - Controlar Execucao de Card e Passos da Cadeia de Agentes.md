# UC028 - Controlar Execução de Card e Passos da Cadeia de Agentes

## 1. Visão Geral
- **ID:** UC028
- **Domínio:** Quadros Kanban e Cards
- **Objetivo:** Controlar granularmente a execução de um card na sua coluna atual: habilitar/desabilitar a flag `agentic_execution`, disparar manualmente a cadeia da coluna (`run`), tentar novamente toda a cadeia (`retry`), cancelar execução/espera (`cancel`), parar um passo específico (`stop_step`), executar um único passo isolado (`run_step` / Play, tool MCP `run_card_agent`) ou reiniciar a cadeia a partir de um passo específico (`restart_step`).
- **Superfícies de Acesso:** Interface Web (`LogViewer` → checkbox **Execução Agêntica**, **Executar agentes**, **Tentar novamente**, **Interromper**, **Cancelar espera** e `CardChain` com ícones **Parar** `■`, **Executar agente** `▶` e **Reiniciar** `↺`), API REST (`PATCH /api/v1/cards/{card_id}/agentic-execution`, `POST /api/v1/cards/{card_id}/run`, `POST .../retry`, `POST .../cancel`, `POST .../steps/{step_index}/run`, `POST .../steps/{step_index}/restart`, `POST .../steps/{step_index}/stop`), MCP (`set_card_agentic_execution`, `run_card`, `run_card_agent`, `retry_card`, `cancel_card`, `restart_card_agent`, `stop_card_agent`), WebSocket (`/ws/runners`, `/ws/clients`; nenhum evento novo para o Play).

## 2. Atores e Permissões
- **Ator Principal:** Usuário autenticado (membro ou administrador).
- **Atores Secundários:** Local Runner do solicitante (`JOB_DISPATCH`, `JOB_CANCEL`), Browser Clients (`CARD_UPDATED`, `AGENT_RUN_UPDATED`, `SLOT_QUEUE`).
- **Pré-condições de Permissão:** `run`, `retry`, `steps/{idx}/restart` e `steps/{idx}/run` exigem acesso ao repositório via GitHub App (`require_dispatch_access`) e executam nos runners do usuário que acionou; todas as mutações exigem escopo `write` em PAT/MCP.

## 3. Pré-condições
- Card não está arquivado, seu épico (se houver) está ativo e `card.type != "epic"` (cards do tipo Épico têm bloqueio total de execução de agentes).
- Para `run`: card em coluna com pelo menos 1 agente e sem execução ativa (`idle`, `failed`, `runner_disconnected`, `cancelled`, `success` ou `ready_for_review`); `running`, `queued`, `waiting_slot` e `waiting_clone` são recusados. A flag `agentic_execution` não é condição.
- Para `run_step` (Play): card não arquivado, não Épico e sem execução ativa (`running`, `queued`, `waiting_slot` ou `waiting_clone`); `agent_id` confere com a posição atual da cadeia; o run mais recente válido do passo é ausente (`not_run`), `skipped` ou `cancelled` (`success`, `failed`, `running` e `pending` retornam `step_not_runnable`). Não depende dos passos anteriores nem da flag `agentic_execution`.
- Para `retry`: card em `failed`, `runner_disconnected`, `cancelled` ou `queued`.
- Para `cancel`: card em `running` ou `waiting_clone`.
- Para `restart_step`: cadeia da coluna não mudou naquela posição (`agent_id` confere), todos os passos anteriores concluíram com `success`, e card não está em `running`, `waiting_slot`, `waiting_clone` ou `idle` (no estado válido de restart).
- Para `stop_step`: passo `step_index` está com o agente atualmente em execução (`running`).

## 4. Pós-condições
- **Em caso de sucesso:**
  - `set_agentic_execution(false)` enquanto em `queued` ou `waiting_slot` retira imediatamente o card da fila voltando para `idle`; desligar enquanto `running` deixa o job terminar e bloqueia apenas futuros avanços automáticos.
  - `run` e `retry` disparam a cadeia completa desde o índice `0` (diferença: `retry` vincula `retry_of_run_id` aos runs anteriores da coluna).
  - `restart_step` cria execução a partir de `step_index`, injetando a resposta anterior (`previous_output` caso `chain_previous = true`) e usando a versão **atual** do agente no catálogo (incluindo `effort` vigente em `StepSpec` e `agent_snapshot`); se não houver runner/vaga, salva `resume_step_index = step_index`.
  - `run_step` (Play) grava `isolated_step_index = step_index` e `isolated_agent_id = agent_id` no card e zera `resume_step_index`, `queued_at`, `auto_resume_attempts`, `auto_resume_window_started_at` e `auto_resume_pending`; com runner/vaga/clone despacha um único `StepSpec` no `step_index` original com runs `isolated = true`, sem `retry_of_run_id`, com `previous_output` só quando há run anterior com sucesso e `chain_previous`, handoff de entrada só no passo `0` e `produce_handoff` só se for o último passo da coluna; sem recurso, permanece em `queued`/`waiting_slot`/`waiting_clone` preservando a marca. No fim do job isolado, sucesso vai para `ready_for_review` na coluna atual (sem mover ou arquivar o card); a marca isolada é limpa em todo estado terminal e nas ações que redefinem a execução.
  - `cancel` / `stop_step` envia `JOB_CANCEL` ao runner (se em execução), encerra runs pendentes/em curso como `cancelled` e libera o slot na fila.
- **Em caso de falha:**
  - Compare-and-set no banco impede duplo disparo concorrente em `run`, `restart_step` ou `run_step` (`409 Conflict` / `card_busy`).

## 5. Fluxo Principal
1. O usuário abre o detalhe de um card (`LogViewer`) e visualiza `CardChain` (lista ordenada dos agentes da coluna com status da última execução e ações por passo). A ação de cada passo segue a precedência **Parar** (`can_stop`) → **Executar agente** (`can_run`) → **Reiniciar** (`can_restart` com status `success` ou `failed`); Play e Reiniciar nunca aparecem juntos.
2. Em uma coluna com agentes, o usuário sempre vê **Executar agentes** no detalhe do card (exceto card arquivado ou do tipo Épico); durante uma execução ativa (`running`, `queued`, `waiting_slot` ou `waiting_clone`) o botão permanece visível e desabilitado. Ao clicar (`POST /cards/{id}/run`), o backend reivindica um status não ativo para `queued` via CAS, define `requested_by_id` e despacha a cadeia completa desde o passo `0`, sem ligar a flag automática.
3. Se o card estiver `running`, o usuário pode clicar em **Interromper** (`POST /cards/{id}/cancel`) ou no ícone **Parar** (`■`) do passo ativo (`POST /cards/{id}/steps/{idx}/stop`), enviando `JOB_CANCEL` ao runner (que envia `SIGTERM` e, após 5s, `SIGKILL` ao grupo de processos do agente) e encerrando o restante da cadeia como `cancelled`.
4. Se um passo está `Não executado` (`not_run` ou `skipped`) ou `Cancelado` (`cancelled`), o usuário pode clicar em **Executar agente** (`▶`) naquele passo (`POST /cards/{id}/steps/{idx}/run` com `{agent_id}`, ou `run_card_agent` no MCP com `step_index` e `agent_id`). O backend valida o card e a cadeia, reivindica um status não ativo para `queued` via CAS, persiste a marca isolada e despacha apenas aquele `StepSpec` (passo isolado, sem vínculo de retry); sem runner/vaga/clone o card fica em `queued`/`waiting_slot`/`waiting_clone` e `CardChain` mostra "O agente {N} executa quando o runner conectar". Ao concluir com sucesso, o card fica `ready_for_review` na coluna atual e o histórico marca o job com "execução isolada do passo {N}".
5. Se um passo concluiu (`success`) ou falhou (`failed`) e o usuário ajustou o prompt do agente, clica no ícone **Reiniciar** (`↺`) naquele passo (`POST /cards/{id}/steps/{idx}/restart` com `{agent_id}`).
6. O backend valida que todos os passos `< idx` estão com `success` e que a cadeia atual bate com `agent_id`, obtém `previous_output` (se `chain_previous = true`), cria novos `AgentRun` apenas de `idx` em diante vinculando `retry_of_run_id` e envia `JOB_DISPATCH` com `steps` começando em `step_index` e `previous_output`.
7. Para reexecutar toda a cadeia do zero após falha, queda de runner, cancelamento ou fila pendente sem dono, o usuário pode clicar em **Tentar novamente** (`POST /cards/{id}/retry`), limpando qualquer `resume_step_index` e mantendo o vínculo de retry, ou em **Executar agentes** (`POST /cards/{id}/run`), que também roda desde o passo `0` como execução nova, inclusive com a flag ligada ou em card `success`/`ready_for_review`.

## 6. Fluxos Alternativos
- **FA01 - Desligar Execução Agêntica na fila ou em execução (`PATCH .../agentic-execution`):**
  1. Desmarcar **Execução Agêntica** enquanto `queued` ou `waiting_slot` chama `_skip_automatic_execution`, tirando o card da fila, limpando `resume_step_index` e emitindo `CARD_UPDATED` + `SLOT_QUEUE`.
  2. Ligar a flag novamente nunca dispara execução por si só; exige `run`, `retry` ou novo movimento.
- **FA02 - Cancelar espera de clone (`waiting_clone`):**
  1. Clicar em **Cancelar espera** (`POST /cards/{id}/cancel`) tira apenas o card da espera (`cancelled`), mantendo a solicitação de clone em curso caso haja outros itens ou confirmação pendente.
- **FA03 - Reinício enfileirado quando a cadeia muda enquanto esperava:**
  1. Ao drenar a fila (`_resume_card_job`), se a cadeia da coluna tiver sido alterada incompatibilizando `resume_step_index`, o card vai para `failed` orientando rodar **Tentar novamente**.
- **FA04 - Parada da cadeia por veredito de erro do agente (`<agent_status>`):**
  1. Quando o `AGENT_RUN_FINISHED` de um passo traz `outcome = "error"`, o backend interrompe a cadeia: os passos seguintes não executam, o card fica `failed` com `last_error` igual a `outcome_reason` (motivo do veredito) e o `auto_advance` é bloqueado.
  2. O veredito de erro tem precedência sobre o `<handoff>` da coluna (não há retomada de handoff nem "Invalid handoff"); para reprocessar, o usuário roda **Tentar novamente** (`retry`).
- **FA05 - Play enfileirado quando a cadeia muda enquanto esperava:**
  1. Ao despachar o Play da fila (`_run_isolated_job`), o backend revalida se o passo ainda ocupa a posição e o agente solicitado (`validate_isolated_resume`); se mudou, o card vai para `failed` com `last_error` "Não foi possível retomar a partir do agente {N}: …", a marca isolada é limpa e o usuário usa **Tentar novamente**.
- **FA06 - Play cancelado ou interrompido:**
  1. **Interromper** (`cancel`), **Parar** (`stop_step`) ou qualquer ação que redefine a execução (`retry`, `run`, `move`) limpa a marca isolada do card; o job isolado em andamento recebe `JOB_CANCEL` e o card segue o fluxo de cancelamento existente.

## 7. Fluxos de Exceção e Erros
| Código / Status | Condição | Comportamento Esperado |
|---|---|---|
| `403 repo_access_denied` | Usuário não acessa algum vínculo ativo do projeto no GitHub App em `run`, `retry`, `run_step`, `restart_step` ou `move` | Bloqueia o disparo devolvendo `repositories` e gravando auditoria `DISPATCH_ACCESS_DENIED` (`backend/app/services/repo_access.py`, `backend/app/api/v1/cards.py`); a UI exibe via `dispatchErrorMessage`. |
| `409 card_busy` / `conflict` | `run` ou `run_step` em card com execução ativa (`running`, `queued`, `waiting_slot` ou `waiting_clone`), duplo clique concorrente em `run`, `restart_step` ou `run_step`, ou ação incompatível com status atual | Recusa garantindo no máximo um job por card (`backend/tests/test_card_step_actions.py`). |
| `409 chain_changed` | `agent_id` na posição `step_index` mudou na configuração do quadro (ou o passo não existe) | Recusa `restart_step`/`run_step` solicitando atualizar a visão do card (`backend/tests/test_card_step_actions.py`). |
| `409 previous_step_not_done` | Tentativa de reiniciar passo cujo passo anterior não terminou com `success` | Recusa restart parando na validação de dependência. |
| `409 step_not_runnable` | `run_step` em passo cujo run mais recente válido está `success`, `failed`, `running` ou `pending` | Recusa o Play; só `not_run`, `skipped` ou `cancelled` podem rodar isolados (`backend/app/services/card_chain.py`, `backend/tests/test_card_chain.py`). |
| `409 agent_not_running` | `stop_step` chamado quando o passo não está mais `running` | Recusa sem alterar estado. |
| `409 epic_card_agent_forbidden` | `run`, `retry`, `restart_step`, `run_step` ou `set_agentic_execution(enabled=true)` em card `type = "epic"` | Bloqueia incondicionalmente (também reflete `can_restart = false`, `can_run = false` em `GET /cards/{id}/chain` e oculta controles no `LogViewer`). |
| `409 card_not_restartable` | `restart_step` em card `idle` ou arquivado; `run_step` em card arquivado | Recusa restart ou Play conforme o caso (`backend/app/services/card_chain.py`). |
| `422 body inválido` | `POST .../steps/{step_index}/run` sem `agent_id` ou com UUID inválido | Recusa antes de alterar o card (`backend/tests/test_card_step_actions.py`). |

**Limitação aceita da interface (D12 do épico):** um agente em `Falhou` cujo passo anterior não concluiu com `success` continua sem botão: `can_restart = false` (`previous_step_not_done`) e `can_run = false` (`step_not_runnable`). Contorno: executar o passo anterior com **Executar agente** (Play) e depois acionar **Reiniciar** a partir do passo desejado.

**Guarda da interface:** `CardChain` só mostra **Reiniciar** em passos `success`/`failed` (`frontend/src/components/runs/CardChain.tsx:96`); em `cancelled`/`not_run`/`skipped` o botão fica oculto mesmo quando `GET /cards/{id}/chain` retorna `can_restart = true` (passos `not_run`/`skipped`/`cancelled` disponíveis para nova execução usam **Executar agente** quando `can_run = true`).

## 8. Regras de Negócio
- **RN01:** O parâmetro `agentic_execution` controla apenas disparos **automáticos** (entrada em coluna e `auto_advance`); `run`, `retry`, `restart_step` e `run_step` executam normalmente com a flag ligada ou desligada — **exceto** para cards `type = "epic"`, nos quais todo disparo (automático ou manual) e `set_agentic_execution(enabled=true)` são proibidos.
- **RN02:** Reiniciar a partir do passo `N > 0` preserva o histórico e consumo dos passos `0..N-1`, reusa a resposta do passo `N-1` (se encadeado) e utiliza a definição mais recente do agente no catálogo (incluindo `model_id`, `effort`, `prompt`, `skills`, `command` e `can_write`).
- **RN03:** O runner nunca recebe o handoff da coluna anterior em restarts parciais (`start_index > 0`), pois o handoff é entregue apenas ao passo `0`.
- **RN04:** Um veredito de erro do agente (`<agent_status>{"status":"error","reason":"…"}</agent_status>`) interrompe a cadeia e falha o card com `last_error = reason` (truncado em 500 caracteres), pulando os passos restantes e bloqueando o avanço automático; o veredito tem precedência sobre o `<handoff>` da coluna.
- **RN05 (Play):** `run_step` grava runs com `isolated = true` no `step_index` original, sem `retry_of_run_id`; envia `previous_output` só quando há run anterior com sucesso e `chain_previous = true`; anexa handoff de entrada apenas no passo `0` e produz handoff apenas quando o passo executado era o último da coluna no despacho; no fim com sucesso o card vai para `ready_for_review` na coluna atual sem `move_card` nem `archive_card` (`backend/app/services/orchestrator.py`, `backend/tests/test_card_step_actions.py`).

## 9. Contratos e Referências Técnicas
- **Endpoints / Tools / Comandos / Mensagens WS:** `PATCH /api/v1/cards/{card_id}/agentic-execution`, `POST /api/v1/cards/{card_id}/run`, `POST /api/v1/cards/{card_id}/retry`, `POST /api/v1/cards/{card_id}/cancel`, `POST /api/v1/cards/{card_id}/steps/{step_index}/run`, `POST /api/v1/cards/{card_id}/steps/{step_index}/restart`, `POST /api/v1/cards/{card_id}/steps/{step_index}/stop`, MCP `set_card_agentic_execution`, `run_card`, `run_card_agent`, `retry_card`, `cancel_card`, `restart_card_agent`, `stop_card_agent`, WS `JOB_DISPATCH`, `JOB_CANCEL`, `CARD_UPDATED`, `AGENT_RUN_UPDATED`, `SLOT_QUEUE`.
- **Modelos / Tabelas Principais:** `task_cards` (`isolated_step_index`, `isolated_agent_id`), `agent_runs` (`isolated`).
- **Arquivos de Referência no Código:** `backend/app/api/v1/cards.py`, `backend/app/services/orchestrator.py`, `backend/app/services/card_chain.py`, `backend/app/services/repo_access.py`, `backend/app/services/errors.py`, `backend/tests/test_card_chain.py`, `backend/tests/test_card_step_actions.py`, `frontend/src/components/terminal/LogViewer.tsx`, `frontend/src/components/runs/CardChain.tsx`, `frontend/src/components/runs/AgentRunList.tsx`, `frontend/src/components/projects/repositoryErrors.ts`, `frontend/src/services/api.ts`.
- **Specs e ADRs Relacionados:** `specs/016-agent-run-retry-stop/spec.md`, `specs/016-agent-run-retry-stop/adr-0011-agent-step-restart.md`, `docs/adr/fefb9785-D3-bloqueio-total-de-agentes-automatico-e-m.md`, `docs/adr/76be5000-D2-contrato-rest-post-steps-i-run-e-campos.md`, `docs/adr/76be5000-D3-intencao-isolada-no-card-e-marca-imutave.md`, `docs/adr/76be5000-D7-play-cria-execucao-nova-sem-vinculo-de-retry.md`.
