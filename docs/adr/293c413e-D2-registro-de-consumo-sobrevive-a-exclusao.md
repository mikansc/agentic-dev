# ADR: Consumo sobrevive à exclusão da execução

## Contexto
`usage_records.agent_run_id` e `discover_turn_id` usam `ON DELETE CASCADE`. Excluir um card apaga suas execuções e, com elas, o consumo registrado. Para o consumo por épico isso faz o custo diminuir sem aviso.

## Decisão
Trocar as duas FKs para `ON DELETE SET NULL` e trocar `run_xor_turn` por `NOT (agent_run_id IS NOT NULL AND discover_turn_id IS NOT NULL)`. Os índices únicos permanecem, e NULLs não colidem.

## Consequências
O consumo e o custo ficam estáveis após exclusões. O dashboard geral também passa a incluir o consumo de cards já excluídos. A migração precisa de tratamento específico para SQLite.

## Alternativas
- Manter `CASCADE`: contradiz o RNF-02.
- Tabela agregada separada por épico: duplicação e risco de divergência.
- Soft delete de cards e execuções: muda o domínio inteiro por causa de um relatório.