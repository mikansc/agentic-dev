---
trigger: always_on
description: Diretrizes obrigatórias do Design System em frontend/ (consultar components/ui/, usar tokens de styles/theme.ts e validar com npm run lint).
---

# Design System do Frontend (`frontend/`)

Aplicam-se a todo código em `frontend/src/`.

## Fluxo obrigatório (Consultar → Compor/Estender → Validar)
1. **Consultar** `frontend/src/components/ui/index.ts` e `frontend/src/styles/theme.ts` antes de criar qualquer componente visual, bloco de layout ou `styled-component`.
2. **Compor ou estender** os primitivos de `components/ui/`:
   - Prefira compor primitivos existentes (`Stack`, `Row`, `Text`, `Panel`, etc.) diretamente nas páginas e features.
   - Se faltar uma variante ou comportamento reutilizável, estenda o primitivo em `frontend/src/components/ui/` em vez de criar um `styled-component` local fora de `ui/`.
   - É proibido criar `styled-components` redundantes ou usar valores CSS brutos fora de `components/ui/` e `styles/theme.ts`.
3. **Validar** rodando `npm run lint` em `frontend/` (gate bloqueante no CI em `.github/workflows/tests.yml`).

## Acessibilidade de seletores
- Os papéis ARIA de seleção (`radiogroup`/`radio` e `listbox`/`option`) só são escritos em `frontend/src/components/ui/`, pelos primitivos `RadioGroup`, `SegmentedControl`, `Listbox`, `SelectMenu` e `ListboxOption`.
- O owned tree de um `radiogroup` contém apenas `radio`, e o de um `listbox` contém apenas `option`: dicas e mensagens ficam fora do grupo e são associadas via `aria-describedby`; links auxiliares ficam fora do grupo.
- Seletores com foco interno usam roving `tabIndex` com setas, `Home` e `End` (pulando opções desabilitadas); listboxes em padrão combobox mantêm o foco no campo e expõem o ativo via `aria-activedescendant`.
- Usar `role="radiogroup"`, `role="listbox"`, `role="radio"` ou `role="option"` escrito à mão fora de `components/ui/` é bloqueado pelo lint.
- `aria-label`/`aria-labelledby` em `div`, `span`, `Row`, `Stack`, `InsetCard` ou `Panel as="div"`/`as="span"` (papel implícito `generic`, onde o nome acessível é proibido pela WAI-ARIA) exige um `role` semântico (ex.: `role="group"`) ou um `as` semântico (ex.: `as="section"`); sem isso o lint bloqueia.

## Falhas de API anunciadas
- `<ErrorText>` que exibe `errorMessage(...)` (falha de query/mutation) DEVE ter `role="alert"` (ou `role="status"`/`aria-live` diferente de `off`), pois `ErrorText` é um `<p>` sem papel implícito e a falha não seria anunciada a leitores de tela. Dentro de um `Notice` ou de um ancestral que já anuncia, o papel não é exigido; sem isso o lint bloqueia.

## Módulos públicos de `frontend/src/components/ui/index.ts`
O barrel público expõe os 19 módulos abaixo:
- Layout e listas: `layout`, `list`
- Tipografia e conteúdo: `typography`, `markdown`, `data-display`
- Ações e navegação: `button`, `segmented`, `tabs`, `dropdown`, `select-menu`, `listbox`
- Formulários: `form`, `radio-group`
- Sobreposições e feedback: `modal`, `notice`, `toast`, `tooltip`, `badge`
- Dados tabulares: `table`

## Tokens de `frontend/src/styles/theme.ts`
Sempre consuma o tema via `theme` (ou props de `styled-components` tipadas com `AppTheme`) em vez de literais CSS:
- `theme.colors` (incluindo `cardType`)
- `theme.space(n)` (múltiplos de `4px`)
- `theme.fontSize`, `theme.font`
- `theme.radii`, `theme.shadow`, `theme.transition`, `theme.zIndex`, `theme.chart`
- `theme.touchTarget` (`44px`): altura mínima de alvos de toque; use-o via a prop `$touchTarget` do `Select`, que o aplica em `down('sm')`.
- `theme.breakpoints` (`xs: 520`, `sm: 640`, `md: 720`, `lg: 900`, `xl: 1100`) e os helpers `down(breakpoint)` / `up(breakpoint)` para `@media`.

## Gates determinísticos do ESLint (`frontend/eslint.config.js`)
As 12 regras abaixo rodam em `npm run lint` com baseline zero:
1. `design-system/no-ui-name-collision`: proíbe declarar fora de `components/ui/` componentes com o mesmo nome dos primitivos de `ui/`.
2. `design-system/no-disallowed-css-effects`: bloqueia efeitos CSS não permitidos fora de `components/ui/`.
3. `design-system/no-redundant-styled`: proíbe `styled-components` redundantes fora de `components/ui/` (e arquivos de teste).
4. `design-system/no-static-inline-style`: proíbe objetos `style={{ ... }}` estáticos em JSX.
5. `design-system/no-raw-css-tokens`: proíbe valores CSS brutos (cores, `px` literais, `@media` com largura literal) fora de `styles/theme.ts` e testes.
6. `no-restricted-imports`: bloqueia imports legados (`styles/ui`, `components/layout/RouteTabs`, `components/layout/Modal`, `components/common/ConfirmDialog`).
7. `react-hooks/rules-of-hooks`: bloqueia hooks chamados condicionalmente ou fora de componentes/hooks nomeados.
8. `react-hooks/exhaustive-deps`: exige que `useEffect` e demais hooks de dependências listem todos os valores reativos lidos.
9. `design-system/no-raw-aria-selection-role`: proíbe escrever à mão `role="radiogroup"`, `role="listbox"`, `role="radio"` ou `role="option"` fora de `components/ui/` (e de arquivos de teste).
10. `hooks/no-identity-dep-reset`: bloqueia efeitos que resetam estado local dependendo de objeto/array/referência instável (ver [frontend-hooks.md](./frontend-hooks.md)).
11. `hooks/no-router-setter-in-timer-effect`: bloqueia efeitos com `setTimeout`/`setInterval` que dependem de setters instáveis de `useSearchParams`/`useNavigate` (ver [frontend-hooks.md](./frontend-hooks.md)).
12. `design-system/no-aria-label-on-generic`: proíbe `aria-label`/`aria-labelledby` em `div`, `span`, `Row`, `Stack`, `InsetCard` e `Panel as="div"`/`as="span"` sem `role` semântico (diferente de `generic`/`presentation`/`none`) nem `as` semântico, fora de `components/ui/` e de arquivos de teste.
13. `design-system/no-unannounced-api-error`: exige `role="alert"` (ou `role="status"`/`aria-live` diferente de `off`) em `<ErrorText>` que exibe `errorMessage(...)`, salvo dentro de `Notice` ou de ancestral que já anuncia; vale em `components/ui/` e é desligado em arquivos de teste.
