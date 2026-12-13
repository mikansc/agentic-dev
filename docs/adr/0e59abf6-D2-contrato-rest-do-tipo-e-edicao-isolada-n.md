# ADR: contrato REST do tipo e edição isolada no PATCH de card

## Contexto
RF-02, RF-06, RF-07, RF-09, RF-10 e RF-15 pedem tipo na criação, leitura e edição em qualquer coluna/status, inclusive em card arquivado via REST/MCP. O `PATCH /cards/{id}` atual edita título, descrição e vínculo de épico e chama `ensure_editable`, que exige card não arquivado, no Backlog e sem job ativo. O formulário de edição do Backlog deve salvar o tipo junto dos demais campos, e o MCP deve fazer o mesmo em uma chamada.

## Decisão
- `TaskCardCreate`: `type: CardType = CardType.TASK`; omitido, o card nasce Tarefa.
- `TaskCardRead`: `type: CardType`; board, listas de épico, leitura por id/chave e `CARD_UPDATED` o devolvem.
- `TaskCardUpdate`: `type: CardType | None = None`; nulo, vazio ou desconhecido é 422, e `extra=forbid` recusa nomes alternativos.
- Regra em `cards.update_card`:
  - payload só com `type`: pula `ensure_editable` e permite qualquer coluna e qualquer status, inclusive job em execução; em card `is_archived`, pula também a checagem de épico arquivado; em card não arquivado, mantém `ensure_card_active`.
  - payload com `type` e outro campo: exige `ensure_card_active` e `ensure_editable`; valida tudo antes de mutar e, fora disso, responde 409 sem aplicar nenhum campo.
  - payload sem `type`: comportamento atual inalterado.
- A operação emite `CARD_UPDATED` com o card completo e não chama nenhuma ação de orquestração.
- A interface web não cria caminho para card arquivado: o seletor do drawer só aparece em card não arquivado e o Board não lista arquivados.

## Consequências
- A edição do formulário do Backlog é atômica e em uma só chamada; o drawer usa a mesma rota.
- `PATCH /cards/{id}` deixa de ser estritamente só Backlog: passa a ter uma exceção documentada para `type` sozinho.
- Cards de épicos arquivados continuam read-only; a exceção cobre o card arquivado, como pede US-05.
- O contrato REST e o MCP ficam alinhados sem duplicar caminhos de edição.

## Alternativas
- Endpoint dedicado `PATCH /cards/{id}/type`: rejeitado; o formulário do Backlog precisaria de duas chamadas não atômicas e o MCP de um segundo caminho para o mesmo campo.
- Manter `PATCH /cards/{id}` sem `type` e criar endpoint separado apenas para o drawer: rejeitado; duplica a semântica de edição e quebra RF-06.
- Exigir sempre card no Backlog e idle: rejeitado; viola RF-07 e US-05.
- Rejeitar `type` combinado com outros campos em qualquer caso: rejeitado; o formulário de edição do Backlog deve permitir salvar título e tipo juntos.