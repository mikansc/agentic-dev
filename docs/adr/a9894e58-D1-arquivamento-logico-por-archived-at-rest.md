# ADR: Arquivamento lógico de ramos descartados

## Contexto
Recomeçar uma conversa descarta mensagens, rodadas e versões de decisão, mas o PRD exige que nada seja apagado (RNF-01) e que o custo continue contado (RF-16). O `DiscoverMessageState` atual (`normal`, `interrupted`, `failed`) descreve o resultado de um envio, não a validade da mensagem.

## Decisão
Adicionar `archived_at` e `restart_id` às mensagens, rodadas, decisões e versões, e à conversa técnica. Criar `discover_restarts` com ator, hora, mensagem de corte e JSON do impacto. Leituras ativas filtram `archived_at IS NULL` por um helper único. Turnos e registros de uso não mudam.

## Consequências
O histórico fica auditável e o custo preservado. Toda consulta nova precisa usar o helper. As unicidades afetadas passam a ser parciais (ver ADR da conversa técnica). A migração `0025` altera tabelas existentes.

## Alternativas
- Novo estado `superseded` em `DiscoverMessageState`: não cobre rodadas/decisões e perde o `failed`.
- Tabelas de histórico paralelas: duplicam dados e podem divergir.
- Apagar e guardar um JSON de backup: viola o espírito de RNF-01 e dificulta futura consulta dos ramos.