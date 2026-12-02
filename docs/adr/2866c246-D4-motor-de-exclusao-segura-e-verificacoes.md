# ADR: Exclusão confinada e inspeção git/jobs no runner via CloneDeleter

## Contexto
A exclusão local remove diretórios potencialmente grandes (`<root>/<repo>` e `<data_dir>/worktrees/<project_id>`) na máquina do usuário sem confirmação adicional no terminal (`RF-06`). Falhas de validação de caminho causariam perda de dados fora do escopo (`RNF-02`), remoções síncronas travariam o heartbeat WebSocket (`RNF-04`) e corridas com `Cloner`, `SizeMeter` ou `Executor` corromperiam execuções ativas (`RF-03`).

## Decisão
- Introduzir `CloneDeleter` em `runner/agentic_runner/deleter.py` compartilhando o mapa de locks por caminho destino com `Cloner`.
- Registrar `project_id` nos metadados de jobs ativos em `Executor.submit()` / `describe_job()` e expor `Executor.active_jobs_for_project(project_id)` (cobrindo `JOB_DISPATCH`, `EPIC_DISPATCH` e `DISCOVER_DISPATCH`).
- Ordem estrita de execução de `CLONE_DELETE`:
  1. Adquirir o lock da pasta destino (`<root>/<repo>`).
  2. Verificar jobs ativos do projeto no `Executor`, `DiscoverWorktree.active` e clones em andamento no `Cloner`; havendo qualquer item, responder `blocked_active_jobs` (mesmo com `force=True`).
  3. Validar confinamento de caminhos (`RNF-02`):
     - `dest = root_dir / name`: `name` válido, `dest.parent.resolve() == root_dir.resolve()`, recusando symlinks cujo alvo aponte fora de `root_dir` (ou apenas desfazendo o link se for symlink dentro do `root_dir`, nunca seguindo symlinks para fora).
     - `wt_root = data_dir / "worktrees" / project_id`: `project_id` validado como segmento seguro (UUID), `wt_root.parent.resolve() == (data_dir / "worktrees").resolve()`.
  4. Se `not force`: executar inspeção git assíncrona (`RNF-03`) em `<root>/<repo>` (quando for repo git válido) e em cada subdiretório existente de `cards/`, `epics/` e `discover/`:
     - `git status --porcelain` (`dirty`) em clone e worktrees.
     - `git for-each-ref` + `git rev-list` / `git log --branches --not --remotes` para listar branches locais com commits não enviados ou sem upstream no remoto.
     - `git stash list` para contagem de stashes.
     - Se qualquer pendência for encontrada, responder `blocked_git_pending` com a lista estruturada.
  5. Cancelar qualquer medição pendente/em curso em `SizeMeter.cancel(project_id)`.
  6. Remover `wt_root` e `dest` via `asyncio.to_thread(shutil.rmtree, ...)` (`RNF-04`).
  7. Remover referências em memória em `Executor` (`_job_worktrees`, `_worktrees`, `_pruned`), executar `report_repos(always=True)` e enviar `CLONE_DELETE_RESULT`.

## Consequências
- Garantia determinística contra remoção fora do escopo, corrida com jobs/clones e travamento do heartbeat.
- Nenhuma dependência externa adicionada ao runner (`RNF-03`).
- `Executor.evict_project(project_id)` evita reutilizar instâncias `JobWorktrees` ou `DiscoverWorktree` desatualizadas caso o projeto seja clonado novamente no futuro.

## Alternativas
- **Confiar apenas na checagem de jobs ativos no backend**: insuficiente caso um job tenha acabado de chegar ou ainda esteja encerrando limpeza de worktree/processo no runner.
- **Remover worktrees com `git worktree remove --force` uma a uma**: mais frágil diante de worktrees parcialmente corrompidas e desnecessário quando o clone pai também será removido.