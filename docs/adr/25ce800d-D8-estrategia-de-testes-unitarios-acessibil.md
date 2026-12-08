# ADR: Estratégia de Testes Unitários e Verificação de Acessibilidade/CSS em `components/ui/`

## Contexto
`frontend/vite.config.ts` executa Vitest sobre `jsdom` com `globals: true`, `css: false` e `setupFiles: ['./src/test/setup.ts']` (`@testing-library/jest-dom/vitest`). O PRD exige cobertura de testes unitários para todos os novos primitivos, incluindo navegação por teclado (`Tabs`, `DropdownMenu`, `Modal`, `SearchInput`, `SegmentedControl`), clipboard (`CopyButton`) e `@media (prefers-reduced-motion: reduce)` (`StatusDotBadge`).

## Decisão
1. Criar um arquivo `*.test.tsx` espelhando cada módulo de `frontend/src/components/ui/`, renderizando com `<ThemeProvider theme={theme}>` (e `<MemoryRouter>` para `ButtonLink`, `SmartLink` e `RouteTabs`).
2. Cobrir interações reais com `userEvent`: roving `tabIndex` e setas em `Tabs`/`RouteTabs`/`SegmentedControl`; `ArrowDown`/`ArrowUp`, clique fora, foco restaurado e `Escape` com `stopPropagation()` dentro de `Modal` em `DropdownMenu`; `Escape` em `SearchInput`; confirmação exata e estado bloqueado em `TypedConfirmDialog`; sucesso, falha e reset em `2000ms` com fake timers em `CopyButton`.
3. Validar regras CSS geradas pelo `styled-components` — em especial `@media (prefers-reduced-motion: reduce)` em `StatusDotBadge`, largura por `$size` em `Modal`, `tabular-nums` em `Td $numeric` e `text-decoration: none` em `<Button as="a">` — inspecionando as tags `<style data-styled>` emitidas no `document.head` (ou `ServerStyleSheet`), sem adicionar novas devDependencies.
4. Manter `npm run typecheck`, `npm run build` e `npm test` (`vitest run`) como critérios obrigatórios de aceite.

## Consequências
- Cobertura completa e rápida sem alterações no toolchain (`package.json`, `vite.config.ts`).
- Garantia automatizada de que a regra `prefers-reduced-motion` e a retrocompatibilidade de `Modal.test.tsx` não regridam.

## Alternativas
- **Instalar `jest-styled-components`**: rejeitada por desnecessária com `styled-components` v6 + Vitest 5 e por evitar nova dependência.