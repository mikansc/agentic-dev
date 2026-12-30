# ADR: Cancelamento de rodada complementar por arquivamento

## Contexto
O usuário precisa desistir de uma rodada complementar sem perder a aprovação nem travar a conclusão do épico. A geração de cards para mudanças depende de a rodada de `seq` n fechar como revisão n.

## Decisão
Endpoint `POST …/technical/complement/cancel`. Ele cancela o turno ativo, se houver, e preenche `closed_at`, `cancelled_at` e `archived_at` na rodada. Uma mensagem de sistema registra o cancelamento na conversa. Nenhuma versão é criada e revisão e aprovação ficam como estavam.

## Consequências
- `max(seq)` das rodadas ativas não muda, então a próxima rodada reaproveita o número.
- O histórico continua consultável pelas linhas arquivadas.
- Recomeçar a partir de mensagens da rodada cancelada passa a ser recusado.

## Alternativas
- Fechar sem somar à revisão: quebra a geração para mudanças.
- Fechar somando à revisão: cria uma pendência vazia.
- Apagar a rodada: perde a auditoria.