# ADR: Critério de Exceções Locais e Normalização Obrigatória de Tokens

## Contexto
Embora a meta seja eliminar `styled.*` redundantes em `frontend/src/components/`, parte dos arquivos implementa chrome estrutural único (`AppShell`, `Navbar`, `Sidebar`), superfícies de visualização especializada (`Markdown`, `Terminal`, `DecisionDiff.Line`, `ChatBubbleSurface`) ou acoplamento direto a tokens/tipos de domínio (`CardTypeChip`, `Board.Columns`, `Column.Wrapper`). Vários desses arquivos ainda usam valores fixos (`z-index: 60`, `z-index: 30`, `transition: 0.15s`, `font-size: 13px`, `@media (max-width: 640px)`).

## Decisão
Permitir definições `styled.*` locais apenas quando o componente se enquadra em um de três critérios:
1. Chrome único de layout/navegação (`AppShell`, `Navbar`, `Sidebar.Aside`/`Item`).
2. Superfície especializada de visualização ou drag-and-drop (`CardBox`, `Column.Wrapper`, `Board.Columns`, `Markdown.Root`, `ThinkingIndicator`, `DecisionDiff.Line`, `ChatBubbleSurface`, `Toast.Container`, `Terminal`, `PhaseCardRow.CardRow`, `UsageCards.Grid`).
3. Regra responsiva ou token estritamente de domínio (`CardTypeChip`, `AgentCatalog.List`, `AllProjectsModal.ProjectTable`, `Card.SelectCheck`).

Todo `styled.*` mantido local DEVE consumir tokens de `theme` (`theme.zIndex.*`, `theme.transition.fast`, `theme.fontSize.*`, `theme.space(...)`, `theme.radii.*`, `theme.colors.*`, `down(...)`) sempre que existir token equivalente.

## Consequências
- Positivas: impede o Design System de absorver abstrações de uso único acopladas ao domínio; elimina literais hardcoded que quebrariam futuras evoluções de tema.
- Negativas: permanece um conjunto pequeno e explícito de `styled.*` fora de `ui/`, que precisa ser respeitado em revisões de código.

## Alternativas
1. Zero `styled.*` fora de `ui/`: rejeitada por criar abstrações artificiais em `ui/` para componentes únicos como `Navbar` e `Markdown`.
2. Não tocar nos componentes locais: rejeitada por descumprir `RF-07` e manter `z-index`/`px` hardcoded.