# ADR: Persistência de remoção externa e recuperação pré-job para o fluxo waiting_clone

## Contexto
Quando o usuário apaga ou corrompe `<root>/<repo>` manualmente no disco, a plataforma precisa (1) atualizar o estado da máquina para não clonado e mostrar aviso claro na UI (`RF-08`), e (2) garantir que qualquer ação futura que exija código volte a consultar o usuário com o modal de confirmação de clone da Entrega 2 (`RF-09`), mesmo se a detecção acontecer apenas no momento pré-job (`RF-07`).

## Decisão
- **Schema (migração `0033_clone_lifecycle_stats.py`)**: adicionar colunas nullable em `runner_repo_stats`:
  - `removed_externally_at: DateTime(timezone=True)`
  - `removal_reason: String(40)` (`"missing"`, `"invalid_git"`, `"origin_mismatch"`)
  - `worktrees_size_bytes: BigInteger`
  - `last_used_at: DateTime(timezone=True)`
- **Atualização de estado em remoção externa**:
  - Ao receber `CLONE_MISSING` ou detectar `project_id` removido em `RUNNER_REPOS` fora de uma exclusão manual iniciada pela UI: remover `project_id` de `conn.projects` e `runners.system_info`, atualizar `runner_repo_stats` com `removed_externally_at = utcnow()`, `removal_reason`, e definir `size_bytes`, `worktrees_size_bytes`, `dirty` e `branch` como `None`. `None` significa "não há medição válida" e evita exibir `0 B em disco` e `HEAD desanexado`; `measured_at` e `clone_path` são mantidos por descreverem o que existia (issue #256).
  - Emitir `CLONE_STATE` (expondo `removed_externally_at` e `removal_reason` em `MachineCloneRead`) e `RUNNER_STATUS`.
  - Ao concluir um novo clone (ou reconhecer o clone via rescan), limpar `removed_externally_at = None` e `removal_reason = None`.
  - Ao concluir uma exclusão manual (`CLONE_DELETE`), remover a linha de `runner_repo_stats` para que nenhum aviso de remoção externa seja exibido.
- **Fluxo pré-job (`Executor` + `Orchestrator`)**:
  - Em `Executor.resolve_clone(job)`, distinguir `RepositoryError` de pasta ausente/inválida (`missing`, `invalid_git`, `origin_mismatch`), disparar `CLONE_MISSING` + `report_repos(always=True)` e finalizar o job com `error_code = "clone_missing"`.
  - Em `Orchestrator` (`handle_job_finished`, `handle_epic_finished`, `handle_discover_finished`), quando `error_code == "clone_missing"`: fechar o `job_id` sem marcar falha definitiva, remover o projeto de `conn.projects` (caso `RUNNER_REPOS` ainda não tenha sido processado) e reencaminhar o card/épico/turno pelo caminho existente de `waiting_clone` + `clone_service.open_for_dispatch` + `notify_request` (ou `queued` caso nenhuma máquina compatível esteja online).

## Consequências
- O aviso de remoção externa sobrevive a reloads de página e fica visível tanto nas propriedades do projeto quanto na visão da máquina.
- Reaproveita integralmente `CloneRequest`, `waiting_clone` e `CloneConfirmationModal` da Entrega 2.
- Evita loop infinito de dispatch porque `conn.projects` é atualizado antes do reencaminhamento.

## Alternativas
- **Falhar o job e pedir retry manual**: pior experiência do usuário e não atende plenamente o critério de aceite da `US-04` ao disparar um job com a pasta apagada.
- **Avisar apenas via toast efêmero de WebSocket**: o usuário perderia o aviso se a aba não estivesse aberta no momento da verificação.