# Research: Reiniciar e Parar a Execução de um Agente no Card

**Feature**: 016-agent-run-retry-stop | **Date**: 2026-10-27

Ponto de partida no código:

- `backend/app/services/orchestrator.py`: `trigger_column` → `_dispatch_card_job` cria um `job_id`, uma `AgentRun` `pending` por passo da cadeia (`_pending_runs`) e envia `JOB_DISPATCH` com **todos** os passos (`step_specs`, snapshot do agente no momento do envio). `cancel_card` envia `JOB_CANCEL` e fecha os runs (`running` → `cancelled`, `pending` → `skipped`). `retry_card` chama `trigger_column` (cadeia inteira).
- `runner/agentic_runner/executor.py`: `_run_steps` percorre `job["steps"]` com `answer = None` no início; cada passo só recebe a resposta anterior se `chain_previous`. Um passo só começa se o anterior teve sucesso.
- `AgentRun` guarda `job_id`, `step_index`, `agent_id`, `agent_snapshot`, `chained_input`, `output`, `status`. Logs (`AgentRunLog`) por `job_id`.
- Um agente usado em alguma pipeline não pode ser excluído (`agents.delete_agent` → conflito). "Agente excluído" na prática é "agente fora da cadeia atual".

---

## R1. Reiniciar = novo job que começa no passo escolhido

**Decision**: Reiniciar o passo `N` cria um **novo job** (novo `job_id`) com os passos `N..fim` da cadeia **atual** da coluna. Os `AgentRun` `pending` são criados só para esses passos, com o mesmo `step_index` da cadeia (não renumerados). O card passa a `running` com `current_job_id` = novo job, exatamente como em `_dispatch_card_job`.

**Rationale**: Reaproveita todo o fluxo automático (fila, `JOB_FINISHED`, ações da coluna, auto-advance, runner desconectado, logs por job). Manter o `step_index` original faz o histórico e a interface casarem o run com a posição na cadeia. Um job novo deixa os runs antigos intactos (FR-010).

**Alternatives considered**:
- Reabrir o job antigo e reenviar só o passo: quebra a regra "um `job_id` = uma execução" usada em logs, `active_jobs` e na detecção de `JOB_FINISHED` obsoleto.
- Novo tipo de mensagem `STEP_DISPATCH` para um passo só: duplicaria checkout, ações e encerramento no runner, e não continuaria a cadeia.

## R2. Artefato do agente anterior chega pelo campo `previous_output`

**Decision**: `JOB_DISPATCH` ganha `previous_output: str | None = None`. O runner inicia `_run_steps` com `answer = job.get("previous_output")` em vez de `None`. O cloud preenche o campo com o `output` do último `AgentRun` com sucesso do passo `N-1` (mesmo card, coluna e agente da cadeia atual). Para `N = 0` ou passo sem `chain_previous`, o campo vai `None` (o runner já ignora a entrada nesses casos).

O truncamento (`MAX_CHAIN_CHARS`) e o aviso `chain_input_truncated` continuam no runner, como no fluxo automático; o `chained_input` do novo run registra o que o agente recebeu.

**Rationale**: É a menor mudança que faz o passo `N` receber "exatamente" o que receberia no fluxo automático (mesmo `build_card_prompt`, mesma seção "Output of the previous agent"). O artefato já está persistido em `AgentRun.output`; não precisa de armazenamento novo.

**Alternatives considered**:
- Cloud monta o prompt: o prompt é responsabilidade do runner hoje; dividiria a lógica em dois lugares.
- Reexecutar o passo anterior só para regenerar a saída: viola FR-007/SC-002.

## R3. Versão do protocolo do runner sobe para 3

**Decision**: `RUNNER_PROTOCOL_VERSION = 3` no backend e no runner. Runners com protocolo < 3 são recusados no registro com o código 4426 já existente ("Runner outdated").

**Rationale**: Um runner v2 ignoraria `previous_output` e rodaria o passo encadeado **sem** a entrada, produzindo um resultado errado silenciosamente. Recusar o runner antigo é o mesmo mecanismo usado na v2 (catálogo de agentes) e é visível para o usuário. Runner e backend estão no mesmo repositório e sobem juntos.

**Alternatives considered**:
- Guardar a versão em `RunnerConnection` e só mandar reinícios a runners v3: mais ramos (`pick_runner` por capacidade, card na fila com runner "online" mas incapaz) para um caso transitório.
- Manter v2 e aceitar o risco: viola FR-007.

## R4. Ponto de retomada persistido no card enquanto está na fila

**Decision**: Nova coluna `task_cards.resume_step_index INTEGER NULL` (migração `0009_card_resume_step`). Reiniciar sem runner online deixa o card `queued` com `resume_step_index = N`. `on_runner_online` → `trigger_column` respeita o campo: se definido, despacha a partir de `N`; o campo volta a `NULL` ao despachar, ao mover o card e no "tentar novamente" do card (cadeia inteira).

