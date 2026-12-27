# ADR: Workspace multi-repositório somente leitura para planejamento

## Contexto
Discover e Refinamento Técnico precisam ler todos os repositórios do projeto em cópias isoladas e somente leitura (RF-08, RNF-01), e a geração de cards precisa ler os repositórios afetados. Hoje cada turno roda numa única worktree destacada (`DiscoverWorktree`), com cwd nela, e o `WorkspaceGuard` protege um único repositório git. O Claude Code indexa sessões pelo cwd.

## Decisão
- `DISCOVER_DISPATCH` (v16) leva `repositories` com URL, branch base, rótulo e `folder` calculado pelo backend.
- O Runner monta `<home>/workspaces/<project_id>/discover/` com uma worktree destacada por repositório em `<folder>/`; o agente roda com cwd na pasta comum.
- O `WorkspaceGuard` restaura cada worktree filha e remove o que for criado na pasta comum.
- A geração de cards usa o mesmo construtor em `<home>/workspaces/<project_id>/epics/<epic_id>/`, com os repositórios afetados em `origin/<feature_branch>` e sem comando de preparo.
- Projetos de um repositório usam o mesmo layout, e a worktree legada `discover` é removida.

## Consequências
- O prompt de planejamento lista repositórios e pastas, e o agente cita caminhos com a pasta do repositório.
- Conversas existentes reiniciam a sessão uma vez, com o histórico reenviado pelo tratamento de `SessionNotFound`.
- O primeiro turno de um projeto multi-repo cria várias worktrees.
- A exclusão de clone considera turnos ativos nos workspaces.

## Alternativas
- cwd num repositório com `--add-dir`: hierarquia implícita e dependência de uma flag do Claude Code.
- Um turno por repositório: sem visão integrada.
- Layout legado para projetos de um repositório: dois caminhos de código.