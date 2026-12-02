# ADR: Monitoramento sob demanda sem polling e medição de disco com worktrees

## Contexto
Hoje `RunnerClient._watch_repos` executa `repos.scan()` a cada 60 segundos em background, `RUNNER_RESCAN` só devolve `RUNNER_REPOS` sem atualizar `REPO_STATS` (`size_bytes`, `dirty`, `branch`), e `SizeMeter` mede apenas `<root>/<repo>`, ignorando `<data_dir>/worktrees/<project_id>` (que frequentemente concentra a maior parte do consumo de disco em clones parciais).

## Decisão
- Remover o loop periódico `_watch_repos` de `RunnerClient._session()`, mantendo a varredura apenas na conexão (`RUNNER_REGISTER`), em `RUNNER_RESCAN`, após clone/exclusão e no pré-job.
- Estender `RUNNER_RESCAN` (v11) para aceitar uma lista opcional `projects: list[{project_id, repo_url}]`:
  - O runner executa `repos.scan(root_dir)` e envia `RUNNER_REPOS` (com `harnesses`).
  - Para cada projeto listado (ou conhecido no rescan): se `<root>/<repo>` existe e tem `origin` correspondente, solicita medição em `SizeMeter`; se estiver ausente ou inválido, emite `CLONE_MISSING`.
- Estender `SizeMeter` para somar `directory_size(<root>/<repo>)` e, se existir, `directory_size(<data_dir>/worktrees/<project_id>)` em `asyncio.to_thread`, enviando `size_bytes` (total) e `worktrees_size_bytes` em `REPO_STATS`, mantendo coalescência por `project_id` e adicionando `cancel(project_id)`.
- No backend, expor `POST /api/v1/runners/{runner_id}/rescan` (usando `owned_runner` → 403) e atualizar `POST /api/v1/projects/{project_id}/clones/{runner_id}/rescan` para enviar o alvo `{project_id, repo_url}` no `RUNNER_RESCAN`.
- Na UI, disparar rescan sob demanda ao abrir `ProjectMachines` (para máquinas online do usuário) e `RunnerPage` (para máquinas online do usuário), além do botão explícito *Verificar agora* disponível também para projetos já clonados.

## Consequências
- Elimina I/O contínuo em background no runner quando o usuário não está inspecionando ou executando jobs.
- `size_bytes` reflete o espaço real que será recuperado ao excluir o clone e suas worktrees.
- Abertura de telas aciona um rescan assíncrono não bloqueante que atualiza tamanho, `dirty`, `branch` e presença via `CLONE_STATE` / `RUNNER_STATUS`.

## Alternativas
- **Manter `_watch_repos` a cada 60 s**: contradiz a decisão explícita do PRD de monitoramento apenas sob demanda.
- **Adicionar `watchdog`/FSEvents/inotify**: viola `RNF-03` e adiciona dependências nativas multiplataforma.