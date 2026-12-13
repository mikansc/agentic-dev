# ADR: Tokens de breakpoint e normalização visual

## Contexto
As páginas ainda usam 640/720/900 literais, paddings como `12px 14px` e `10px 14px`, e fontes fixas de 13/14/15px. O `theme` já oferece `space` e `fontSize`, mas não oferece breakpoints. O shell já limita o conteúdo a 1280px.

## Decisão
Adicionar `theme.breakpoints = { sm: 640, md: 720, lg: 900 }`. Exportar `down(bp)` e `up(bp)` do módulo de tema, retornando `@media (max-width: Npx)` e `@media (min-width: Npx)`. As páginas usam `@media ${down('sm')}` e equivalentes. Paddings e fontes passam a usar `theme.space` e `theme.fontSize`; não há escala nominal completa nem remapeamento do 720.

## Consequências
Todas as media queries das páginas migradas ficam tipadas e consistentes; `AppTheme` passa a expor `breakpoints` automaticamente. Há pequenas mudanças visuais de arredondamento, aceitas e revisadas. `theme.test.ts` precisa cobrir os novos tokens e helpers.

## Alternativas
- Helpers dentro de `theme.breakpoints`: fariam o tema carregar funções e complicariam o tipo; rejeitado.
- Escala completa de breakpoints: cria valores sem uso; rejeitado.
- Remapear 720 para outro token: alteraria o comportamento responsivo; rejeitado.