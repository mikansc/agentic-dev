# ADR: Escopo de validação de `@media` e consolidação de breakpoints em `theme.ts`

## Contexto
A auditoria encontrou 17 `@media` reais em `frontend/src/` (excluindo `theme.ts`): 4 de acessibilidade (`prefers-reduced-motion: reduce`), 1 de impressão (`@media print`), 2 em `640px` (`ui/form.tsx`, `UserForm.tsx`), 6 usando `NAVBAR_COMPACT_MAX` (900px) e `NAVBAR_NARROW_MAX` (520px) de `navbarLayout.ts`, e 3 com larguras `760px` e `1100px` (`AgentCatalog.tsx`, `AllProjectsModal.tsx`). Além disso, `theme.ts` documenta no JSDoc ``@media ${down('sm')}``, mas `down()` já retorna `@media (max-width: Npx)`.

## Decisão
- Na regra `no-raw-css-tokens`, inspecionar qualquer `@media` cujo corpo de condição mencione largura (`min-width`, `max-width`, `width`) — rejeitando literais ou interpolações que não venham de `down(...)`/`up(...)`. Permitir media queries sem condição de largura (`prefers-reduced-motion`, `print`, `hover`, `pointer`).
- Unificar os breakpoints reais do produto em `frontend/src/styles/theme.ts`: `{ xs: 520, sm: 640, md: 720, lg: 900, xl: 1100 }`.
- Migrar todas as 12 `@media` de largura do baseline para `${down('xs' | 'sm' | 'md' | 'lg' | 'xl')}` (aproximando apenas os dois usos de `760px` para `down('md')` = `720px`) e manter `PROJECT_SWITCHER_WIDTH` em `navbarLayout.ts` enquanto `NAVBAR_COMPACT_MAX`/`NAVBAR_NARROW_MAX` (se ainda usados em testes) passam a referenciar `theme.breakpoints.lg` e `theme.breakpoints.xs`.
- Corrigir o JSDoc de `down()` e `up()` em `theme.ts` para ``${down('sm')}`` / ``${up('lg')}``.

## Consequências
- **Positivas**: Preserva integralmente acessibilidade (`prefers-reduced-motion`), impressão (`@media print`) e o layout responsivo da navbar e catálogo de agentes; elimina valores mágicos de breakpoint duplicados.
- **Negativas**: `theme.breakpoints` passa de 3 para 5 chaves (`xs`..`xl`), exigindo atualização do comentário em `theme.ts`.

## Alternativas
- **Manter apenas `sm`/`md`/`lg` e forçar todos os componentes neles**: quebraria o layout intermediário da navbar (`520px`) e espremeria 3 colunas de agentes até `900px`.
- **Permitir constantes arbitrárias em `@media`**: perderia a garantia de fonte única de breakpoints em `theme.ts`.