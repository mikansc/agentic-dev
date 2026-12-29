# ADR: Handoff versionado por agente

## Contexto
Hoje `card_handoffs` versiona por (card, coluna), e o consumo pega a versão mais recente da última outra coluna. O PRD pede atribuição por agente (RF-16, RF-19), composição pela última versão de cada agente (RF-11), filtro pelo quadro atual (RF-21) e versões válidas mesmo depois de o agente ser excluído.

## Decisão
Manter a tabela e adicionar `agent_id` (sem FK), `agent_version`, `agent_name`, `step_index`, `warnings` e `seq`, que é monotônico por card e passa a ser a chave única junto com `card_id`. `content` ganha `extras`. A última versão de cada agente é a de maior `seq` com aquele `agent_id`. A edição humana gera uma nova versão do mesmo agente.

## Consequências
- Há uma única fonte de histórico, convertida na virada.
- A ordem global permite aplicar o critério de mais recente entre produtores.
- Excluir um agente não invalida versões.
- Consultas por coluna, como a métrica antiga, passam a usar `column_key` como atributo.

## Alternativas
- **Tabela nova paralela:** histórico duplicado.
- **Versão por (card, agente):** sem ordem global.
- **FK para agents:** autoria perdida ao excluir.