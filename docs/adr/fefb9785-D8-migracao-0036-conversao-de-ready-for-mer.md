# ADR: Migração 0036 para transição de status, constraint única e backfill de cards Épico

## Contexto
Bases existentes podem conter épicos em `ready_for_merge`, épicos ativos sem card `type='epic'` e até cards `type='epic'` criados manualmente desde a migração `0034_card_type.py`. A migração precisa rodar de forma determinística tanto em SQLite (suíte de testes) quanto em PostgreSQL (produção).

## Decisão
Implementar `backend/alembic/versions/0036_epic_control_cards.py` (`down_revision = '0035'`) em 4 passos dentro do `upgrade()`:
1. Atualizar `epics`: converter `status = 'ready_for_merge'` → `'executing'` e limpar `job_action`/`job_id` quando `job_action IN ('finalize_pr', 'check_pr')`.
2. Resolver eventuais duplicidades pré-existentes de `(epic_id)` com `type = 'epic'` reclassificando excedentes para `'task'` (mantendo o card ativo mais antigo).
3. Criar o índice único parcial `uq_task_cards_epic_controller` com `sqlite_where` e `postgresql_where`.
4. Inserir um `TaskCard` (`type='epic'`, `column='backlog'`, `status='idle'`, `agentic_execution=FALSE`, `is_archived=FALSE`) para cada épico com `archived_at IS NULL AND status != 'completed'` que ainda não tenha card `epic`, escolhendo `target_board_id` ou o board default do projeto, incrementando `kanban_boards.next_card_number` e preenchendo `epics.target_board_id` quando nulo.

No `downgrade()`, apenas remover o índice `uq_task_cards_epic_controller`.

## Consequências
- Migração segura e idempotente para bases com ou sem dados prévios, garantindo `uq_task_cards_board_number` e `uq_task_cards_epic_controller`.
- Épicos anteriormente em `ready_for_merge` ficam prontos para conclusão imediata movendo o card `epic` gerado para `Production`.

## Alternativas
- **Backfill na inicialização da aplicação (`_control_plane`):** rejeitada por contrariar `RF-10` e misturar migração de dados com ciclo de vida do servidor.