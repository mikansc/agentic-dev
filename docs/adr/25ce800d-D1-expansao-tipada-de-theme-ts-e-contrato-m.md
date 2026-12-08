# ADR: Expansão de Tokens em `theme.ts` e Contrato Monospace Global

## Contexto
O `theme.ts` atual expõe apenas 13 cores, 3 raios (`sm`, `md`, `lg`), `space(n)`, `font` (`body`, `mono`) e `shadow`. Como resultado, cores como `#0b0e14` (em `styles/ui.ts`), `rgba(0, 0, 0, 0.55)` e `z-index: 50` (em `Modal.tsx`), `z-index: 40` (em menus), `z-index: 60` (em `Toast.tsx`), `border-radius: 999px` e tamanhos tipográficos aparecem hardcoded por todo o `frontend/`. Além disso, `GlobalStyles.ts` ainda não aplica o *Monospace Contract* de `DESIGN.md`.

## Decisão
1. Adicionar em `frontend/src/styles/theme.ts` (preservando `as const` e `export type AppTheme = typeof theme`):
   - `colors.onPrimary: '#0d1015'` (Midnight Drafting, substituindo `#0b0e14` em `Button` primário);
   - `colors.backdrop: 'rgba(0, 0, 0, 0.55)'`;
   - `radii.pill: '999px'` e `radii.full: '50%'`;
   - `fontSize: { '2xs': '10px', xs: '11px', sm: '12px', md: '13px', base: '14px', lg: '15px', xl: '16px', '2xl': '20px' }`;
   - `zIndex: { navbar: 30, dropdown: 40, modal: 50, toast: 60 }`;
   - `transition: { fast: '150ms ease' }`;
   - `chart: { series: ['#6c8cff', '#4fb3d9', '#3fbf7f', '#e3a940', '#c084fc', '#ef5f5f'], other: '#8b95a5' }`.
2. Adicionar em `frontend/src/styles/GlobalStyles.ts` a regra de elemento `code, pre, kbd, samp { font-family: ${({ theme }) => theme.font.mono}; font-size: ${({ theme }) => theme.fontSize.sm}; }`.

## Consequências
- `styled.d.ts` passa a fornecer autocompletar e checagem estrita (`strict: true`, `noUncheckedIndexedAccess: true`) para todos os novos tokens sem alterar sua assinatura.
- Qualquer novo primitivo deixa de hardcodar raios de pílula/círculo, z-index, backdrop, transições e tamanhos de fonte.
- Como a regra em `GlobalStyles.ts` usa seletor de elemento (especificidade `0,0,1`), overrides em `Markdown.tsx` (`12.5px`), `Terminal.tsx` e `RunnerSetup.tsx` continuam prevalecendo sem regressão visual.

## Alternativas
- **CSS Custom Properties (`--color-*`) em vez de propriedades tipadas no `theme.ts`**: rejeitada porque o projeto usa Styled Components v6 com `DefaultTheme` tipado e `useTheme()` (ex.: `UsageChart.tsx` passa strings hex diretamente ao Recharts).
- **Mapear `fontSize` apenas aos 5 papéis de `DESIGN.md` (`headline`, `title`, `body`, `label`, `mono`)**: rejeitada porque a hierarquia real do workbench usa explicitamente `10px` (chaves `SPEC-7`), `11px` (badges/metadata), `13px` (tabelas/diálogos densos) e `15px` (subtítulos técnicos).