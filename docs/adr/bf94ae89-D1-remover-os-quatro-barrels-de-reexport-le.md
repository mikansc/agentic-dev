# ADR: Remoção definitiva dos reexports legados de primitivos de UI

## Contexto
Após a criação do barrel canônico `frontend/src/components/ui/`, quatro arquivos de compatibilidade (`styles/ui.ts`, `components/layout/Modal.tsx`, `components/layout/RouteTabs.tsx` e `components/common/ConfirmDialog.tsx`) foram mantidos temporariamente com testes de identidade dedicados para permitir migração incremental. No estado atual do repositório, apenas 3 arquivos de produção (`LogViewer.tsx`, `MoveCardDialog.tsx` e `PipelineSettings.tsx`) ainda importam desses caminhos legados.

## Decisão
Migrar os 3 importadores remanescentes para `../ui` e remover integralmente os quatro arquivos de reexport legados, bem como `frontend/src/styles/ui.test.ts`, consolidando `frontend/src/components/ui/` como ponto único de entrada para primitivos do Design System.

## Consequências
- Elimina múltiplos caminhos de importação para o mesmo símbolo (`Modal`, `ConfirmDialog`, `RouteTabs`, `TabPanel`, `tabElementId` e primitivos de estilo).
- Mantém `components/layout/` estritamente focado no shell da aplicação e `styles/` estritamente focado em tema e estilos globais.
- Branches abertas em paralelo que ainda importem de `styles/ui`, `layout/Modal`, `layout/RouteTabs` ou `common/ConfirmDialog` sofrerão erro explícito de compilação (`tsc`), o que detecta regressões imediatamente.

## Alternativas
- **Manter shims com `@deprecated` até a issue #220 (ESLint)**: evitaria quebra em branches paralelas, mas manteria código morto e testes de paridade redundantes sem prazo de remoção.