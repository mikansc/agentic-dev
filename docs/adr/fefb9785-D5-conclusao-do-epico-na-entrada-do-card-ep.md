# ADR: Conclusão transacional do épico via movimentação do card Épico para Production

## Contexto
Antes desta mudança, um épico só chegava a `completed` via `on_card_closed` → `ready_for_merge` → `finalize_pr` → `check_pr` (polling de 30 s no GitHub). O PRD (`RF-06`, `RF-07`, `US-04`) transfere o gatilho de conclusão para a movimentação do card `epic` para `production`, bloqueando a transição enquanto o épico não estiver em `executing` ou tiver cards filhos ativos.

## Decisão
1. Criar `EpicCompletionBlockedError(ConflictError)` (`409`, `code='epic_completion_blocked'`).
2. Em `orchestrator.move_card`, antes de persistir a troca de coluna, se `column == FINAL_KEY` e `card.type == CardType.EPIC` e `card.epic_id is not None`:
   - Carregar o `Epic` e rejeitar se `epic.status != EpicStatus.EXECUTING`.
   - Consultar se existe algum `TaskCard` com `epic_id == epic.id`, `type != CardType.EPIC` e `is_archived IS FALSE`; se existir, rejeitar informando a quantidade de cards filhos pendentes.
3. Repetir a mesma validação em `orchestrator.archive_card` para proteger `POST /cards/{id}/archive`.
4. Quando válido, `archive_card` persiste na mesma transação o arquivamento do card (`is_archived=True`, `archived_at=now`, `status=CardStatus.SUCCESS`) e a conclusão do épico (`epic.status = EpicStatus.COMPLETED`, `epic.completed_at = now`).
5. Após o commit, emitir `CARD_UPDATED` e `EPIC_UPDATED` (`RNF-02`) e chamar `release_worktree(epic.project_id, 'epic', epic.id)`.

## Consequências
- A conclusão do épico e o arquivamento do seu card controlador nunca ficam dessincronizados em caso de falha de banco.
- O worktree do épico continua sendo liberado ao concluir, sem depender de `handle_epic_finished`.
- Na UI, arrastar o card `epic` prematuramente para `Production` recebe `409`, reverte o movimento otimista e exibe o motivo claro em alerta.

## Alternativas
- **Validar apenas no frontend e deixar a API aceitar o movimento:** rejeitada por quebrar integridade em chamadas diretas REST/MCP.
- **Concluir via endpoint dedicado `POST /epics/{id}/complete`:** rejeitada por duplicar mecanismo fora do fluxo Kanban definido no PRD.