# Contract: Interface — controles por agente no detalhe do card

**Feature**: 016-agent-run-retry-stop

## Onde

Detalhe do card (`components/terminal/LogViewer.tsx`), acima de `CardRuns`: novo componente `components/runs/CardChain.tsx`. O histórico (`CardRuns` / `AgentRunList`) continua abaixo, inalterado, exceto o rótulo do job (ver abaixo). Os botões de card ("Cancelar", "Tentar novamente", "Arquivar") continuam onde estão (FR-015).

## `CardChain`

- Query `queryKeys.cardChain(cardId)` → `api.getCardChain(cardId)`.
- Lista ordenada (`<ol aria-label="Agentes da coluna">`), um item por passo (`data-testid="chain-step-{step_index}"`):
  - `{step_index + 1}. {agent.name}`, `v{agent_version}`, `CanWriteBadge` se `can_write`, ícone `Link2` se `chain_previous`.
  - Status com o mesmo `Status` / `RUN_STATUS_LABELS` de `AgentRunList`; `not_run` e `skipped` → "Não executado".
  - Ação (no máximo um ícone por passo, na precedência `can_stop` → `can_run` → `can_restart`; Play e Reiniciar nunca aparecem juntos, D11):
    - `can_stop` → botão ícone `Square` (lucide), `aria-label="Parar agente"`, `title="Parar agente"`, variante `danger`.
    - `can_run` → botão ícone `Play`, `aria-label="Executar agente"`, `title="Executar agente"`, variante `ghost`, tamanho `sm`; clique chama `runCardStep(card, step_index, agent_id)`.
    - `can_restart` **e** `status` em `success` ou `failed` → botão ícone `RotateCcw`, `aria-label="Reiniciar agente"`, `title="Reiniciar agente"`, variante `ghost`, tamanho `sm`; clique chama `restartCardStep(card, step_index, agent_id)`.
    - Reiniciar fica oculto fora de `success`/`failed` — em `cancelled`/`not_run`/`skipped`, por exemplo — mesmo com `can_restart = true` (ex.: passo `cancelled` ou `skipped` cujo `can_restart` o backend ainda aceita), D12.
    - nenhuma das condições → sem botão.
  - Desabilitado enquanto a mutação daquele card estiver pendente (cliques repetidos).
- Coluna sem agentes → componente não renderiza nada.
- Card com `card_status = queued` e `resume_step_index` definido → nota "Na fila: retoma a partir de {nome do agente} quando o runner conectar."
- Card em `queued`, `waiting_slot` ou `waiting_clone` com `isolated_step_index` definido → nota "O agente {isolated_step_index + 1} executa quando o runner conectar", ao lado da nota de retomada quando houver (D13).
- Erro da mutação → `ErrorText` com `errorMessage(error)` (mensagem do servidor, ex.: "A cadeia da coluna mudou…"), e a query `cardChain` é invalidada.

Estilo com styled-components e tema existente; nada de Tailwind.

## `api.ts`

```ts
getCardChain: (cardId: string) => data<CardChain>(http.get(`/cards/${cardId}/chain`)),
runCardStep: (cardId: string, stepIndex: number, agentId: string) =>
  data<TaskCard>(http.post(`/cards/${cardId}/steps/${stepIndex}/run`, { agent_id: agentId })),
restartCardStep: (cardId: string, stepIndex: number, agentId: string) =>
  data<TaskCard>(http.post(`/cards/${cardId}/steps/${stepIndex}/restart`, { agent_id: agentId })),
stopCardStep: (cardId: string, stepIndex: number, agentId: string) =>
  data<TaskCard>(http.post(`/cards/${cardId}/steps/${stepIndex}/stop`, { agent_id: agentId })),
```

## `useWebSocket.ts`

- `queryKeys.cardChain = (cardId) => ['cardChain', cardId]`.
- `AGENT_RUN_UPDATED` com `run.card_id` → além do upsert atual em `cardRuns`, `invalidateQueries(cardChain(run.card_id))`.
- `CARD_UPDATED` → `invalidateQueries(cardChain(card.id))`.
- `CARD_DELETED` → `removeQueries(cardChain(card_id))`.
- `AGENTS_CHANGED` e mudança de pipeline (já invalidam `agents`/`pipeline`) → invalidar também `['cardChain']` (versão e cadeia atuais).

`invalidateQueries` só refaz queries montadas; com o detalhe fechado, não há requisição (SC-003 com o detalhe aberto).

## `AgentRunList`

Para um job cujo primeiro passo tem `step_index > 0`, o rótulo vira "Execução mais recente · retomada a partir do passo {n}" (ou "Execução anterior · …"). Se o job tiver qualquer run com `isolated = true` (Play), o rótulo vira "Execução mais recente · execução isolada do passo {step_index + 1}" — inclusive no passo `1` — no lugar de "retomada a partir do passo {n}" (D15). Nada mais muda.

## Testes (Vitest + Testing Library)

`CardChain.test.tsx`:

1. Passo `running` com `can_stop` (mesmo com `can_run`/`can_restart`) → só "Parar agente"; clique chama `stopCardStep(card, i, agent_id)`.
2. Passo `failed`/`success` com `can_restart` → só "Reiniciar agente"; clique chama `restartCardStep` (CA-02).
3. Passo `not_run`/`skipped`/`cancelled` com `can_run` → só "Executar agente" (sem Reiniciar); clique chama `runCardStep(card, i, agent_id)`.
4. Card `idle` com agentes `not_run` e `can_run` → Play visível (CA-03).
5. Regressão D12: passo `cancelled`/`not_run`/`skipped` com `can_restart = true` → nenhum botão (Reiniciar oculto).
6. Passo `skipped` com `can_run = false` e `can_restart = false` → nenhum botão.
7. Cadeia de 1 agente `failed` → "Reiniciar agente" presente (FR-011).
8. Botão desabilitado enquanto a mutação está pendente (Reiniciar e Play).
9. Erro 409 → mensagem exibida.
10. Card `queued` com `resume_step_index` → nota da fila.
11. Card `queued`/`waiting_slot`/`waiting_clone` com `isolated_step_index` → nota "O agente {n} executa quando o runner conectar", ao lado da nota de retomada quando ambas existem; oculta fora desses status ou sem `isolated_step_index`.

`useWebSocket.test.ts`: `AGENT_RUN_UPDATED` e `CARD_UPDATED` invalidam `cardChain`; `CARD_DELETED` remove.

`AgentRunList.test.tsx`: rótulo "retomada a partir do passo n"; job com run `isolated = true` recebe "execução isolada do passo n" no lugar, inclusive no passo 1.
