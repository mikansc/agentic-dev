# ADR: Persistência de pedidos de clone e tamanho em disco

## Contexto
O PRD exige um pedido de clone ativo por projeto e por máquina, estado visível em propriedades do projeto e último tamanho por máquina e projeto. `runners.system_info` é JSON livre e o `RunnerConnection` só existe em memória.

## Decisão
Criar `clone_requests` e `runner_repo_stats`. A unicidade do pedido ativo é garantida por índice único parcial em (project_id, runner_id) para os status ativos.

## Consequências
O estado sobrevive a restart do backend e a reload da página. Há uma migração nova e escrita de progresso com limite de frequência.

## Alternativas
- Memória: perde pedidos num restart.
- `system_info` JSON: sem unicidade e sem histórico.