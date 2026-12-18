# UC028 - Controlar Execução de Card e Passos da Cadeia de Agentes

## 1. Visão Geral
- **ID:** UC028
- **Domínio:** Quadros Kanban e Cards
- **Objetivo:** Controlar granularmente a execução de um card na sua coluna atual: habilitar/desabilitar a flag `agentic_execution`, disparar manualmente a cadeia da coluna (`run`), tentar novamente toda a cadeia (`retry`), cancelar execução/espera (`cancel`), parar um passo específico (`stop_step`), reiniciar a cadeia a partir de um passo específico (`restart_step`) ou executar um único passo (`run_step`, Play).
- **Superfícies de Acesso:** Interface Web (`LogViewer` → checkbox **Execução Agêntica**, **Executar agentes**, **Tentar novamente**, **Interromper**, **Cancelar espera** e `CardChain` com ícones **Parar** `■` e **Reiniciar** `↺`), API REST (`PATCH /api/v1/cards/{card_id}/agentic-execution`, `POST /api/v1/cards/{card_id}/run`, `POST .../retry`, `POST .../cancel`, `POST .../steps/{step_index}/run`, `POST .../steps/{step_index}/restart`, `POST .../steps/{step_index}/stop`), MCP (`set_card_agentic_execution`, `run_card`, `run_card_agent`, `retry_card`, `cancel_card`, `restart_card_agent`, `stop_card_agent`), WebSocket (`/ws/runners`, `/ws/clients`).

## 2. Atores e Permissões
- **Ator Principal:** Usuário autenticado (membro ou administrador).
- **Atores Secundários:** Local Runner do solicitante (`JOB_DISPATCH`, `JOB_CANCEL`), Browser Clients (`CARD_UPDATED`, `AGENT_RUN_UPDATED`, `SLOT_QUEUE`).
- **Pré-condições de Permissão:** `run`, `retry`, `steps/{idx}/run` e `steps/{idx}/restart` exigem acesso ao repositório via GitHub App (`require_dispatch_access`) e executam nos runners do usuário que acionou; todas as mutações exigem escopo `write` em PAT/MCP.

## 3. Pré-condições
- Card não está arquivado, seu épico (se houver) está ativo e `card.type != "epic"` (cards do tipo Épico têm bloqueio total de execução de agentes).
- Para `run`: card em coluna com pelo menos 1 agente e sem execução ativa (`idle`, `failed`, `runner_disconnected`, `cancelled`, `success` ou `ready_for_review`); `running`, `queued`, `waiting_slot` e `waiting_clone` são recusados. A flag `agentic_execution` não é condição.
- Para `retry`: card em `failed`, `runner_disconnected`, `cancelled` ou `queued`.
- Para `cancel`: card em `running` ou `waiting_clone`.
- Para `restart_step`: cadeia da coluna não mudou naquela posição (`agent_id` confere), todos os passos anteriores concluíram com `success`, e card não está em `running`, `waiting_slot`, `waiting_clone` ou `idle` (no estado válido de restart).
- Para `stop_step`: passo `step_index` está com o agente atualmente em execução (`running`).
- Para `run_step` (Play): card não arquivado e `card.type != "epic"`, sem execução ativa (`running`, `queued`, `waiting_slot` ou `waiting_clone`), cadeia sem mudança naquela posição (`agent_id` confere) e run mais recente válido do passo em `not_run`, `skipped` ou `cancelled` (`can_run = true` em `GET /cards/{id}/chain`); independe dos passos anteriores e da flag `agentic_execution`.

## 4. Pós-condições
- **Em caso de sucesso:**
  - `set_agentic_execution(false)` enquanto em `queued` ou `waiting_slot` retira imediatamente o card da fila voltando para `idle`; desligar enquanto `running` deixa o job terminar e bloqueia apenas futuros avanços automáticos.
  - `run` e `retry` disparam a cadeia completa desde o índice `0` (diferença: `retry` vincula `retry_of_run_id` aos runs anteriores da coluna).
  - `restart_step` cria execução a partir de `step_index`, injetando a resposta anterior (`previous_output` caso `chain_previous = true`) e usando a versão **atual** do agente no catálogo (incluindo `effort` vigente em `StepSpec` e `agent_snapshot`); se não houver runner/vaga, salva `resume_step_index = step_index`.
  - `run_step` (Play) despacha só o `step_index` escolhido (`isolated_step_index` no card e runs com `isolated = true`), sem `retry_of_run_id`; no sucesso o card vai para `ready_for_review` na coluna atual, sem avanço nem arquivamento automáticos. Sem runner/vaga, preserva `isolated_step_index` e a revalidação do despacho falha com `chain_changed` se o passo ou o agente mudou.
  - `cancel` / `stop_step` envia `JOB_CANCEL` ao runner (se em execução), encerra runs pendentes/em curso como `cancelled` e libera o slot na fila.
- **Em caso de falha:**
  - Compare-and-set no banco impede duplo disparo concorrente em `run`, `run_step` ou `restart_step` (`409 Conflict` / `card_busy`).

