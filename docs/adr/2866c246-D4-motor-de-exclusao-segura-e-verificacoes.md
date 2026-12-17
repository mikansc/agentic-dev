# ADR: Exclusão confinada e inspeção git/jobs no runner via CloneDeleter

## Contexto
A exclusão local remove diretórios potencialmente grandes (`<root>/<repo>` e `<data_dir>/worktrees/<project_id>`) na máquina do usuário sem confirmação adicional no terminal (`RF-06`). Falhas de validação de caminho causariam perda de dados fora do escopo (`RNF-02`), remoções síncronas travariam o heartbeat WebSocket (`RNF-04`) e corridas com `Cloner`, `SizeMeter` ou `Executor` corromperiam execuções ativas (`RF-03`).

## Decisão
- Introduzir `CloneDeleter` em `runner/agentic_runner/deleter.py` compartilhando o mapa de locks por caminho destino com `Cloner`.
- Registrar `project_id` nos metadados de jobs ativos em `Executor.submit()` / `describe_job()` e expor `Executor.active_jobs_of(project_id)` (cobrindo `JOB_DISPATCH`, `EPIC_DISPATCH` e `DISCOVER_DISPATCH`).
- Indexar jobs e clones em andamento também pelo caminho de destino: `Executor.submit()` grava `_clone_of[job_id] = <root>/<repo>` calculado do `repo_url` e `Cloner.submit()` grava o destino em `_dest_of[request_id]`. `active_jobs_at(clone)`, `discover_turn_at(clone)` e `Cloner.is_active_at(dest)` expõem a consulta por caminho (issue #177).
- `_resolve_clone()` devolve o caminho esperado `<root>/<repo>` mesmo quando a pasta ainda não existe, para que as checagens por destino vejam um job que vai usá-la; ausência de pasta não é erro e termina em `not_found` quando nada foi removido.
- Ordem estrita de execução de `CLONE_DELETE`:
  1. Adquirir o lock da pasta destino (`<root>/<repo>`).
  2. Verificar jobs ativos do projeto **e** de qualquer projeto no mesmo caminho de destino (`Executor.active_jobs_of` + `active_jobs_at`), turnos de Discover (`discover_turn_active` + `discover_turn_at`) e clones em andamento (`Cloner.is_active` + `is_active_at`); havendo qualquer item, responder `blocked_active_jobs` (mesmo com `force=True`). `<root>/<repo>` não é único por projeto, então o bloqueio não pode depender só do `project_id` da mensagem.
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
- Dois projetos que compartilham `<root>/<repo>` recebem um falso positivo intencional: a exclusão de um fica bloqueada enquanto o outro tiver job, turno de discover ou clone em andamento no mesmo caminho. A alternativa (apagar o clone em uso pelo outro projeto) viola a invariante "job ativo bloqueia mesmo com `force`".
- O contrato de `CLONE_DELETE` mantém `project_id` e `repo_url` vindos juntos do backend autenticado: o `repo_url` resolve o caminho e tem o `origin` conferido, o `project_id` resolve as worktrees e lista os jobs do projeto. Mudanças no backend/protocolo ficam fora do escopo desta decisão.

## Alternativas
- **Confiar apenas na checagem de jobs ativos no backend**: insuficiente caso um job tenha acabado de chegar ou ainda esteja encerrando limpeza de worktree/processo no runner.
- **Remover worktrees com `git worktree remove --force` uma a uma**: mais frágil diante de worktrees parcialmente corrompidas e desnecessário quando o clone pai também será removido.