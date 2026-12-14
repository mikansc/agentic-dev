# ADR: Aplicação integral de `no-raw-css-tokens` (incluindo `ui/` e `GlobalStyles.ts`)

## Contexto
A auditoria levantou 47 literais `px` em 14 arquivos de `components/ui/` (destaque para `padding: 6px 12px` em `button.tsx`, `padding: 8px 10px` em `form.tsx`/`dropdown.tsx`/`select-menu.tsx`/`table.tsx`, `padding-left: 34px` em `form.tsx`, `margin-bottom: -1px` em `tabs.tsx`, `font-size: 16px` em `modal.tsx`), 16 literais fora de `ui/` e `font-size: 14px` em `styles/GlobalStyles.ts`. O PRD deixou em aberto o tratamento de `GlobalStyles.ts` e dos valores internos em `ui/`.

## Decisão
- Incluir `src/styles/GlobalStyles.ts` e `src/components/ui/**` na regra `no-raw-css-tokens`, isentando somente `src/styles/theme.ts` e arquivos de teste `*.test.*`.
- Tratar `theme.space(n)` (`${n * 4}px`) como fonte única de espaçamento:
  - Múltiplos de 4px migram diretamente (`4px` → `space(1)`, `8px` → `space(2)`, `12px` → `space(3)`).
  - Meios-passos já especificados em `DESIGN.md` (`2px`, `6px`, `10px`, `-2px`) usam `theme.space(0.5)`, `theme.space(1.5)`, `theme.space(2.5)`, `theme.space(-0.5)`.
  - Valores fora da grade (`1px`, `-1px`, `5px`, `7px`, `34px`) são padronizados na migração usando `theme.space()` (`0.25`/`-0.25` onde `1px` é estrutural para sobreposição de borda como em `tabs.tsx`, e alinhamento à grade de `theme.space(1|1.5|2|8.5)` nos demais), sem abrir exceções de literais `px` na regra.
- Migrar `GlobalStyles.ts:11` (`font-size: 14px`) para `${({ theme }) => theme.fontSize.base}`.

## Consequências
- **Positivas**: Regra simples, uniforme e sem lista de exceções mágicas; 100% do CSS de espaçamento, tipografia e `z-index` deriva de `styles/theme.ts`.
- **Negativas**: Expressões como `${({ theme }) => theme.space(1.5)} ${({ theme }) => theme.space(3)}` são ligeiramente mais verbosas em shorthands de 2–4 valores (mitigável com interpolação única ``${({ theme }) => `${theme.space(1.5)} ${theme.space(3)}`}``).

## Alternativas
- **Isentar `GlobalStyles.ts` ou `1px`/`2px` na regra**: rejeitada por enfraquecer o caráter determinístico do gate e criar exceções difíceis de auditar.
- **Adicionar um mapa `theme.microSpace` em `theme.ts`**: rejeitada por duplicar a API de `theme.space()`.