## 5. Fluxo Principal
1. O usuário abre o detalhe de um card (`LogViewer`) e visualiza `CardChain` (lista ordenada dos agentes da coluna com status da última execução e ações por passo).
2. Em uma coluna com agentes, o usuário sempre vê **Executar agentes** no detalhe do card (exceto card arquivado ou do tipo Épico); durante uma execução ativa (`running`, `queued`, `waiting_slot` ou `waiting_clone`) o botão permanece visível e desabilitado. Ao clicar (`POST /cards/{id}/run`), o backend reivindica um status não ativo para `queued` via CAS, define `requested_by_id` e despacha a cadeia completa desde o passo `0`, sem ligar a flag automática.
3. Se o card estiver `running`, o usuário pode clicar em **Interromper** (`POST /cards/{id}/cancel`) ou no ícone **Parar** (`■`) do passo ativo (`POST /cards/{id}/steps/{idx}/stop`), enviando `JOB_CANCEL` ao runner (que envia `SIGTERM` e, após 5s, `SIGKILL` ao grupo de processos do agente) e encerrando o restante da cadeia como `cancelled`.
4. Para executar só um passo (Play), o usuário consulta `GET /cards/{id}/chain` (ou `get_card_chain` no MCP) e aciona o passo com `can_run = true` (`POST /cards/{id}/steps/{idx}/run` com `{agent_id}` ou `run_card_agent`); o backend valida card, passo e agente e despacha apenas esse passo.
5. Se um passo falhou, foi parado ou concluiu e o usuário ajustou o prompt do agente, clica no ícone **Reiniciar** (`↺`) naquele passo (`POST /cards/{id}/steps/{idx}/restart` com `{agent_id}`).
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

## 7. Fluxos de Exceção e Erros
| Código / Status | Condição | Comportamento Esperado |
|---|---|---|
| `409 card_busy` / `conflict` | `run` ou `run_step` em card com execução ativa (`running`, `queued`, `waiting_slot` ou `waiting_clone`), duplo clique concorrente em `run`, `run_step` ou `restart_step`, ou ação incompatível com status atual | Recusa garantindo no máximo um job por card. |
| `409 chain_changed` | `agent_id` na posição `step_index` mudou na configuração do quadro (ou o passo não existe) | Recusa `run_step`/`restart` solicitando atualizar a visão do card. |
| `409 previous_step_not_done` | Tentativa de reiniciar passo cujo passo anterior não terminou com `success` | Recusa restart parando na validação de dependência. |
| `409 agent_not_running` | `stop_step` chamado quando o passo não está mais `running` | Recusa sem alterar estado. |
| `409 step_not_runnable` | `run_step` em passo cujo run mais recente válido está em `success`, `failed`, `running` ou `pending` | Recusa o Play sem alterar o card (`can_run = false` / `run_blocked_reason = "step_not_runnable"`). |
| `409 epic_card_agent_forbidden` | `run`, `run_step`, `retry`, `restart_step` ou `set_agentic_execution(enabled=true)` em card `type = "epic"` | Bloqueia incondicionalmente (também reflete `can_restart = false` e `can_run = false` em `GET /cards/{id}/chain` e oculta controles no `LogViewer`). |
| `409 card_not_restartable` | `restart_step` em card `idle` ou arquivado, ou `run_step` em card arquivado | Recusa a operação. |

## 8. Regras de Negócio
- **RN01:** O parâmetro `agentic_execution` controla apenas disparos **automáticos** (entrada em coluna e `auto_advance`); `run`, `run_step`, `retry` e `restart_step` executam normalmente com a flag ligada ou desligada — **exceto** para cards `type = "epic"`, nos quais todo disparo (automático ou manual) e `set_agentic_execution(enabled=true)` são proibidos.
- **RN02:** Reiniciar a partir do passo `N > 0` preserva o histórico e consumo dos passos `0..N-1`, reusa a resposta do passo `N-1` (se encadeado) e utiliza a definição mais recente do agente no catálogo (incluindo `model_id`, `effort`, `prompt`, `skills`, `command` e `can_write`).
- **RN03:** O runner nunca recebe o handoff da coluna anterior em restarts parciais (`start_index > 0`), pois o handoff é entregue apenas ao passo `0`.
- **RN04:** Um veredito de erro do agente (`<agent_status>{"status":"error","reason":"…"}</agent_status>`) interrompe a cadeia e falha o card com `last_error = reason` (truncado em 500 caracteres), pulando os passos restantes e bloqueando o avanço automático; o veredito tem precedência sobre o `<handoff>` da coluna.
- **RN05:** O Play (`run_step`) executa apenas o passo escolhido, sem rodar os anteriores nem os seguintes; a elegibilidade vem de `can_run`/`run_blocked_reason` em `GET /cards/{id}/chain`, sem duplicação de regra no MCP ou no frontend.

## 9. Contratos e Referências Técnicas
- **Endpoints / Tools / Comandos / Mensagens WS:** `PATCH /api/v1/cards/{card_id}/agentic-execution`, `POST /api/v1/cards/{card_id}/run`, `POST /api/v1/cards/{card_id}/retry`, `POST /api/v1/cards/{card_id}/cancel`, `POST /api/v1/cards/{card_id}/steps/{step_index}/run`, `POST /api/v1/cards/{card_id}/steps/{step_index}/restart`, `POST /api/v1/cards/{card_id}/steps/{step_index}/stop`, MCP `set_card_agentic_execution`, `run_card`, `run_card_agent`, `retry_card`, `cancel_card`, `restart_card_agent`, `stop_card_agent`, WS `JOB_DISPATCH`, `JOB_CANCEL`, `CARD_UPDATED`, `AGENT_RUN_UPDATED`, `SLOT_QUEUE`.
- **Modelos / Tabelas Principais:** `task_cards`, `agent_runs`.
- **Arquivos de Referência no Código:** `backend/app/api/v1/cards.py`, `backend/app/services/orchestrator.py`, `backend/app/services/card_chain.py`, `frontend/src/components/terminal/LogViewer.tsx`, `frontend/src/components/runs/CardChain.tsx`.
- **Specs e ADRs Relacionados:** `specs/016-agent-run-retry-stop/spec.md`, `specs/016-agent-run-retry-stop/adr-0011-agent-step-restart.md`, `docs/adr/fefb9785-D3-bloqueio-total-de-agentes-automatico-e-m.md`.
