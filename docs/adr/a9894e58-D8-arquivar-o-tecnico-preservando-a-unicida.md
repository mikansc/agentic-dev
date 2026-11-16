# ADR: Conversa técnica arquivada e unicidade parcial

## Contexto
Confirmar um PRD novo arquiva a conversa técnica, as rodadas e as decisões do épico, e o usuário inicia um refinamento novo. As unicidades `uq_discover_ideas_epic_kind`, `uq_tech_rounds_epic_seq`, `uq_tech_decisions_epic_key` e a PK `(decision_id, version)` impediriam recriar `D1`, a rodada 1 e a versão 1.

## Decisão
As linhas arquivadas mantêm `epic_id` e ganham `archived_at`. As unicidades viram índices únicos parciais sobre linhas ativas (`WHERE archived_at IS NULL`). A PK das versões passa a um `id` UUID, com a unicidade `(decision_id, version)` parcial. `technical_revision` não é reiniciado.

## Consequências
O histórico e o custo permanecem ligados ao épico, e um técnico novo pode reutilizar chaves e números. As consultas ativas filtram `archived_at`. A migração altera a PK de `tech_decision_versions` e exige `batch_alter_table` no SQLite.

## Alternativas
- Anular `epic_id` da conversa arquivada: perde a ligação com épico e uso.
- Tabela separada para o técnico arquivado: duplica modelo e queries.
- Renumerar chaves e versões novas para não colidir: quebra a estabilidade das chaves `D<n>`, que as ADRs e os cards referenciam.