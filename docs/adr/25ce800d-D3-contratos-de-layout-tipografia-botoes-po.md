# ADR: Contratos de Layout, Tipografia, Botões, Links e Clipboard

## Contexto
Hoje `Button` em `styles/ui.ts` não define `color` nem `text-decoration` na base, fazendo `<Button as="a">` (usado em `GitHubReauthorize.tsx`) herdar `color: primary` e sublinhado de `GlobalStyles`. Além disso, a lógica de link com fallback fora de `Router` está duplicada em `Toast.tsx` e `CardRefs.tsx`, e a lógica de cópia com feedback `2000ms` está duplicada em `CopyMarkdownButton.tsx`, `RunnerSetup.tsx` e `TokenRevealDialog.tsx`.

## Decisão
1. **Layout (`layout.tsx`)**: `Stack` (`$gap`, `$align`, `$maxWidth`), `Row` (`$gap = 2`, `$justify = 'flex-start'`, `$align = 'center'`, `$wrap = true`), `Panel` (`$gap` opcional ligando flex-column), `PageHeader` (`h1` travado em `theme.fontSize['2xl']` = `20px`, `font-weight: 700`) e `SectionHeader` (`level?: 2 | 3` renderizando `h2` `16px` ou `h3` `15px`, com `$bordered`).
2. **Tipografia (`typography.tsx`)**: `Text` (`$size?: 'xs' | 'sm' | 'md'`, `$tone?: 'default' | 'muted' | 'primary' | 'info' | 'success' | 'warning' | 'danger'`, `$mono`, `$clamp`), `Muted` como especialização retrocompatível de `Text` com default `$size="sm"` (`12px`) e `$tone="muted"`, `InlineCode` (`surfaceRaised`, `radii.sm`, `theme.font.mono`) e `ErrorText` (`13px`, `danger`, `margin: 0`).
3. **Botões e Links (`button.tsx`)**: Extrair `buttonStyles` (`$variant?: 'primary' | 'ghost' | 'danger'`, `$size?: 'sm' | 'md' | 'icon'`) com `color: theme.colors.text; text-decoration: none;` na base e `color: theme.colors.onPrimary` em `primary`, compartilhado por `Button` (`styled.button`) e `ButtonLink` (`styled(Link)`). `SmartLink` usa `useInRouterContext()`: renderiza `<a target="_blank" rel="noopener noreferrer">` para URLs externas (ou `external={true}`), `<Link to>` para rotas internas dentro de um Router e `<a href>` como fallback fora de Router.
4. **Clipboard (`button.tsx`)**: `CopyButton` recebe `value`, `label`, `copiedLabel`, `ariaLabel`, `size`, `variant`; usa `try/catch` em `navigator.clipboard?.writeText`, limpa o timer de `2000ms` no unmount e anuncia o estado (`Copiado!` ou mensagem de erro manual em `pt-BR`) em região `role="status"`. `CopyableCode` exibe o valor em bloco/linha monospace com `CopyButton` integrado.

## Consequências
- Botões polimórficos `as="a"` e `ButtonLink` ficam visualmente idênticos a `<Button>`.
- Testes de componentes isolados sem `MemoryRouter` funcionam sem crash ao usar `SmartLink`.
- Cópia para clipboard tem tratamento uniforme de erro quando `navigator.clipboard` falha ou está ausente.

## Alternativas
- **Criar `CopyButton` lançando exceção ou silenciando erro de clipboard**: rejeitada pois usuários em contextos HTTP não-seguros ficariam sem feedback e sem instrução de cópia manual.
- **Unificar `Button` e `ButtonLink` num único componente condicional**: rejeitada para preservar tipagem estrita das props nativas de `<button>` vs `LinkProps` do `react-router` e manter `Button` diretamente componível com `styled(Button)` nos consumidores existentes.