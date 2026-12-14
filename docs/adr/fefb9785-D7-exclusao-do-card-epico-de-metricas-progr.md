# ADR: Fronteira de filtragem do card Épico entre métricas/relatório e listagens de cards

## Contexto
Com o card `type='epic'` vinculado via `TaskCard.epic_id`, qualquer consulta por `TaskCard.epic_id == epic.id` passa a incluir o card controlador. Sem distinção explícita, um épico em `planning` mostraria `0/1` cards de progresso, o relatório incluiria o card do próprio épico como entrega e o gerador de cards de mudanças (`scope='changed'`) veria o card do épico em `existing_cards`.

## Decisão
1. Aplicar `TaskCard.type != CardType.EPIC` nas consultas de domínio que representam entregas filhas:
   - `services/epics.py:card_counts` (`cards_total`, `cards_done`);
   - `services/epics.py:progress` (`by_column`);
   - `services/epic_report.py:build_report` (`cards`, `cards_total`, `cards_done`, `card_ids`);
   - `services/epic_execution.py:generation_context` (`existing_cards`);
   - trava de cards filhos ativos na conclusão do épico (D5).
2. Preservar o card `epic` em `GET /projects/{id}/board`, `EpicRead.cards` e `GET /epics/{id}/cards`, com `type = 'epic'` explícito.

## Consequências
- `cards_total`, `cards_done`, barra de progresso, tabela por coluna e relatório refletem exclusivamente os cards filhos (`RF-09`).
- `TasksTab`, MCP e outros clientes conseguem identificar o card controlador do épico (chave, board e coluna atual) diretamente a partir de `EpicRead.cards` sem alterar o schema de resposta.

## Alternativas
- **Adicionar campo `epic_card: TaskCardRead | None` separado em `EpicRead` e ocultar o card de `EpicRead.cards`:** rejeitada por ampliar o contrato de leitura sem necessidade imediata quando `type` já faz parte de `TaskCardRead`.