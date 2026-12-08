# ADR: Contratos de Formulários e `SegmentedControl` Aderente a Cobalt Focus

## Contexto
O repositório possui 18 `<select>` locais com estilos divergentes (`opacity: 0.6` em `GlobalSettingsForm`, sem `:focus` em `UsageFilters`), `TextArea` sempre monospace em `styles/ui.ts`, `<input type="checkbox" role="switch">` sem visual de switch em `GlobalSettingsForm.tsx`, e botões `$variant="primary"` usados como filtro/toggle em `UsageChart.tsx` (violando *The Cobalt Focus Rule*).

## Decisão
1. **Campos recuados (`form.tsx`)**: `Input` (`$mono = false`) e `TextArea` (`$mono = true`) compartilham `fieldStyles` (`background: theme.colors.bg`, `1px solid theme.colors.border`, `radii.sm`, `:focus` com `border-color: theme.colors.primary`, `:disabled { opacity: 0.5; cursor: not-allowed; }`).
2. **Select e Search (`form.tsx`)**: `Select` aceita `$size?: 'sm' | 'md'` e `$fullWidth?: boolean`, aplicando o mesmo contrato de foco e `:disabled` (`0.5`). `SearchInput` adiciona ícone de busca e limpa o valor ao pressionar `Escape` (e opcionalmente via botão limpar acessível).
3. **Agrupadores e controles booleanos (`form.tsx`)**: `Label`, `Fieldset` (`border: none`, `<legend>` em `12px` `textMuted`), `FormGrid` (`$columns?: 2 | 3`, colapsando para `1fr` em `@media (max-width: 640px)`), `CheckboxField`, `SwitchField` (usando `<input type="checkbox" role="switch">` estilizado com trilha/knob acessíveis e `:focus-visible` `Blueprint Cobalt`) e `ChoiceCard` (`$selected`, `$tone` usando borda `1px` e fundo `surface`/`surfaceRaised`, nunca preenchimento sólido de CTA).
4. **`SegmentedControl` (`segmented.tsx`)**: container `bg` + `1px solid border` + `radii.sm`; opções com `role="radio"`, `aria-checked`, roving `tabIndex` e navegação `ArrowLeft`/`ArrowRight`; opção ativa destacada com `background: theme.colors.primaryMuted`, `border-color: theme.colors.primary` e `color: theme.colors.text` (zero uso de fill sólido `Blueprint Cobalt` ou cores semânticas).

## Consequências
- 100% de compatibilidade visual para todos os consumidores atuais de `Input`, `TextArea` e `Label`.
- `SegmentedControl` resolve sistematicamente a violação de *Cobalt Focus* em filtros e alternadores de modo.
- `SwitchField` e `CheckboxField` funcionam nativamente com `userEvent.click`, `Space` e queries `getByRole('switch')` / `getByRole('checkbox')`.

## Alternativas
- **Select customizado via listbox em vez de `<select>` nativo**: rejeitada porque o `<select>` nativo garante acessibilidade completa, suporte mobile/teclado zero-código e paridade com os 18 selects existentes; casos com busca/multi-seleção usam `Popover`/`DropdownMenu` (`D5`).