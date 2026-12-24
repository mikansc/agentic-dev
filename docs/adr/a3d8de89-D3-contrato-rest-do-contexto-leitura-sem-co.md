# ADR: Contrato REST do contexto da ideia

## Contexto
O contexto precisa ser gerido pela web e pelo MCP com as mesmas regras (RNF-05). A ideia é relida por todos a cada `DISCOVER_UPDATED`. Hoje a guarda `check_refining` usa um único código para qualquer ideia fora de `refining`.

## Decisão
- Rotas por item: `PATCH /ideas/{id}`, `POST/GET/DELETE /ideas/{id}/files[/{file_id}]`, `POST/DELETE /ideas/{id}/links[/{link_id}]` e `POST /ideas/{id}/start`.
- O upload aceita vários arquivos e responde com a ideia e a lista de recusados.
- `IdeaRead` traz metadados, limites e `context_revision`, sem conteúdo.
- Códigos novos: `idea_already_started`, `idea_not_started`, `idea_changed`, `idea_context_limit`, `link_invalid`, `link_duplicate` e os códigos de recusa de arquivo.

## Consequências
- A leitura continua leve; o modal busca o conteúdo sob demanda.
- As mensagens distinguem «já iniciada», «ainda não iniciada» e «encerrada».
- O contrato documentado precisa refletir os códigos, conferidos pelos gates de documentação.

## Alternativas
- Conteúdo embutido no `GET` da ideia.
- Recurso único de contexto substituído por inteiro.
- 207 Multi-Status.