Na hora do despacho as regras de R5 são revalidadas. Se deixaram de valer (cadeia mudou enquanto estava na fila), o card vai para `failed` com `last_error` explicando e orientando a usar "tentar novamente".

**Rationale**: FR-014 exige que o card espere na fila e retome **a partir do agente escolhido**. Hoje a fila não guarda estado além de `status = queued`, e `on_runner_online` reexecutaria a cadeia inteira.

**Alternatives considered**:
- Criar os `AgentRun` `pending` já na fila e deduzir o ponto de retomada deles: muda o significado de `pending` (hoje só existe para jobs despachados) e `recover_after_restart` os marcaria como `skipped`.
- Recusar o reinício com runner offline: contraria FR-014.

## R5. Regras de elegibilidade calculadas no servidor

**Decision**: Um serviço novo `services/card_chain.py` monta a **visão da cadeia** do card: os passos da cadeia atual da coluna, cada um com o seu run mais recente (`AgentRun` com `card_id`, `scope = column`, `target = card.column`, `step_index = i`, maior `created_at`), e calcula por passo:

- `can_stop`: o card está `running`, o run mais recente do passo é do `current_job_id` e está `running`.
- `can_restart`: card não arquivado; card com status em `{failed, cancelled, runner_disconnected, queued, success, ready_for_review}` (não `running` nem `idle`); para todo passo `i < N`, o run mais recente existe, está `success` e o seu `agent_id` é o agente atual do passo `i`.

Se o `agent_id` do run mais recente difere do agente atual do passo (cadeia reordenada/alterada), o passo conta como "sem execução válida". Os mesmos cálculos servem para os botões (via `GET /cards/{id}/chain`) e para validar os pedidos de reiniciar/parar (UI e MCP passam pela mesma rota → FR-012).

**Rationale**: Uma regra só, no servidor, evita divergência entre interface e MCP (SC-006) e entre o que o botão mostra e o que a API aceita. `idle` fica de fora porque, numa coluna com agentes, significa que nada rodou desde que o card chegou; nesse caso o caminho é mover/"tentar novamente".

**Alternatives considered**:
- Calcular no frontend a partir de `cardRuns` + pipeline: duplicaria a regra em TS e no Python; o MCP precisaria de uma terceira cópia.
- Considerar todas as execuções desde a entrada do card na coluna: exigiria um campo `entered_column_at`. Limitação aceita: se o card sai e volta para uma coluna e fica na fila antes de rodar, os runs mais recentes ainda são da visita anterior, o que é coerente com "último artefato produzido por aquele agente para este card nesta coluna".

## R6. Identificação do agente no pedido: posição + agente esperado

**Decision**: As rotas são por posição na cadeia, com o agente esperado no corpo:

- `POST /cards/{card_id}/steps/{step_index}/restart` com `{"agent_id": "<uuid>"}`
- `POST /cards/{card_id}/steps/{step_index}/stop` com `{"agent_id": "<uuid>"}`

Se o passo não existe na cadeia atual ou o agente nele não é o esperado → `409 chain_changed` ("A cadeia da coluna mudou; atualize o card ou use 'Tentar novamente'").

**Rationale**: A posição define "a partir de onde" a cadeia continua; o `agent_id` protege contra reordenação entre a leitura e o clique (o mesmo agente pode aparecer em duas posições, então só `agent_id` não basta). Funciona também para um passo novo que ainda não tem nenhum run (não dá para endereçar por `run_id`).

**Alternatives considered**:
- `POST /runs/{run_id}/restart`: não cobre passos sem run e esconde a posição.
- Só `step_index`: aceitaria reiniciar outro agente se a cadeia mudou.

## R7. Parar = cancelar o job do card, validado pelo passo

**Decision**: `stop` valida `can_stop` (R5) e então executa o mesmo caminho de `cancel_card`: `JOB_CANCEL` ao runner, run em execução → `cancelled`, passos seguintes `pending` → `skipped` ("Não executado"), card → `cancelled`, `current_job_id = None`. Pedir para parar um passo `pending` (o card roda, mas outro passo) é conflito `agent_not_running`.

**Rationale**: Só existe um job por card e o runner executa os passos em sequência; parar um agente é, por definição da spec, parar o resto da cadeia. Reusar o cancelamento mantém SC-004 (o runner já cancela a task asyncio e mata o subprocess).

**Alternatives considered**: interromper só o passo e deixar o runner seguir: contraria a premissa "parar interrompe o restante da cadeia".

## R8. Concorrência e cliques repetidos

**Decision**: As transições do card em `restart` usam compare-and-set: `UPDATE task_cards SET status = :novo, current_job_id = :job ... WHERE id = :id AND status = :lido`; se nenhuma linha muda → `409 card_busy`. No frontend o botão fica desabilitado enquanto a mutação está pendente. `stop` é idempotente do lado do runner (cancelar job inexistente é no-op) e o segundo pedido recebe `409 agent_not_running`.

