# ADR: Navegação por Abas (`Tabs`/`RouteTabs`) e Menus Flutuantes (`Popover`/`DropdownMenu`)

## Contexto
Atualmente `RouteTabs.tsx` implementa apenas abas baseadas em URL, enquanto abas de estado local são recriadas manualmente. Já os 4 menus flutuantes existentes (`ProjectSwitcher`, `UserMenu`, `LabelsDropdown`, `EpicFilterSelect`) replicam `Wrapper`/`Menu` (`z-index: 40`, `box-shadow: theme.shadow`) e listeners `mousedown`, mas com lacunas inconsistentes: `UserMenu` não trata `Escape` nem setas, e `ProjectSwitcher`/`EpicFilterSelect` não chamam `stopPropagation()` no `Escape` (risco dentro de modais).

## Decisão
1. **`tabs.tsx`**: Compartilhar `TabList`, `tabStyles` (`border-bottom: 2px solid transparent`, `[aria-selected='true']` com `border-bottom-color: theme.colors.primary`), `TabPanel` e `tabElementId` entre `RouteTabs` (renderizando `<Link>`) e `Tabs` (renderizando `<button type="button">`). Ambos implementam roving `tabIndex` (`0` na aba ativa, `-1` nas demais) e `ArrowLeft`/`ArrowRight`/`Home`/`End`.
2. **`dropdown.tsx`**:
   - `usePopoverDismiss({ open, onClose, containerRef, triggerRef })`: registra `mousedown` em `document` fechando cliques fora de `containerRef`; oferece handler de teclado que intercepta `Escape` com `e.preventDefault(); e.stopPropagation();` fechando e devolvendo o foco a `triggerRef`, e fecha em `Tab` sem interceptar o próximo foco.
   - `Popover`: surface flutuante posicionada via `position: absolute; top: calc(100% + 6px);` (`$align?: 'start' | 'end'`, `$maxHeight?: string` default `'280px'`, `overflow-y: auto`), `z-index: theme.zIndex.dropdown`, `box-shadow: theme.shadow` (*Structural Overlay Shadow Rule*).
   - `DropdownMenu`: especialização de `Popover` com `role="menu"`, navegação circular `ArrowDown`/`ArrowUp`/`Home`/`End` sobre `[role="menuitem"]:not([disabled])`, acompanhado por `DropdownItem` (suportando `$danger` e `as={Link}`/`as="a"`) e `DropdownSeparator`.

## Consequências
- Todos os futuros menus herdam proteção contra propagação de `Escape` dentro de modais, foco inicial/restaurado e scroll seguro em listas longas.
- `RouteTabs` mantém 100% de compatibilidade com os 5 consumidores atuais.
- Menus continuam testáveis de forma determinística no `jsdom` sem mocks de geometria.

## Alternativas
- **Portal + posicionamento dinâmico (`Floating UI` ou manual)**: rejeitada para evitar nova dependência externa ou código de posicionamento frágil em `jsdom`.