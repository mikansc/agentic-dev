# ADR: list_ideas dos assistentes com várias situações, busca e total

## Contexto
Hoje a ferramenta `list_ideas` aceita uma situação (`Literal`), `limit` e `offset`, e repassa a resposta da API. Os RF-20 a RF-22 pedem busca, total e várias situações. O RNF-08 exige que os pedidos atuais continuem iguais. O RF-22 é uma premissa derivada (questão em aberto 2 do PRD).

## Decisão
- `status: IdeaStatus | list[IdeaStatus] | None`: uma situação única segue como hoje; uma lista vira parâmetro repetido.
- `q: str | None`, com as regras da busca na descrição do parâmetro.
- `total` e `project_total` chegam na resposta repassada, e a descrição da ferramenta passa a citá-los.

## Consequências
- As chamadas atuais geram a mesma requisição HTTP.
- O assistente consegue ver o que está em aberto num só pedido, já com o total.
- Situação desconhecida continua recusada pela validação do esquema.
- Reverter o RF-22 é só remover o caso de lista, sem tocar a API.

## Alternativas
- Aceitar só lista: quebraria quem envia uma situação como texto.
- Manter uma situação por vez: duas chamadas e soma de totais, diferente da tela.
- Ferramenta `search_ideas` separada: duplicaria a listagem.