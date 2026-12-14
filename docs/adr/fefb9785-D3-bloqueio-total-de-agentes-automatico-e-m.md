# ADR: Bloqueio incondicional de execução de agentes em cards Épico

## Contexto
A flag `agentic_execution` controla apenas disparos automáticos; ações manuais (`run_card`, `retry_card`, `restart_step`) continuam autorizadas mesmo com a flag desligada. O PRD (`RF-05`, `US-03`) exige que nenhum card `type='epic'` (vinculado a um épico ou eventual registro legado com `epic_id IS NULL`) possa disparar agentes nem automática nem manualmente, tanto na API quanto na UI.

## Decisão
1. Criar o erro de domínio `EpicCardAgentForbiddenError(ConflictError)` (`409`, `code='epic_card_agent_forbidden'`).
2. Bloquear no backend em todos os pontos de entrada de execução:
   - Automático: curto-circuito em `orchestrator.trigger_column` e `orchestrator._merges_into_feature` para `card.type == CardType.EPIC` (nunca enfileira, nunca entra em `waiting_clone`/`waiting_slot`, nunca faz auto-advance).
   - Manual: validação explícita em `orchestrator.run_card`, `orchestrator.retry_card`, `orchestrator.restart_step` e `card_chain.restart_blocker` (que também governa `can_restart` em `GET /cards/{id}/chain`).
   - Configuração: forçar `agentic_execution = False` em cards `epic` na criação/conversão e rejeitar `PATCH /cards/{id}/agentic-execution` com `true`.
3. Na UI (`LogViewer.tsx`), omitir controles de execução (`Executar agentes`, `Tentar novamente`, checkbox `Execução Agêntica` e `CardChain`) quando `card.type === 'epic'`. Em `Board.tsx`, filtrar cards `epic` no disparo em lote `Executar seleção`.

## Consequências
- Garantia em profundidade (API REST, MCP, orquestrador e UI) de que cards `epic` jamais consomem slots, worktrees de card ou tokens de agentes.
- `GET /cards/{id}/chain` permanece consistente com `POST /cards/{id}/steps/{i}/restart`, como estabelecido pela arquitetura de `card_chain.py`.

## Alternativas
- **Apenas ocultar botões na UI e desligar `agentic_execution`:** rejeitada por deixar brechas via API REST, MCP e endpoints manuais (`run_card`/`retry`/`restart`).