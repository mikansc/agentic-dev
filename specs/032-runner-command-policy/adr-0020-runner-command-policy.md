# ADR-0020: Política de comandos shell por modo de agente no runner

**Status**: Proposto | **Data**: 2026-11-03 | **Relacionado**: [ADR-0001](../002-agent-catalog/adr-0001-agent-catalog-readonly-runs.md) (execuções somente leitura), [ADR-0002](../003-write-agent-permissions/adr-0002-write-agent-permissions.md) (permissões de agentes com escrita), [ADR-0018](../028-runner-worktree-jobs/adr-0018-runner-job-worktrees.md) (worktrees dos jobs)

## Contexto

O runner executa `claude -p`, que não tem ninguém para aprovar um comando. Agentes com escrita já recebem `--allowedTools Bash` e rodam sem as configurações de usuário (ADR-0002). Agentes sem escrita (planejamento, review, Discover, geração de cards) não recebiam nenhuma regra de Bash e carregam as configurações de usuário. Nelas, o hook do rtk reescreve `git …` em `rtk git …`, e o Claude Code passa a negar o comando. O mesmo acontecia com `gh pr view` e outros comandos de leitura: o agente ficava sem ver o PR, o diff ou o histórico.

O `WorkspaceGuard` desfaz só o que muda dentro da worktree. Liberar Bash inteiro para agentes sem escrita permitiria efeitos fora dela (push, PRs, publicação, chamadas à API do GitHub, arquivos fora do repositório).

## Decisão

1. **Lista de leitura para agentes sem escrita.** Discover e geração de cards usam a mesma política. `--allowedTools` recebe regras `Bash(<prefixo>:*)` de leitura: `git status/diff/log/show/…`, `gh pr view/diff/list/checks/status`, `gh issue view/list`, `gh repo view`, `gh run list/view`, `gh release list/view`, `gh search`, `gh status`, `gh auth status` e utilitários (`ls`, `cat`, `grep`, `rg`, `jq`, …). Cada prefixo vale também com `rtk ` na frente. Entram ainda os comandos próprios do rtk (`rtk gain/discover/ls/grep/find/read/tree`). `find`, `sed`, `awk` e `rtk proxy` ficam de fora, porque executam ou alteram qualquer coisa.
2. **Negação explícita dos efeitos externos.** `--disallowedTools` recebe `git push`, os subcomandos do `gh` que criam, editam, mergeiam ou apagam (pr, issue, repo, release, label, secret, variable, workflow, run), `gh api` e os comandos de publicação (`npm/pnpm/yarn/cargo/uv/poetry publish`, `twine upload`, `gem push`), com e sem `rtk`. A negação vence uma regra de usuário que libere esses comandos. Nenhum prefixo de leitura é sombreado por uma negação.
3. **Agentes com escrita sem mudança.** Continuam com `Bash` liberado e `--setting-sources project,local` (ADR-0002).
4. **Arquivo de permissões opcional.** `--permissions-file`, `AGENTIC_RUNNER_PERMISSIONS` ou `<data-dir>/permissions.toml` (quando existe) aceitam `[read_only] allow/deny` e `[write] deny`. Os prefixos só **somam** às listas padrão, com `rtk` aplicado. Um arquivo inválido, ou um `allow` que uma negação bloquearia, impede o runner de iniciar (código 2).
5. **Diagnóstico.** Quando um agente sem escrita é negado num comando da lista do item 2, em qualquer segmento da linha de shell, o aviso `permission_denied` termina com "(exige agente com escrita)". Não há código de aviso novo nem mudança de protocolo.

## Consequências

- Agentes sem escrita leem o GitHub e o repositório, com ou sem o hook do rtk, sem liberação manual.
- A política depende da semântica de permissões do Claude Code: casamento por prefixo, precedência do deny, checagem de cada segmento de pipelines e checagem do comando já reescrito pelo hook. Por isso as regras cobrem as duas formas, com e sem `rtk`. Se uma dessas premissas mudar, parte dos comandos volta a ser negada, e o aviso mostra quais.
- Um comando de leitura que falte na lista aparece como `permission_denied`. O operador o libera pelo arquivo de permissões, sem mudar código.
- Não há sandbox de sistema operacional. O confinamento à worktree vem do `cwd`, do guard e da lista de leitura. Agentes com escrita continuam podendo agir fora da worktree, risco já aceito na ADR-0002.
- Nenhuma mudança no backend, no frontend, no protocolo ou no banco. O rollback é reverter o runner.
