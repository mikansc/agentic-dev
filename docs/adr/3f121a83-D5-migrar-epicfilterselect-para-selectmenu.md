# ADR: Migração de `EpicFilterSelect` para `SelectMenu` (`listbox`)

## Contexto
`kanban/EpicFilterSelect.tsx` implementa manualmente popover, busca com normalização de acentos, navegação por teclado e estado vazio com `role="menu"` / `role="menuitem"`, duplicando ~170 linhas já cobertas por `ui/select-menu.tsx` (usado por `BoardSelector`). Contudo, `EpicFilterSelect` possui três comportamentos relevantes: opção permanente "Todos os épicos", atributo `title` no gatilho para títulos com 100+ caracteres e exibição de um épico filtrado que saiu da lista ativa.

## Decisão
Migrar `EpicFilterSelect` para `SelectMenu` com `searchable`, assumindo `role="listbox"`, `role="option"` e `aria-selected`, e adicionar extensões mínimas e retrocompatíveis em `SelectMenu`:
- `SelectMenuOption.pinned?: boolean` para manter opções globais (como "Todos os épicos") visíveis durante a busca, disparando a mensagem de vazio (`role="status"`) quando nenhuma opção filtrável casa com o termo.
- `searchPlaceholder?: string` e `emptyMessage?: string` opcionais.
- `title={selected?.label ?? placeholder}` no `MenuTrigger` para preservar acessibilidade visual em rótulos longos truncados.

## Consequências
- Positivas: remove ~130 linhas de lógica e estilos duplicados em `EpicFilterSelect`; unifica o padrão de seletores do cabeçalho do Kanban (`BoardSelector` e `EpicFilterSelect`).
- Negativas: exige atualização das asserções de ARIA em `EpicFilterSelect.test.tsx` (`menu` → `listbox`, `menuitem` → `option`, `aria-current` → `aria-selected`, busca via `textbox`/`searchbox`).

## Alternativas
1. Usar `SelectMenu` sem extensão `pinned`: rejeitada porque esconderia "Todos os épicos" durante uma busca sem resultados.
2. Manter `EpicFilterSelect` com `DropdownMenu` + `SearchInput`: rejeitada por manter código duplicado e divergir da decisão explícita do PRD de adotar `SelectMenu`.