**Rationale**: Dois pedidos simultâneos (duplo clique, UI + MCP) poderiam ambos ler `failed` e despachar dois jobs. O padrão atual (`retry_card`) não protege; o CAS resolve sem lock explícito e funciona em PostgreSQL e SQLite.

## R9. Versão mais recente do agente

**Decision**: Nada novo: `step_specs` já tira o snapshot do agente **no despacho** a partir de `PipelineStep.agent`. Como o reinício cria um despacho novo, o passo reiniciado e os seguintes usam a configuração atual (FR-009). O run registra `agent_snapshot.version`, que a interface já mostra (`v{version}`), permitindo verificar SC-005. Na fila, vale a configuração no momento do despacho, igual ao fluxo automático.

## R10. Erros novos

| Código | Quando | Mensagem (pt) |
|---|---|---|
| `chain_changed` | passo inexistente ou com outro agente | A cadeia da coluna mudou desde a última leitura. Atualize o card ou use "Tentar novamente" para rodar a cadeia inteira. |
| `previous_step_not_done` | algum passo anterior sem sucesso na execução mais recente | Só é possível reiniciar um agente cujos agentes anteriores concluíram com sucesso. |
| `card_busy` | card `running` (reiniciar) ou perdeu a corrida do CAS | Já existe uma execução em andamento neste card. |
| `agent_not_running` | parar um passo que não está em execução | Este agente não está em execução. |
| `card_not_restartable` | card `idle` ou arquivado | Nenhuma execução desta coluna para retomar. / Cards arquivados não podem ser executados. |

Todos são `ConflictError` (409); o MCP já converte para `conflito/<code>: <mensagem>` (FR-012, FR-013). O cliente da API e o MCP recebem o `code` no corpo do erro como nas features anteriores.

## R11. Tempo real na interface

**Decision**: A visão da cadeia é a query `cardChain(cardId)`. O `useWebSocket` invalida essa query quando chega `AGENT_RUN_UPDATED` com `run.card_id` do card ou `CARD_UPDATED` desse card (só refaz se a query estiver montada, isto é, com o detalhe aberto). A lista de runs (`cardRuns`) continua sendo atualizada no cache como hoje.

**Rationale**: As regras ficam no servidor (R5); um GET pequeno por evento do card aberto cumpre SC-003 (≤ 2 s). Não há eventos novos no WebSocket do navegador.

**Alternatives considered**: evento `CARD_CHAIN_UPDATED` com a visão pronta: mais um contrato e um broadcast a cada evento de run, para todos os clientes do projeto.

## R12. MCP

**Decision**: Três tools em `mcp-server/agentic_mcp/tools/kanban.py` / `read.py`:

- `get_card_chain(card_id)` (READ_ONLY): a visão da cadeia com `can_restart` / `can_stop` por passo.
- `restart_card_agent(card_id, step_index, agent_id)` (WRITE).
- `stop_card_agent(card_id, step_index, agent_id)` (WRITE).

`retry_card` e `cancel_card` ficam como estão, com a descrição apontando para as novas tools quando o objetivo é um agente só. As instruções do servidor ganham uma frase sobre o fluxo "get_card_chain → restart/stop".

**Rationale**: Mesmo padrão das tools existentes (uma tool fina por rota). Os tokens `read` já são barrados pelo middleware em `POST` (FR-016).

## R13. Governança

**Decision**: ADR-0011 (`adr-0011-agent-step-restart.md`) cobre a mudança de esquema (`resume_step_index`) e de protocolo (`previous_output`, protocolo v3). A constituição não precisa de emenda: Princípio II continua valendo (o reinício segue a mesma cadeia e o `auto_advance`), Princípio I intacto (o cloud só envia mensagens pela conexão já aberta pelo runner).

## R14. Testes

- Backend (`uv run pytest`): `test_card_chain.py` (visão da cadeia e regras de R5 em tabela: 1, 3 e 4 passos; cadeia alterada; `idle`; arquivado), `test_card_step_actions.py` (restart com/sem runner, `previous_output` correto, `chain_previous = false`, fila + `on_runner_online`, revalidação na fila, CAS com dois pedidos, stop e passos seguintes `skipped`, auto-advance após reinício), `test_websocket_protocol.py` (`JOB_DISPATCH.previous_output`, recusa de protocolo 2), `test_migrations.py` (0009 up/down).
- Runner (`uv run pytest`): `test_executor.py` — `previous_output` vira a entrada do primeiro passo encadeado; ausência mantém o comportamento atual; protocolo 3 no registro.
- MCP (`uv run pytest`): contrato das 3 tools e fluxo de integração com conflito.
- Frontend (`npm test`): `CardChain.test.tsx` (ícone por status, tooltips/aria-label, botão desabilitado durante a mutação, mensagem de erro de conflito), `useWebSocket.test.ts` (invalidação de `cardChain`).
