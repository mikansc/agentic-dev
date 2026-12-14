# ADR: Invariante de unicidade de card Épico (serviço + índice único parcial)

## Contexto
Um épico passa a ser controlado por um único card `type='epic'` no board (`RF-03`, `RNF-01`). Hoje `task_cards` não impõe nenhuma unicidade por `(epic_id, type)`, e `PATCH /cards/{id}` com payload contendo apenas `type` permite reclassificar qualquer card, inclusive em execução ou arquivado.

## Decisão
1. Declarar em `TaskCard.__table_args__` (e na migração `0036`) o índice único parcial `uq_task_cards_epic_controller` sobre `epic_id` com predicado `type = 'epic' AND epic_id IS NOT NULL`, usando `sqlite_where` e `postgresql_where` (mesmo padrão de `uq_kanban_boards_default` e `uq_clone_requests_active`).
2. Em `services/cards.py` (`create_card` e `update_card`), validar previamente se já existe outro card `type='epic'` no `epic_id` alvo (excluindo o próprio `card.id` no update) e capturar `IntegrityError` no commit para responder `409 Conflict` (`EpicCardAlreadyExistsError`, `code='epic_card_already_exists'`).
3. Recusar vinculação/criação de card `type='epic'` a um épico com `status == EpicStatus.COMPLETED` (`409 Conflict`, `EpicStateError`).
4. No fluxo `type_only` de `update_card`, recusar a transição para `type='epic'` quando `card.is_archived` ou `card.status in (*ACTIVE_CARD_STATUSES, CardStatus.WAITING_CLONE)`.
5. No Backlog (`RF-04`), o card controlador pode ser editado, reclassificado ou excluído normalmente (se excluído, o usuário pode criar/vincular manualmente um substituto); porém, tanto na criação quanto na edição/reclassificação, um card cujo estado final seja `type='epic'` nunca pode ser salvo sem `epic_id` válido vinculado (`422 validation_error`), impedindo cards `epic` avulsos.

## Consequências
- Unicidade garantida tanto em SQLite (testes) quanto em PostgreSQL (produção), mesmo sob concorrência.
- Impossibilidade de gerar um card `epic` com job em andamento via troca de tipo em voo.
- Exige tratamento defensivo na migração `0036` caso existam dados legados com mais de um card `type='epic'` no mesmo `epic_id`.

## Alternativas
- **FK `control_card_id` em `epics`:** rejeitada porque criaria referência cíclica entre `epics` e `task_cards` (complicando cascade deletes e `seed.py`), além de exigir manutenção manual no `delete_card` e `update_card`.
- **Validação apenas em serviço:** rejeitada por não atender plenamente `RNF-01` contra corridas.