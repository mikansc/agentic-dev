# ADR: Protocolo 19 e mínimo de Runner igual a 19

## Contexto
A entrega muda o comportamento do Runner em três pontos: entrega a todos os agentes, seção “Referências” e conferência e levantamento de referências. Muda também as mensagens `JOB_DISPATCH`, `AGENT_RUN_FINISHED` e `JOB_FINISHED`. A meta só é mensurável com execuções de Runners atualizados (RNF-09), e o PRD adota a recusa ao conectar (QO-01).

## Decisão
- Subir `PROTOCOL_VERSION` e `RUNNER_PROTOCOL_VERSION` para 19, com os campos novos: `DispatchHandoff.refs`, as referências e o `handoff_chars` em `AGENT_RUN_FINISHED`, `JobFinished.handoff_system_refs` e `RunWarning.reason`.
- Subir `MIN_RUNNER_PROTOCOL_VERSION` de 14 para 19, reaproveitando o fechamento 4426 que já existe.
- Publicar o Runner antes do backend.

## Consequências
- Todas as máquinas passam a se comportar igual, e a remedição não precisa filtrar por versão.
- Runners v14–v18 ficam inoperantes até serem atualizados.
- Cards em execução na hora da implantação passam pela desconexão e voltam à fila.

## Alternativas
- **Tolerar com aviso:** rejeitada, porque gera comportamento misto e medição contaminada.
- **Capacidade por versão sem subir o mínimo**, como já foi feito em v12 e v17: rejeitada, porque manteria a regra antiga do primeiro agente nas máquinas desatualizadas.