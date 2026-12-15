# ADR: Retry de turnos CLOSE e TECH_CLOSE via POST /ideas/{id}/turns/{turn_id}/retry

## Contexto
`discover.retry_turn` criava o novo turno sempre com `DiscoverTurnKind.CHAT` e reutilizava a mesma mensagem `trigger`. Em turnos de fechamento (`CLOSE` e `TECH_CLOSE`), o gatilho é uma mensagem de sistema `kind='prd_status'` que terminou com `payload={'status': 'failed'}` e precisa ser arquivada e substituída por um novo status `generating` mantendo a instrução de fechamento (`DISCOVER_CLOSE_INSTRUCTION` / `TECH_CLOSE_INSTRUCTION`).

## Decisão
1. `retry_turn` mantém `turn.kind` no novo turno iniciado por `start_turn`.
2. Quando `turn.kind in (CLOSE, TECH_CLOSE)`, após todas as pré-condições passarem, `retry_turn` cria uma nova mensagem `PRD_STATUS` (`status: 'generating'`) com o texto apropriado e a passa como gatilho de `start_turn`; o arquivamento da mensagem `ERROR` e do `PRD_STATUS` falho anterior ocorre na mesma transação.
3. Quando `turn.kind == CHAT`, o gatilho original é preservado com `state = DiscoverMessageState.NORMAL`.

## Consequências
- O endpoint `POST /api/v1/ideas/{id}/turns/{turn_id}/retry` passa a atender de forma uniforme `CHAT`, `CLOSE` e `TECH_CLOSE`.
- `turn_content`, `_set_prd_status`, `_draft_source_seq` e `_broadcast_conversation` funcionam sem alterações adicionais.
- O histórico arquivado preserva cada tentativa falha de fechamento para auditoria sem duplicar linhas na conversa ativa.

## Alternativas
- **Mutar o `prd_status` existente in-place**: sobrescreveria o registro da falha e perderia a auditoria por `archived_at`.
- **Redirecionar o retry de fechamento no frontend para `closeIdea`/`closeTechnical`**: acoplaria o componente genérico `MessageBubble` ao tipo de turno e não cobriria chamadas diretas à rota `/turns/{id}/retry`.