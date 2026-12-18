# ADR: Semântica de fim de job para execução isolada

## Contexto
`_finish_card_job` decide handoff, arquivamento e auto-avanço só pela coluna. Um Play não pode ter efeitos de fim de coluna (US-05), e o handoff só deve ser gerado a partir do último agente (US-07).

## Decisão
Quando as execuções do job têm `isolated=true`:
- **sucesso** → `ready_for_review` na coluna atual, sem `move_card` e sem `archive_card`;
- **handoff** → só no último passo da coluna, com as regras vigentes;
- **falha e cancelamento** → sem mudança.

## Consequências
- O fim de job ganha um ramo condicional explícito, coberto por testes de regressão.
- Jobs não isolados mantêm exatamente o comportamento atual.

## Alternativas
- Avanço condicional se a cadeia ficar completa: rejeitada pelo PRD (QA-07).
- `success` sem arquivar: rejeitada para deixar visível que a próxima ação é do usuário.