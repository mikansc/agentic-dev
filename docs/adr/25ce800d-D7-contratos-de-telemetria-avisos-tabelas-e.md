# ADR: Contratos de Telemetria, Avisos, Tabelas e Exibição de Dados

## Contexto
O levantamento de UI identificou 23+ badges/chips, 15 notices, 11 tabelas e múltiplos blocos de estado vazio, carregamento, listas chave-valor, blocos de código, avatares e barras de progresso duplicados com inconsistências (como falta de `prefers-reduced-motion` no pulso de `StatusBadge`, `:focus-visible` em `info` no `SortButton` de `UsageCallList` e ausência de `tabular-nums` consistente em colunas numéricas).

## Decisão
1. **`badge.tsx`**:
   - `StatusDotBadge`: agnóstico de domínio, recebe `$tone` (`neutral` | `info` | `success` | `warning` | `danger`), `$pulse?: boolean` (default `false`) e `$dotSize?: number` (`7`–`8px`). A animação `pulse` (`1.2s ease-in-out infinite`) é explicitamente neutralizada via `@media (prefers-reduced-motion: reduce) { animation: none; }`.
   - `Badge`: pílula (`radii.pill`) com `$tone` (`neutral` | `primary` | `info` | `success` | `warning` | `danger`), `$variant?: 'subtle' | 'outline'`, `$mono?: boolean`, `$size?: 'sm' | 'md'` e `onRemove?: () => void` (botão interno acessível em `pt-BR`).
2. **`notice.tsx`**: `Notice` com `$tone` (`neutral` | `info` | `success` | `warning` | `danger`), `$dashed?: boolean`, `icon?: ReactNode` e `action?: ReactNode`, usando `role="alert"` por padrão em `danger` e `role="status"` nos demais (sobrescrevível via prop `role`), respeitando *Flat-At-Rest* (zero `box-shadow`).
3. **`table.tsx`**: `TableContainer` (`overflow-x: auto`), `Table` (`width: 100%`, `border-collapse: collapse`, `13px`), `Th` (`12px`, `textMuted`, `font-weight: 500`), `Td` (`$align?: 'left' | 'right' | 'center'`, `$numeric?: boolean` aplicando `font-variant-numeric: tabular-nums`), `SortableTh` (`sort?: 'ascending' | 'descending' | 'none'`, `onSort`, `:focus-visible` `2px solid theme.colors.primary`) e `PaginationBar` (`page`, `totalPages`, `totalItems`, `itemLabel`, `onPageChange`, rótulos `Anterior`/`Próxima` em `pt-BR`).
4. **`data-display.tsx`**: `EmptyState`, `LoadingState` (`role="status"`, default `'Carregando…'`), `DescriptionList` (`<dl>` com `$layout?: 'rows' | 'grid' | 'inline'`), `CodeBlock` (`<pre>`/`<code>` em `terminalBg` + `1px solid border` + `JetBrains Mono 12px`), `Avatar` (`$size?: 'sm' | 'md' | 'lg'`, `radii.full`, fallback para `UserRound` de `lucide-react`) e `ProgressBar` (`value`, `max`, `label`, `role="progressbar"`, `aria-valuenow`/`aria-valuemin`/`aria-valuemax`).

## Consequências
- Todos os primitivos permanecem puros (sem dependência de `types/api.ts`), maximizando reuso em toda a aplicação.
- Respeito consistente a `prefers-reduced-motion`, `:focus-visible` `Blueprint Cobalt`, `tabular-nums` e copy `pt-BR`.

## Alternativas
- **Tabela opinativa orientada a objeto (`DataTable<T>`)**: rejeitada por não acomodar facilmente linhas expansíveis, células com ações compostas e sub-tabelas presentes em `UsageAgentTable` e `EpicsView`.