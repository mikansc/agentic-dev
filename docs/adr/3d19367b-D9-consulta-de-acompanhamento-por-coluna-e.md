# ADR: Endpoint de acompanhamento do handoff por coluna e período

## Contexto
O RF-32 pede consultar, por coluna e período, a adoção, os descartes, as novas tentativas e o tamanho da seção entregue. A guarda da meta exige falhas e retrabalho com a mesma definição na linha de base e na remedição (RNF-09).

Hoje não há consulta desse tipo. O padrão mais próximo é `GET /usage/summary`, com `from`, `to`, `tz` e `local_days`. O tamanho da seção não é registrado, porque só o Runner a renderiza.

## Decisão
- Criar `GET /usage/handoff-metrics?from&to&tz&project_id&board_id`, com agregação por coluna feita em `services/handoff_metrics.py`.
- Fontes: `card_handoffs.agent_refs_status` e `refs`, `agent_runs.warnings` (`handoff_refs_discarded` com `reason`, `handoff_retried`) e a nova coluna `agent_runs.consumed_handoff_chars`, alimentada por `AgentRunFinished.handoff_chars`.
- Não criar tela nem permissão nova.

## Consequências
- A linha de base pode ser levantada assim que o endpoint subir, porque os dados históricos já estão no banco.
- O gatilho de tamanho pode ser verificado com mediana e p90.
- Aparece um contrato REST novo para documentar.

## Alternativas
- **Painel na interface:** adiado.
- **SQL em runbook:** rejeitado, porque deixaria as definições fora do código, sem testes.