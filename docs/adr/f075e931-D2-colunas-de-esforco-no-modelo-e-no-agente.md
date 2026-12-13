# ADR: Persistência do esforço no modelo e no agente

## Contexto
O modelo precisa de uma lista opt-in e o agente de um valor opcional. O snapshot da execução já é JSON e os caminhos de preço, usage e structured_output não devem ser tocados.

## Decisão
Criar `model_catalog.available_efforts` (JSON não nulo, default `[]`) e `agents.effort` (String nullable), com migração `0034`. Não fazer backfill: registros existentes ficam vazios ou nulos. `AgentRun.agent_snapshot` e `DiscoverTurn.agent_snapshot` não mudam de schema.

## Consequências
A migração é segura e reversível; a aplicação é a dona da validação porque o banco não conhece o harness. Consultas e snapshots não precisam de joins novos.

## Alternativas
Tabela normalizada de níveis por modelo, com mais integridade e mais custo de leitura; armazenar o esforço apenas no snapshot, que perderia a configuração do agente e a validação no cadastro.