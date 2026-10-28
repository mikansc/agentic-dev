# Contract: Interface — controles por agente no detalhe do card

**Feature**: 016-agent-run-retry-stop

## Onde

Detalhe do card (`components/terminal/LogViewer.tsx`), acima de `CardRuns`: novo componente `components/runs/CardChain.tsx`. O histórico (`CardRuns` / `AgentRunList`) continua abaixo, inalterado, exceto o rótulo do job (ver abaixo). Os botões de card ("Cancelar", "Tentar novamente", "Arquivar") continuam onde estão (FR-015).

## `CardChain`

- Query `queryKeys.cardChain(cardId)` → `api.getCardChain(cardId)`.
- Lista ordenada (`<ol aria-label="Agentes da coluna">`), um item por passo (`data-testid="chain-step-{step_index}"`):
  - `{step_index + 1}. {agent.name}`, `v{agent_version}`, `CanWriteBadge` se `can_write`, ícone `Link2` se `chain_previous`.
  - Status com o mesmo `Status` / `RUN_STATUS_LABELS` de `AgentRunList`; `not_run` → "Não executado".
  - Ação (no máximo um ícone por passo):
    - `can_stop` → botão ícone `Square` (lucide), `aria-label="Parar agente"`, `title="Parar agente"`, variante `danger`.
    - `can_restart` → botão ícone `RotateCcw`, `aria-label="Reiniciar agente"`, `title="Reiniciar agente"`.
    - nenhum dos dois → sem botão.
  - Desabilitado enquanto a mutação daquele card estiver pendente (cliques repetidos).
- Coluna sem agentes → componente não renderiza nada.
- Card com `card_status = queued` e `resume_step_index` definido → nota "Na fila: retoma a partir de {nome do agente} quando o runner conectar."
- Erro da mutação → `ErrorText` com `errorMessage(error)` (mensagem do servidor, ex.: "A cadeia da coluna mudou…"), e a query `cardChain` é invalidada.

Estilo com styled-components e tema existente; nada de Tailwind.

## `api.ts`

```ts
getCardChain: (cardId: string) => data<CardChain>(http.get(`/cards/${cardId}/chain`)),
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

Para um job cujo primeiro passo tem `step_index > 0`, o rótulo vira "Execução mais recente · retomada a partir do passo {n}" (ou "Execução anterior · …"). Nada mais muda.

## Testes (Vitest + Testing Library)

`CardChain.test.tsx`:

1. Passo `running` com `can_stop` → só "Parar agente"; clique chama `stopCardStep(card, i, agent_id)`.
2. Passo `failed` com `can_restart` → só "Reiniciar agente"; clique chama `restartCardStep`.
3. Passo `skipped` sem permissão → nenhum botão.
4. Cadeia de 1 agente `failed` → "Reiniciar agente" presente (FR-011).
5. Botão desabilitado enquanto a mutação está pendente.
6. Erro 409 → mensagem exibida.
7. Card `queued` com `resume_step_index` → nota da fila.

`useWebSocket.test.ts`: `AGENT_RUN_UPDATED` e `CARD_UPDATED` invalidam `cardChain`; `CARD_DELETED` remove.

`AgentRunList.test.tsx`: rótulo "retomada a partir do passo n".
