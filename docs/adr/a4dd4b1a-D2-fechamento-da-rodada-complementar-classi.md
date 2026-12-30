# ADR: Classificação do fechamento da rodada complementar

## Contexto
A rodada complementar deve preservar a aprovação quando é só aditiva. Por governança, mudanças em decisões já aprovadas precisam de reaprovação. O agente também pode encerrar sem propor nada.

## Decisão
No fechamento, comparar o envelope com o conjunto aprovado (decisões com versão em rodada `seq <= approved_revision`):
- **Só novas, ou mudanças apenas em pendentes:** a rodada fecha, a revisão soma 1 e a aprovação é preservada.
- **Tocou ou removeu decisão aprovada:** as chaves são marcadas com `changed_in_round_seq`, a aprovação é invalidada e o épico volta a `planning`.
- **Envelope vazio:** a rodada continua aberta, a revisão não muda e uma mensagem informa que não há novidade.

## Consequências
- Reaproveita o diff e o selo de "alterada nesta rodada" que já existem.
- `apply_decisions` passa a devolver um desfecho em vez de só erro ou nada.
- O chat precisa exibir o desfecho vazio.

## Alternativas
- Rejeitar o envelope que mexe em decisão aprovada.
- Fechar a rodada vazia.
- Tratar o vazio como falha.