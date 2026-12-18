# ADR: Play cria execução nova, sem vínculo de retry

## Contexto
Reiniciar, Tentar novamente e a retomada automática ligam o novo `AgentRun` ao run anterior do mesmo passo por `retry_of_run_id` (`_link_retries`). O Play executa um passo escolhido pelo usuário e pode acontecer depois de um run com sucesso, falha, cancelamento ou ausência de run; vinculá-lo a esse histórico sugeriria uma continuação de retry que não existe.

## Decisão
- O despacho isolado não chama `_link_retries` (`retry=False`).
- `retry_of_run_id` fica `null` em todo run de Play, mesmo quando o run mais recente do passo está `failed` ou `cancelled`.
- A retomada automática de um Play preserva `isolated=true` e também despacha sem vínculo de retry.
- `AgentRunRead` expõe `isolated` para distinguir o job no histórico.

## Consequências
- O histórico não mistura o Play com a cadeia de retries do card; retries explícitos continuam apontando para o run anterior, inclusive um run isolado mais recente se for o caso do mesmo passo.
- Jobs não isolados mantêm o comportamento atual de vínculo.

## Alternativas
- Ligar ao último run do passo: rejeitada por apresentar o Play como retry e poluir a linhagem.
- Criar um tipo novo de vínculo: rejeitada por ampliar o esquema sem necessidade.
