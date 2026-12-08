# ADR: Isolamento de Worktrees e Contratos Inter-Fatias na Onda B

## Contexto
A auditoria de imports entre pastas de domínio em `frontend/src/components/` revelou cinco dependências cruzadas entre as fatias verticais planejadas para execução paralela:
1. `LogViewer.tsx` e `MoveCardDialog.tsx` (B2) importam `Notice` de `components/discover/DiscoverNotices.tsx` (B3).
2. `CardChain.tsx` e `AgentRunList.tsx` (B2) importam `CanWriteBadge` de `components/agents/AgentCatalog.tsx` (B4).
3. `EpicReport.tsx` (B3) importa `StatusBadge`, `RUN_STATUS_LABELS` e `WARNING_TEXT` de `components/kanban/StatusBadge.tsx` e `components/runs/AgentRunList.tsx` (B2).
4. `IdeaSideCard.tsx` (B3) importa `formatDate` de `components/tokens/TokenList.tsx` (B5).
5. `IssuesSourceScreen.tsx` (B3) importa `GitHubReauthorize` de `components/common/GitHubReauthorize.tsx` (B1).
Além disso, `pages/SettingsPage.tsx` apareceu citado nas descrições de B1 e B5, mas tem apenas 12 linhas de despacho puro para `ProjectSettingsForm` e `ProjectUsagePanel`.

## Decisão
Congelar `components/ui/*`, `styles/theme.ts` e `pages/SettingsPage.tsx` durante toda a Onda B e exigir preservação de assinatura nos cinco pontos de fronteira listados acima. Em particular, B3 substitui a implementação local de `Notice` em `DiscoverNotices.tsx` por uma ponte fina para `components/ui/notice.tsx` mantendo o export `Notice` vivo até o merge de B2, quando C1 remove o export transitório.

## Consequências
- Todas as 5 fatias (B1–B5) compilam (`tsc --noEmit`), testam (`vitest run`) e buildam isoladamente em worktrees paralelas.
- Zero conflitos de merge entre cards da Onda B.
- Pequena tarefa de limpeza (remoção do export transitório em `DiscoverNotices.tsx`) concentrada na Fatia C1.

## Alternativas
- **Execução sequencial (B2 → B3):** eliminaria o re-export transitório, mas reduziria o paralelismo da entrega.
- **Extrair helpers compartilhados (`formatDate`, `CanWriteBadge`) para `utils/`/`components/ui/` antes da Onda B:** criaria uma onda extra fora do escopo do PRD.