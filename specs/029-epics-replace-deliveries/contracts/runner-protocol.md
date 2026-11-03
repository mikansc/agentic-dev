# Contract: Runner protocol v7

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
- `context` (só `technical`): `{prd, technical_summary, decisions, review_scope?: [{key, comment}]}`.
- `turn_kind` aceita `tech_close`.

## WORKTREE_SYNC / WORKTREE_RELEASE

`kind` aceita `card | epic` (sai `delivery`). Release de épico ao arquivar/excluir o épico ou quando ele chega a `completed`.
