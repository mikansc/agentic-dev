# ADR: Agregação e sincronização de `Closes #XXX` no PR de feature do épico

## Contexto
No fluxo atual de execução de épicos (`backend/app/services/epic_execution.py` e `runner/agentic_runner/executor.py`), a ação `PREPARE` cria o PR em rascunho da `feature_branch` **antes** da geração de cards (`GENERATE_CARDS`) e antes de o usuário criar ou editar cards manualmente no Backlog vinculando issues do GitHub. Além disso, `runner/agentic_runner/tools/github.py` hoje só implementa `ensure_pull_request` e `merge_pull_request`, e `_epic_update_adrs` ignora `job["pr"]`. Sem atualizar o PR existente, `RF-09` e `US-03` só funcionariam se cards já existissem antes da primeira aprovação do épico.

## Decisão
1. Em `backend/app/services/epic_execution.py`:
   - Criar `async def epic_issue_numbers(session: AsyncSession, epic_id: uuid.UUID) -> list[int]` consultando `TaskCard.github_issue_number` onde `TaskCard.epic_id == epic_id` e `github_issue_number IS NOT NULL`, retornando `sorted(set(values))`.
   - Estender `pull_request(epic: Epic, decisions: list[TechDecision], issue_numbers: Sequence[int] = ()) -> EpicPullRequest` para acrescentar o bloco de diretivas `Closes #<N>` (uma por linha, em ordem crescente, sem duplicatas) ao corpo do PR quando `issue_numbers` não for vazio.
   - Passar `await epic_issue_numbers(session, epic.id)` em `build_dispatch` (tanto `PREPARE` quanto `UPDATE_ADRS`).
2. Em `backend/app/schemas/ws_messages.py` e `backend/app/services/orchestrator.py`:
   - Adicionar campo opcional aditivo `feature_pr_body: str | None = None` em `DispatchEpic`, populado em `_dispatch_epic` com `epic_execution.pull_request(epic, decisions, issue_numbers).body` quando o épico já possuir `feature_branch`.
3. Em `runner/agentic_runner/tools/github.py` e `executor.py`:
   - Implementar `edit_pull_request_body(repo: Path, branch: str, body: str) -> None` executando `gh pr edit <branch> --body <body>`.
   - Em `_epic_prepare`, se `ensure_pull_request` reutilizar um PR existente, atualizar seu corpo com `edit_pull_request_body`.
   - Em `_epic_update_adrs`, após o passo de ADRs, chamar `edit_pull_request_body` com `job["pr"]["body"]` quando presente (best-effort se o PR ainda não existir).
   - Em `_card_actions`, após `merge_pull_request` retornar uma URL mergeada na `base` (feature branch do épico), se `job.get("epic", {}).get("feature_pr_body")` estiver definido, chamar `edit_pull_request_body(path, base, feature_pr_body)` em modo best-effort (em falha, emitir aviso no log sem falhar o job do card).

## Consequências
- **Positivas**: garante que todos os `Closes #XXX` dos cards do épico estejam presentes no corpo do PR de feature antes do merge na branch padrão; não introduz jobs extras nem altera o ciclo de estados do épico; não exige novas permissões de escrita no GitHub App do backend; retrocompatível com runners v9–v12.
- **Negativas**: edições manuais feitas diretamente no corpo do PR no GitHub são sobrescritas pela versão gerada pelo Agentic Dev quando ocorre `UPDATE_ADRS` ou merge de um card na feature branch; se todos os cards do épico já tiverem sido mergeados antes de vincular uma issue a um card ainda no Backlog sem novo merge, o corpo só é atualizado em um próximo merge ou `UPDATE_ADRS`.

## Alternativas
- **Apenas na criação do PR (`PREPARE`)**: descartada porque cards quase sempre são gerados ou editados depois que o PR draft já foi aberto.
- **Disparar `EPIC_DISPATCH` dedicado a cada `create_card`/`update_card`**: descartada por acoplar edição de Backlog à disponibilidade de runner, competir por slots e transitar o status do épico.
- **Atualizar PR via GitHub REST API direto no backend**: descartada por exigir nova permissão `Pull requests: Write` no GitHub App, hoje exclusivamente de leitura.