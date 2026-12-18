# ADR: Risco residual da chave `(job_id, seq)` dos logs

## Contexto
O PR #359 passou a identificar cada chunk de log por `(job_id, seq)` e a descartar frames de jobs que a sessão atual do runner não tem em voo (`active_jobs`). O `seq` é atribuído em memória pelo backend (`Orchestrator._log_seq`), monotônico por job dentro de um processo; a tabela `agent_run_logs` não tem `UNIQUE (job_id, seq)` nem qualquer contador persistido. A leitura ordena por `created_at DESC, seq DESC` e depois inverte (`GET /cards/{id}/logs`).

Se o backend reiniciar enquanto um job continua ativo no runner (o runner reconecta e o job segue em `active_jobs`), `_log_seq` volta a zero e os frames seguintes recebem `seq` 1, 2, … de novo, colidindo com linhas já gravadas daquele job. O gate de `active_jobs` não distingue chunks novos de chunks reenviados nessa reconexão, então um frame repetido pode ser persistido duas vezes.

Há uma segunda janela, independente de reinício (R5): o retry do `LogWriter` é at-least-once. Cada tentativa abre uma sessão nova e repete o lote com os mesmos `(job_id, seq)`; se o `commit()` foi efetivado no banco mas a confirmação falhou (queda de conexão ou timeout na resposta), a tentativa seguinte insere as mesmas linhas de novo e o histórico fica duplicado.

## Decisão
Aceitar os riscos residuais nesta entrega e documentá-los, sem migração de schema. As mitigações existentes ficam registradas:
- `active_jobs` descarta frames de jobs que a sessão não está executando, o que cobre o caso comum de reconexão sem job ativo.
- `_log_seq`, `_log_meta` e os caches de épico/discover são limpos em `JOB_FINISHED` (inclusive o `JOB_FINISHED(cancelled)` que encerra um cancelamento), no fim do épico/discover, no cancelamento sem runner ativo e na perda do runner. No cancelamento com runner ativo, o job sai de `active_jobs` na hora, mas `_log_seq`/`_log_meta` ficam até o `JOB_FINISHED(cancelled)` para o flush final continuar a numeração; durante uma janela TTL o `LOG_STREAM` final desse job ainda é aceito.
- A leitura usa `created_at` como primeiro critério de ordem; dentro de uma mesma execução os `seq` continuam monotônicos, então a ordem do histórico não muda.
- O retry do `LogWriter` não deduplica: a janela de commit ambíguo é aceita como at-least-once, sem `UNIQUE (job_id, seq)` que hoje rejeitaria lotes legítimos pós-restart.

Uma restrição `UNIQUE (job_id, seq)` só faz sentido junto de um `seq` que o runner controle ou de um contador carregado do banco no start do job; aplicá-la isoladamente faria lotes legítimos falharem após um restart do backend e serem descartados pelo `LogWriter`.

## Consequências
- Janela de duplicidade restrita a reinício do backend com job ativo no runner, ou a um retry de commit ambíguo no `LogWriter`; fora dessas janelas a chave `(job_id, seq)` é única na prática.
- O stream ao vivo continua correto; o histórico pode exibir o chunk repetido, sem perda de linhas.
- A dívida exige um follow-up se logs passarem a ser usados como fonte de auditoria ou se o restart do backend durante jobs ativos se tornar frequente (deploy sem drenagem), ou se a duplicidade do retry at-least-once passar a incomodar.

## Alternativas
- **`UNIQUE (job_id, seq)` + `ON CONFLICT DO NOTHING`**: rejeitada agora porque, sem contador persistido, os frames legítimos pós-restart colidem e são descartados, e exige migração fora do escopo do fix do flush. Também tornaria o retry at-least-once idempotente no banco, mas não resolveria sozinha a numeração pós-restart.
- **`seq` atribuído pelo runner**: elimina a colisão após restart e no retry, mas muda o protocolo WS e a numeração existente; adiado.
- **Contador por job persistido no banco**: correto, porém adiciona leitura/escrita por job e migração; candidato natural ao follow-up.
