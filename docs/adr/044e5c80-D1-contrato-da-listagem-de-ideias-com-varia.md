# ADR: Situações, busca e total em GET /projects/{project_id}/ideas

## Contexto
A lista de ideias do Discover (`GET /api/v1/projects/{project_id}/ideas`) aceita hoje:
- uma situação (`status`);
- `limit` (1–100, padrão 50) e `offset`.

A resposta é `IdeaPage { items, next_offset }`.

O PRD pede para a tela e para os assistentes:
- várias situações;
- busca por título;
- total (RF-02, RF-04, RF-07, RF-20 a RF-22).

Os pedidos atuais não podem mudar (RNF-08). O repositório já envia listas de situação como parâmetro repetido (`agent_calls`, `usage`) e já devolve `total` em `ArchivedCardPage`.

## Decisão
- Ampliar a rota existente:
  - `status`: zero ou mais valores repetidos entre `awaiting`, `refining`, `closed` e `discarded`. Nenhum valor ou os quatro valem como sem filtro; valor desconhecido dá 422.
  - `q`: espaços nas pontas são removidos e vazio vale como sem filtro. Encontra qualquer trecho do título sem diferenciar acentos e maiúsculas (ADR da busca compartilhada), sem limite de tamanho.
  - `limit` e `offset` não mudam.
- A resposta passa a ser `IdeaPage { items, total, project_total, next_offset }`. `total` conta as ideias que atendem aos filtros.
- Ficam iguais:
  - o filtro base `project_id` + `kind = product`;
  - a ordem `updated_at DESC, id`;
  - o acesso.
- Itens e contagem usam a mesma lista de condições no serviço.

## Consequências
- `?status=refining&limit=10&offset=20` devolve a mesma resposta de antes, com os campos novos.
- Os assistentes e a tela recebem o total sem chamada extra.
- Cada página roda a consulta dos itens (`limit + 1`) e uma contagem.
- As conversas técnicas continuam fora da lista e do total.

## Alternativas
- Rota nova de busca: duplicaria o contrato e a ferramenta dos assistentes.
- `status` separado por vírgula na API: perderia a validação de enum do FastAPI e o padrão de `agent_calls`.
- `POST` de busca: foge do padrão de leitura do resto da API.