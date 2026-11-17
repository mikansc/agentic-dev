# ADR: Mudança de quadro como fluxo atômico próprio

## Contexto
Hoje o card nasce em um quadro e nunca muda: `board_id` e `number` são fixos e a chave legível deriva do prefixo do quadro. O PRD pede mover o card para outro quadro do mesmo projeto, com novo número, coluna e posição, preservando o histórico. `move_card` é usado também pelo avanço automático (`_finish_card_job`) e pelo conflito de merge, e dispara agentes ao fim.

## Decisão
Criar `orchestrator.change_board` como método separado de `move_card`. Ele valida quadro, projeto e coluna (ativa e não final), trata `running` com `force` e `waiting_slot` com liberação de vaga, e persiste em um único commit: `board_id`, `number` (novo, via `allocate_card_numbers` do destino), `column`, `position`, reset de status e da fila, e `agentic_execution=false`. O card não guarda a chave antiga. Branch, commit e PR não mudam. O método não dispara agentes.

## Consequências
- `move_card` e seus chamadores automáticos não mudam (RNF-03).
- Há atomicidade e numeração sem duplicatas pelo contador atômico do destino.
- O reset de estado do card passa a ter uma função auxiliar comum aos dois métodos.
- O número antigo não é reutilizado.
- Handoffs, que são escopados por `board_id`, deixam de ser lidos no destino sem mudança de código.

## Alternativas
- **Estender `move_card` com `board_id`:** rejeitada pelo risco de regressão nos fluxos automáticos e por misturar duas semânticas no mesmo método.
- **Recriar o card no destino:** rejeitada porque perde histórico, logs e vínculos (problema original do PRD).