# ADR: Extensão de /runners/me para visão consolidada de disco e atividade por máquina

## Contexto
A página `/runner` hoje consome `GET /api/v1/runners/me`, que retorna apenas `{id, name}` em `RunnerRead.projects`. A `US-02` e o `RF-10` exigem visão consolidada por máquina com caminho, espaço ocupado em disco, última atividade, estado git (`dirty`, `branch`) e ação de exclusão, restrita exclusivamente ao dono da máquina (`RNF-01`).

## Decisão
- Estender `RunnerProject` em `backend/app/schemas/runner.py` (mantendo `id` e `name` intactos) com:
  - `repo_name: str | None`
  - `path: str | None`
  - `size_bytes: int | None`, `worktrees_size_bytes: int | None`, `measured_at: datetime | None`
  - `last_activity_at: datetime | None`
  - `dirty: bool | None`, `branch: str | None`, `off_default_branch: bool = False`
  - `can_delete: bool = False` (`online and protocol_version >= 11`)
- Estender `RunnerRead` com `total_size_bytes: int = 0`, `protocol_version: int | None = None` e `removed_projects: list[RunnerRemovedProject]` (`id`, `name`, `path`, `removed_externally_at`, `removal_reason`).
- Em `runner_service.read_runners()`, carregar em lote as linhas de `runner_repo_stats` e `Project` dos runners do `owner_id`, preenchendo `last_activity_at = stat.last_used_at or stat.measured_at`.
- Atualizar `RunnerRepoStat.last_used_at` no `Orchestrator` ao encerrar qualquer job de card, épico ou discover naquele `runner_id`.
- Garantir isolamento de posse: `/runners/me` já filtra `Runner.owner_id == user.id`, e novos endpoints por `runner_id` (`/runners/{runner_id}/rescan`) usam `owned_runner` retornando HTTP 403 para outros usuários.

## Consequências
- A página `/runner` carrega todos os dados consolidados em uma única query leve, sem N+1 e sem sobrecarregar o polling de 10 s.
- Alteração estritamente aditiva no contrato JSON de `/runners/me`.

## Alternativas
- **Endpoint separado `GET /runners/{runner_id}/projects`**: exigiria N requisições adicionais por máquina em `/runner` e duplicação de estado no React Query.
- **Query agregada em tempo real sobre `agent_runs` e `discover_turns`**: não identifica qual máquina rodou cada job histórico e tem custo crescente por poll.