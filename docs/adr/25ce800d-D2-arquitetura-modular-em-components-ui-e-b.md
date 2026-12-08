# ADR: Estrutura Modular em `components/ui/` e Barrels Retrocompatíveis

## Contexto
Hoje `frontend/src/styles/ui.ts` é importado por 101 arquivos, `components/layout/Modal.tsx` por 29, `components/layout/RouteTabs.tsx` por 5 e `components/common/ConfirmDialog.tsx` por 2. A Entrega 1 precisa disponibilizar todos os 17 grupos de primitivos para desbloquear a migração paralela por domínio na Entrega 2 sem editar páginas ou componentes de domínio agora.

## Decisão
1. Implementar todos os primitivos exclusivamente com `styled-components` v6 em `frontend/src/components/ui/`, distribuídos em 12 módulos por responsabilidade (`layout.tsx`, `typography.tsx`, `button.tsx`, `form.tsx`, `segmented.tsx`, `tabs.tsx`, `dropdown.tsx`, `modal.tsx`, `badge.tsx`, `notice.tsx`, `table.tsx`, `data-display.tsx`) e reexportados em `frontend/src/components/ui/index.ts`.
2. Adotar prefixo transitório `$` para todas as props puramente de estilo (`$variant`, `$size`, `$gap`, `$tone`, `$mono`, etc.), evitando warnings de atributos inválidos no DOM.
3. Transformar os 4 caminhos legados em reexports diretos dos módulos equivalentes em `components/ui/` preservando todas as assinaturas públicas existentes (incluindo tipos como `RouteTab` e helpers como `tabElementId`).

## Consequências
- Zero quebra nos 137 pontos de importação legados do frontend.
- Módulos pequenos e isolados facilitam testes unitários dedicados e leitura por humanos e agentes na Entrega 2.
- Nenhuma dependência externa de UI (Radix, MUI, Chakra, Tailwind) entra no bundle.

## Alternativas
- **Migrar os imports legados já nesta entrega**: rejeitada pois viola o isolamento definido no PRD e geraria diff amplo em todas as pastas de domínio.
- **Duplicar implementações entre legado e `components/ui/`**: rejeitada por criar divergência de comportamento (ex.: duas pilhas separadas de `openModals` quebrariam modais aninhados).