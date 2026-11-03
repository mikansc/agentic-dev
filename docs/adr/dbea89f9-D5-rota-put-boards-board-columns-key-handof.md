# ADR: Rota dedicada para o handoff de uma coluna

## Contexto
As flags `handoff_produces` e `handoff_consumes` de uma coluna (feature 027) hoje só mudam pelo `PUT /boards/{board_id}/columns`. Essa rota substitui a lista inteira de colunas e exige `expected_version`. O MCP precisa ligar e desligar o handoff de uma única coluna (RF-11 a RF-14) sem reescrever as outras nem disputar versão. Já existe um precedente: `PUT /boards/{board_id}/columns/{key}/auto-advance`.

## Decisão
Criar `PUT /boards/{board_id}/columns/{key}/handoff`, com corpo `{"handoff_produces"?: bool, "handoff_consumes"?: bool}` (ao menos um, `extra=forbid`) e resposta `BoardColumnsRead`. O serviço aplica só os campos enviados à coluna ativa `key`. Valida o estado resultante com os códigos de `_column_errors` (`column_handoff_initial`, `column_handoff_requires_agents`) e responde 422 `columns_invalid`. Depois incrementa `columns_version` e emite `BOARDS_UPDATED`.

## Consequências
- O contrato REST ganha um endpoint. O PUT de colunas continua sendo o caminho da UI.
- As regras de handoff passam a valer em dois pontos de entrada e devem viver num helper compartilhado, para não divergir.
- Uma mudança via essa rota invalida a versão vista por um editor aberto, que recarrega com o aviso de conflito que já existe.

## Alternativas
- **PATCH**: semanticamente mais preciso, mas quebra a simetria com `/auto-advance`.
- **Reaproveitar `PUT /columns` no MCP**: exige ler e reenviar todas as colunas com `expected_version`. Com isso, o MCP sujeita outras colunas a conflitos e corridas.
- **Estender `/auto-advance` para um PATCH genérico de coluna**: mudaria um contrato existente usado pelo MCP.