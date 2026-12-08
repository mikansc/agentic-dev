# ADR: Substituição de `window.confirm` por `ConfirmDialog` Assíncrono em `kanban/Board.tsx`

## Contexto
`frontend/src/components/kanban/Board.tsx` hoje recebe `confirmInterrupt?: (card: TaskCard) => boolean` com default `window.confirm(...)`, invocado sincronamente no callback `onError` da mutação `move` quando o backend retorna `job_running`. `window.confirm` bloqueia a thread principal, foge do Design System e viola o critério de aceite de eliminação total de diálogos nativos.

## Decisão
Remover `window.confirm` e a prop síncrona `confirmInterrupt`, substituindo-os por estado React `pendingInterrupt: { card: TaskCard; column: ColumnKey } | null` e renderização condicional de `ConfirmDialog` (`components/ui`). Ao receber `job_running` com `!vars.force`, `onError` grava `pendingInterrupt`; confirmar chama `move.mutate({ ...pendingInterrupt, force: true })` e limpa o estado; cancelar apenas limpa o estado.

## Consequências
- Experiência visual, foco, `Escape` e acessibilidade idênticos aos demais diálogos destrutivos da aplicação.
- `Board.test.tsx` testa o diálogo real via `role="dialog"` e clique no botão de confirmação.
- Nenhuma mudança de contrato REST (`api.moveCard(id, column, { force: true })` permanece idêntico).

## Alternativas
- **Manter `confirmInterrupt` como hook opcional paralelo ao `ConfirmDialog`:** duplicaria ramificações de controle apenas para conveniência de teste.