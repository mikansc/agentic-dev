# ADR: Elegibilidade de retry_turn_id para CHAT, CLOSE e TECH_CLOSE

## Contexto
Atualmente `discover.is_retryable_turn` limita o retry apenas a `DiscoverTurnKind.CHAT`, deixando falhas de geração de PRD (`CLOSE`) e de decisões técnicas (`TECH_CLOSE`) com `retry_turn_id = null` e sem botão **Tentar novamente** na mensagem de erro. Além disso, conversas técnicas mantêm `idea.status == REFINING` mesmo após o fechamento da rodada ou quando o produto do épico entra em revisão, fazendo com que `get_idea_read` não reflita os bloqueios reais de editabilidade.

## Decisão
1. `is_retryable_turn` aceita qualquer turno com `status == DiscoverTurnStatus.FAILED` e `kind in (CHAT, CLOSE, TECH_CLOSE)`.
2. `get_idea_read` calcula `retry_turn_id` somente quando a conversa está editável (`active is None`, `pending_questions` inexistente, `idea.status == REFINING`, e, para `IdeaKind.TECHNICAL`, `idea.archived_at is None`, épico ativo sem `product_review_at` e com `open_round` ativa).
3. O frontend continua derivando a exibição do botão **Tentar novamente** em `MessageBubble` a partir de `retry_turn_id`, sem criar novos contratos.

## Consequências
- Falhas de `CHAT`, `CLOSE` e `TECH_CLOSE` passam a expor `retry_turn_id` de maneira consistente na API e na UI.
- Clientes da API REST e MCP não recebem `retry_turn_id` em conversas técnicas somente leitura ou bloqueadas por revisão de produto.
- Conversas técnicas com último turno falho executam uma verificação adicional leve (épico + rodada aberta) na leitura `GET /api/v1/ideas/{id}`.

## Alternativas
- **Validar bloqueios técnicos apenas na UI**: mais simples no backend, mas deixa o contrato da API inconsistente com RF-01.
- **Criar campos separados (`retry_close_turn_id`)**: aumentaria a superfície do contrato e exigiria lógica duplicada no frontend sem benefício funcional.