# ADR: Estado `waiting_clone`

## Contexto
Cards usam `CardStatus` (`queued`, `waiting_slot`). O épico espera com `job_action` preenchido e `job_id` nulo, e o turno de discover não tem fila. O PRD pede `waiting_clone` nos três, sem timeout.

## Decisão
Card ganha `CardStatus.WAITING_CLONE` com ponto de retomada. Épico ganha `waiting_clone_at`. Turno de discover ganha `DiscoverTurnStatus.WAITING_CLONE`. A retomada usa o dispatch normal de cada tipo. Não existe timeout.

## Consequências
Três mecanismos de espera coexistem. Migração e contratos (REST, WS, MCP) mudam. O discover passa a ter turno em espera, o que exige tratar cancelamento e reinício de turno nesse estado.

## Alternativas
- Tabela única de itens em espera: uniforme, mas refatora três modelos.
- Falhar épico e discover: viola o CA-18.