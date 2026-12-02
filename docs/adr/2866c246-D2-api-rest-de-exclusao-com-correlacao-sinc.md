# ADR: Exclusão de clone via endpoint REST correlacionado sincronamente ao WebSocket

## Contexto
A exclusão de um clone exige que o runner verifique jobs ativos e estado git em disco antes de apagar `<root>/<repo>` e `<data_dir>/worktrees/<project_id>`. O usuário dispara a ação a partir de um modal na interface web e precisa receber imediatamente a lista de jobs ativos ou pendências git para decidir se cancela ou se confirma o modo Forçar.

## Decisão
- Criar `DELETE /api/v1/projects/{project_id}/clones/{runner_id}` com body opcional `{force: bool = False, confirm_name: str | None = None}`.
- Validar posse com `clone_service.owned_runner(session, user.id, runner_id)` retornando **403** (`PermissionDeniedError`) para qualquer outro usuário.
- Adicionar `project_id: uuid.UUID` em `ActiveJob` no `ConnectionManager` para que o backend já possa detectar jobs ativos daquele projeto na máquina (pré-checagem complementar à verificação autoritativa do runner).
- Manter no serviço de clones um registro em memória de operações pendentes `dict[uuid.UUID, tuple[uuid.UUID, asyncio.Future[CloneDeleteResult]]]` indexado por `request_id` (e validado por `runner_id`), resolvido pelo handler de `CLONE_DELETE_RESULT` em `websocket.py` e cancelado automaticamente se o runner desconectar (`on_runner_lost`) ou expirar o timeout de 60 s.
- Mapear resultados para respostas HTTP determinísticas:
  - `deleted` / `not_found`: remove `project_id` de `conn.projects` e `runners.system_info`, remove a linha de `runner_repo_stats`, notifica `CLONE_STATE` + `RUNNER_STATUS` e retorna **200** (`MachineCloneRead`).
  - `blocked_active_jobs`: **409** com `code: "clone_active_jobs"` e `active_jobs`.
  - `blocked_git_pending`: **409** com `code: "clone_git_pending"` e `git_issues`.
  - Runner desconectado durante a operação: **409** (`runner_offline`); timeout: **504** (`clone_delete_timeout`); falha de IO no runner: **502** (`clone_delete_failed`).
- Impedir exclusões concorrentes do mesmo `(project_id, runner_id)` via lock por `(runner_id, project_id)` no backend e por destino no runner.

## Consequências
- A UI trata bloqueios e confirmações em fluxo linear de mutação HTTP, sem precisar reconciliar eventos WS assíncronos de erro no modal.
- Não exige tabela de ciclo de vida de exclusões no banco de dados.
- Assume o mesmo modelo single-process do `ConnectionManager` atual (onde o socket do runner vive no mesmo processo que serve a API).

## Alternativas
- **Modelo assíncrono (HTTP 202 + tabela `clone_delete_requests` + eventos WS)**: suportaria operações de vários minutos e multi-worker sem afinidade, mas aumentaria significativamente a complexidade de schema, reconciliação de estados órfãos e tratamento de erros no modal para uma operação tipicamente rápida.