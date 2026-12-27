# ADR: Upload de arquivos de contexto em JSON

## Contexto
O backend não recebe upload em lugar nenhum. A mesma operação precisa servir a web e os assistentes do MCP, que trabalham com texto. Só Markdown é aceito, até 200 mil caracteres por ideia.

## Decisão
- `POST /ideas/{id}/files` recebe `{files: [{name, content}]}` em JSON.
- A web decodifica UTF-8 em modo estrito e pré-valida; o servidor revalida tudo, remove o BOM e conta caracteres em code points.
- O schema limita a 20 itens e a 1 milhão de caracteres por item, como proteção.

## Consequências
- Um contrato só para web e MCP, sem dependência nova.
- Arquivos que não são UTF-8 são recusados como ilegíveis.
- O frontend precisa contar caracteres do mesmo jeito que o servidor.

## Alternativas
- Multipart com `python-multipart`.
- Base64 no JSON.