# ADR: Concentração de Ajustes Compartilhados Pós-Onda-B na Fatia C1

## Contexto
A leitura da Entrega 1 mostrou que `components/ui/dropdown.tsx` (linha 75) ainda aplica `outline: none` em `DropdownItem:focus-visible`, suprimindo o contorno `Blueprint Cobalt` de `GlobalStyles.ts` exigido pelo PRD em `ProjectSwitcher` (B1) e `EpicFilterSelect` (B2). Além disso, o export transitório `Notice` em `DiscoverNotices.tsx` (D1) só pode ser removido depois que B2 e B3 estiverem ambos mergeados.

## Decisão
Atribuir à Fatia C1 (que roda após o merge completo de B1–B5) a propriedade exclusiva pela remoção de `outline: none` em `components/ui/dropdown.tsx`, pela remoção final do export `Notice` em `DiscoverNotices.tsx`, pela auditoria de hardcodes/duplicações, pela sincronização do Impeccable (`DESIGN.md` / `.impeccable/design.json` / `impeccable doctor`) e por `graphify update .`.

## Consequências
- Preserva isolamento absoluto entre B1–B5 durante toda a execução paralela.
- A correção de `:focus-visible` beneficia automaticamente todos os menus flutuantes da aplicação em uma única mudança.
- A auditoria final garante que nenhum resíduo ou desvio sobreviva ao merge das 5 fatias.

## Alternativas
- **Criar um card pré-Onda-B (B0) para mexer em `components/ui/`:** adicionaria um degrau sequencial bloqueando todas as 5 fatias antes do início, sem necessidade real já que nenhum código em B1–B5 depende em tempo de compilação dessa regra CSS.