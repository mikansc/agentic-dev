# Contract: Runner protocol v7

> **Atualizado para a v8** (épico 07dacfbb, D3/D5/D6/D17): a sessão passa a ser da máquina, não do projeto. As mudanças estão na seção [Protocolo v8](#protocolo-v8-runner-por-máquina) ao final; o resto deste contrato continua valendo.

`RUNNER_PROTOCOL_VERSION = 7`. Runners v6 são recusados no `RUNNER_REGISTER` (mesma mensagem de versão de hoje). Tudo trafega na WSS aberta pelo runner (Princípio I).

## Removido

`STAGE_DISPATCH`, `STAGE_FINISHED`, `LOG_STREAM` com `delivery_id/phase`, worktrees `deliveries/<id>`.

## JOB_DISPATCH (card) — alterações

- `base_branch`: `epic.feature_branch` quando o card tem épico com feature branch; senão o branch padrão do projeto.
- `actions` pode conter `merge_pull_request` (só na coluna final, só para cards de épico com feature branch). Ordem: `ensure_pull_request` (se presente) → `merge_pull_request` → agentes.
- `epic`: `{id, title, feature_branch, decisions: [{key, title}]}` opcional, para o prompt citar o contexto.

## JOB_FINISHED — alterações

- `error_code?: "merge_conflict" | "pr_failed"`.
- `pr_url?: string`, `pr_merged?: bool`.

## merge_pull_request (runner)

1. `ensure_pull_request(branch, base_branch)`; se não houver commits além da base → sucesso, `pr_merged=false`.
2. `gh repo view --json mergeCommitAllowed,squashMergeAllowed,rebaseMergeAllowed` → primeiro permitido nessa ordem.
3. `gh pr merge <branch> --<method>`; não mergeável/conflito → `failed` + `merge_conflict`.

## EPIC_DISPATCH (novo)

```json
{
  "type": "EPIC_DISPATCH",
  "epic_id": "uuid", "job_id": "uuid",
  "action": "prepare | update_adrs | generate_cards | finalize_pr | check_pr",
  "base_branch": "main",
  "feature_branch": "epic/1a2b3c4d-login-github",
  "setup_command": "…|null",
  "adrs": [{"path": "docs/adr/1a2b3c4d-D1-sessoes.md", "content": "…"}],
  "commit_message": "docs(adr): …",
  "pr": {"title": "…", "body": "…"},
  "steps": [/* StepSpec do pipeline card_generation, só em generate_cards */],
  "context": {"prd": "…", "decisions": [/* versões aprovadas */], "scope": "all | changed", "existing_cards": [{"title": "…", "decision_keys": []}]}
}
```

| Ação | Ocupa vaga | Worktree | Efeito |
|---|---|---|---|
| `prepare` | sim | `epics/<epic>` | cria o branch a partir de `origin/<base>` (ou reusa se já existe no origin), grava `adrs`, commita, push, `gh pr create --draft` (ou reusa) |
| `update_adrs` | sim | idem | `git pull --ff-only`, grava `adrs`, commita se houve mudança, push |
| `generate_cards` | sim | idem | roda `steps` com o prompt de geração; devolve a saída do agente |
| `finalize_pr` | não | idem | `gh pr edit --body`, `gh pr ready` |
| `check_pr` | não | nenhuma (usa o clone `--repo`) | `gh pr view <feature_branch> --json state,mergedAt,url` |

## EPIC_FINISHED (novo)

```json
{"type": "EPIC_FINISHED", "epic_id": "uuid", "job_id": "uuid", "action": "…",
 "status": "success | failed | cancelled", "error": "…|null",
 "pr_url": "…|null", "pr_state": "open | closed | merged | null", "output": "…|null"}
```

`LOG_STREAM` de job de épico: `{epic_id, job_id, stream, chunk}`.

## DISCOVER_DISPATCH — alterações

- `conversation_kind: "product" | "technical"`.
- `context` (só `technical`): `{prd, technical_summary, repositories, decisions, review_scope?: [{key, comment}]}`. Em `context.repositories`, cada item traz `{label, slug, folder, base_branch}` dos vínculos ativos do projeto; em `context.decisions`, cada item inclui `repositories: [{id, label, unlinked}]` (`backend/app/services/epic_technical.py:211-244`, `backend/app/schemas/tech_decision.py:12-26`).
- `turn_kind` aceita `tech_close`.

## WORKTREE_SYNC / WORKTREE_RELEASE

`kind` aceita `card | epic` (sai `delivery`). Release de épico ao arquivar/excluir o épico ou quando ele chega a `completed`.

## Protocolo v8: runner por máquina

`RUNNER_PROTOCOL_VERSION = 8` (backend e runner). Um runner por máquina, autenticado pelo token pessoal do dono com escopo `runner`, atende numa só conexão todos os projetos cujos clones estão na pasta raiz. Corte sem convivência com a v7.

### Conexão e autenticação

- Só tokens pessoais **ativos** de escopo `runner` conectam em `/ws/runners`. Tokens `read`/`write`, revogados, expirados ou de usuário desativado recebem `ERROR "Invalid runner token"` e close `1008`.
- `protocol_version < 8` é verificado antes do token e de qualquer escrita, e recebe:

```json
{ "type": "ERROR", "detail": "Runner desatualizado: atualize o agentic-runner e execute `agentic-runner setup` para configurá-lo com um token de usuário" }
```

  seguido de close `4426`.
- Uma linha em `runners` por token (`token_id` único): a primeira conexão cria a linha do dono do token; as seguintes reaproveitam a mesma linha e mantêm `max_parallel`. Se a mesma máquina reconectar antes de a sessão antiga cair, a nova substitui a antiga, que é fechada com `1001` e tem os jobs liberados como numa desconexão.
- Revogar o token (`DELETE /api/v1/tokens/{id}`) fecha a sessão viva com close `1008` e motivo `"Token revogado"`. A expiração (e a revogação em massa quando o dono é desativado) é verificada pelo monitor de heartbeat a cada ciclo e fecha a sessão do mesmo jeito. O runner trata o erro de autenticação como fim do laço de reconexão.

### Runner → Cloud

#### `RUNNER_REGISTER` (alterada)

```json
{ "type": "RUNNER_REGISTER", "token": "adp_…", "runner_name": "laptop", "version": "0.8.0",
  "system_info": { "os": "darwin", "root_dir": "/home/dev/code" },
  "repos": ["acme/demo", "acme/api"], "protocol_version": 8 }
```

- `system_info` traz `root_dir` e não traz mais `repo_path`.
- `repos`: `owner/repo` de cada clone de primeiro nível da raiz, a partir do `origin` (D17). O backend compara com o `repo_url` dos projetos sem diferença de caixa, aceitando HTTPS ou SSH e com ou sem `.git`. Os projetos encontrados formam o conjunto de projetos atendidos da conexão.
- O backend grava em `runners`: `name`, `version`, `online = true`, `last_seen_at` e `system_info` = o `system_info` recebido mais `repos` e `projects` (ids dos projetos atendidos).

#### `RUNNER_REPOS` (nova)

```json
{ "type": "RUNNER_REPOS", "repos": ["acme/demo"] }
```

Substitui a lista de `repos` (o runner envia quando algo muda). O backend recalcula os projetos atendidos, atualiza a conexão e `runners.system_info`, envia `WORKTREE_SYNC` e drena a fila dos projetos que entraram e avisa `RUNNER_STATUS` aos clientes dos projetos que saíram.

### Cloud → Runner

#### `RUNNER_REGISTERED` (alterada)

```json
{ "type": "RUNNER_REGISTERED", "runner_id": "…", "heartbeat_interval_seconds": 10, "max_parallel": 2 }
```

Sem `project_id`. `max_parallel` é o da máquina (`runners.max_parallel`, 1..8, D6).

#### `RUNNER_CONFIG` (alterada)

```json
{ "type": "RUNNER_CONFIG", "max_parallel": 3 }
```

Sem `project_id`: o limite é da máquina.

#### `WORKTREE_SYNC` (alterada)

Uma mensagem por projeto atendido logo depois do `RUNNER_REGISTERED` (nenhuma quando a máquina não atende projeto algum), e outra para cada projeto que um `RUNNER_REPOS` acrescenta. `project_id` obrigatório.

#### `JOB_DISPATCH`, `EPIC_DISPATCH`, `DISCOVER_DISPATCH` (alteradas)

| Campo novo | Tipo | Observação |
|---|---|---|
| `project_id` | uuid | obrigatório; o runner monta a worktree em `<home>/worktrees/<project_id>/…` |
| `repo_url` | string | obrigatório; `projects.repo_url`, para o runner achar `<raiz>/<repo>` e validar o `origin` |

`WORKTREE_RELEASE` continua com `project_id` obrigatório.

### Heartbeat

Qualquer mensagem do runner renova a sessão. Sem mensagem por mais de `heartbeat_timeout_seconds` (30 s), o backend tira a sessão do `ConnectionManager`, marca a linha de `runners` offline, envia `RUNNER_STATUS` aos clientes dos projetos atendidos e fecha com `1001`. Registrar de novo marca a máquina online.

### Fora desta versão do backend

- Escolha do runner do solicitante e vagas por máquina no despacho (AD-137). Até lá, qualquer máquina online que atenda o projeto recebe os jobs dele, com o limite global padrão.
- `RUNNER_DRAINING` (AD-139).
