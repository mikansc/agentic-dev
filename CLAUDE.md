When opening a PR, commit any pending changes under `graphify-out/` (`graph.json`, `manifest.json`) in their own commit. Default message: "chore: update graphify". The git hooks already regenerate these files: do not run graphify and do not read its skill or anything else under `~/.claude`. If `graphify-out/` has no changes, skip the commit.

## Repository Instructions & Guidelines
Consulte e siga todas as diretrizes definidas em [AGENTS.md](./AGENTS.md):
- Uso obrigatório do `graphify` para consultas de arquitetura e contexto do código.
- Uso obrigatório do `rtk` para otimização e execução de comandos de terminal.
