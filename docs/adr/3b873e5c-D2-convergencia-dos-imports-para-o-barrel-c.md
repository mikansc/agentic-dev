# ADR: Barrel Canônico `components/ui` com Compatibilidade Legada Preservada

## Contexto
A Entrega 1 criou `frontend/src/components/ui/index.ts` e transformou `styles/ui.ts`, `components/layout/Modal.tsx`, `components/layout/RouteTabs.tsx` e `components/common/ConfirmDialog.tsx` em re-exports finos cobertos por testes dedicados (`components/ui/index.test.ts`, `modal.test.tsx`, `tabs.test.tsx`). Hoje, ~100 arquivos de páginas e domínios ainda importam pelos caminhos legados.

## Decisão
Migrar todos os imports dos arquivos tocados em B1–B5 para o barrel canônico `components/ui`, preservando os quatro módulos de re-export legados intactos nesta entrega.

## Consequências
- Código de produção e futuros componentes convergem para um único ponto de entrada (`components/ui`), alinhado a `DESIGN.md` e `.impeccable/design.json`.
- Os testes da Entrega 1 continuam verdes sem retrabalho e sem acoplamento entre worktrees.
- Os wrappers legados ficam livres para remoção limpa em um PR futuro de limpeza, se desejado.

## Alternativas
- **Remover os 4 wrappers em C1:** exigiria reescrever os testes de contrato da Entrega 1 e revisar todos os arquivos de teste/mocks que eventualmente os importem.