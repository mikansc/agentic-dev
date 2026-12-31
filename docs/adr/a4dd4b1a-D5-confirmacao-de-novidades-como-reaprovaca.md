# ADR: Confirmar novidades da rodada complementar como reaprovação

## Contexto
Novidades aditivas confirmadas precisam atualizar os documentos de decisão no modo congelado na primeira aprovação. Se entrar um repositório novo, ele precisa ser preparado e receber cards. Nos outros casos, a geração de cards fica sob demanda. O fluxo de reaprovação já faz exatamente isso, mas só a partir de `planning`.

## Decisão
Endpoint `POST …/technical/confirm {revision}`, aceito em `executing` e `prepare_failed` com pendência de confirmação. Ele aplica `apply_approval` aos repositórios afetados, move `approved_revision` para a revisão atual, passa o épico para `preparing` e chama `start_preparation`. O quadro e `write_adrs` não mudam.

## Consequências
- Reaproveita a preparação repositório a repositório, a geração `changed` para repositório novo e o tratamento de falha (`prepare_failed`, Tentar de novo, Publicar de novo).
- O épico aparece como preparando durante a atualização.
- Repete `update_adrs` em todos os repositórios afetados.

## Alternativas
- Job de atualização de ADRs que não muda o status: exige um caminho novo de falha.
- Devolver para planejamento: perde a aprovação.