# ADR: Protocolo WebSocket v11 para exclusão de clones e monitoramento sob demanda

## Contexto
O protocolo atual entre Control Plane e Local Runner está na versão 10 (`RUNNER_PROTOCOL_VERSION = 10`, `MIN_RUNNER_PROTOCOL_VERSION = 9`). A Entrega 3 precisa solicitar exclusão de clones (com suporte a `force`), receber bloqueios estruturados (jobs ativos ou pendências git), disparar verificação sob demanda com atualização de estatísticas e sinalizar remoção ou corrupção externa de diretórios.

## Decisão
- Elevar `RUNNER_PROTOCOL_VERSION` / `PROTOCOL_VERSION` para **11**, preservando `MIN_RUNNER_PROTOCOL_VERSION = 9`.
- **Cloud → Runner**:
  - `CLONE_DELETE`: `{type, request_id: UUID, project_id: UUID, repo_url: str, force: bool}`.
  - `RUNNER_RESCAN`: mantém compatibilidade sem campos obrigatórios e aceita campo opcional `projects: list[{project_id: UUID, repo_url: str}]` para direcionar a verificação e a medição sob demanda de `REPO_STATS`.
- **Runner → Cloud**:
  - `CLONE_DELETE_RESULT`: `{type, request_id: UUID, project_id: UUID, status: "deleted" | "blocked_active_jobs" | "blocked_git_pending" | "not_found" | "failed", active_jobs: list[{job_id, kind, label}], git_issues: list[{path, scope: "clone" | "worktree", dirty: bool, unpushed_branches: list[str], stash_count: int}], message: str | None}`.
  - `CLONE_MISSING`: `{type, project_id: UUID, repo_url: str, reason: "missing" | "invalid_git" | "origin_mismatch", path: str | None}`.
  - Adicionar `"clone_missing"` aos `error_code` aceitos em `JobFinished` e incluir `error_code: Literal["clone_missing"] | None = None` em `EpicFinished` e `DiscoverFinished`.
- **Cloud → Browser**: reutilizar `CLONE_STATE` (com campos adicionais em `MachineCloneRead`) e `RUNNER_STATUS`.
- Runners conectados com `protocol_version < 11` têm `can_delete = False` e recebem erro HTTP 409 (`runner_outdated`) caso o endpoint de exclusão seja acionado.

## Consequências
- Rollout sem janela de indisponibilidade para runners v9/v10 já conectados.
- Contratos tipados com Pydantic (`RunnerMessage`) garantem validação estrita no backend e ignoram campos extras em versões mais antigas (`extra="ignore"`).
- A UI precisa exibir dica de atualização quando uma máquina online estiver abaixo da v11.

## Alternativas
- **Exigir `MIN_RUNNER_PROTOCOL_VERSION = 11`**: simplificaria condicionais de versão, mas derrubaria imediatamente runners existentes na atualização do servidor.
- **Reaproveitar `CLONE_REQUEST` com flag de exclusão**: misturaria dois fluxos com semânticas, travas e contratos de resposta distintos, dificultando validação e auditoria.