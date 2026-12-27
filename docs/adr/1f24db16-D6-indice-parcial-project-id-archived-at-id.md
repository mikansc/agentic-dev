# ADR: Índice parcial para a consulta de cards arquivados

## Contexto
A listagem filtra `project_id` + `is_archived`, recorta `archived_at` e ordena por `archived_at DESC, id DESC`. Os índices de `task_cards` são de coluna única (`project_id`, `is_archived`, `board_id`, `epic_id`), mais `(project_id, queued_at)`. O histórico de arquivados só cresce (RNF-03).

## Decisão
- A migração `0048` cria `ix_task_cards_project_archived` em `(project_id, archived_at, id)` com `WHERE is_archived`, por `postgresql_where` e `sqlite_where`.
- O mesmo índice entra no `__table_args__` de `TaskCard`.
- O PR traz o `EXPLAIN ANALYZE` no Postgres, antes e depois, com volume sintético.

## Consequências
- A página e o intervalo de datas saem direto do índice, sem etapa de ordenação.
- A escrita extra só acontece ao arquivar.
- O `count()` ainda percorre todas as entradas que casam.
- A criação sem `CONCURRENTLY` bloqueia escritas durante a migração, o que é aceitável no volume atual.
- `test_migration_matches_models` e `test_migration_0048.py` garantem que modelo e migração não divergem.

## Alternativas
- Adiar até medir em produção: não há volume para medir, e criar o índice depois custa o mesmo.
- Índice completo com `is_archived` na chave: maior, e indexa cards ativos sem uso.
- `archived_at DESC NULLS LAST`: o SQLite não aceita essa sintaxe em índice.