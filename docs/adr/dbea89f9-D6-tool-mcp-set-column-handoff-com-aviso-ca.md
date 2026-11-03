# ADR: Tool MCP set_column_handoff

## Contexto
Os agentes MCP já mudam o avanço automático de uma coluna (`set_column_auto_advance`), mas não conseguem ler nem mudar o handoff dela (RF-14 a RF-17). Ligar "consome" na coluna `review` sem o PR writer como primeiro passo deixa o PR sem o corpo gerado a partir do handoff. Na UI isso dispara uma oferta. Pelo MCP, o PRD pede apenas um aviso.

## Decisão
Adicionar `set_column_handoff(project_id, column, produces?, consumes?, board_id?)`, que chama `PUT /boards/{b}/columns/{key}/handoff`. A ausência das duas flags é recusada localmente com `validacao`. O aviso sobre o PR writer é calculado no MCP a partir de `GET /boards/{b}/pipeline` e devolvido no campo `warning`. A tool não altera agentes.

## Consequências
- A superfície do MCP ganha uma tool de escrita, documentada nas `INSTRUCTIONS` e no README.
- A regra "review consome sem PR writer" existe em dois lugares: frontend (oferta) e MCP (aviso).
- Ligar `consumes` na review custa até duas leituras extras.

## Alternativas
- **Aviso calculado no backend** (`warnings` na resposta REST): fonte única da regra, mas muda o contrato só desta rota e a UI não o usaria.
- **Adicionar o PR writer automaticamente**: excluído pelo escopo do PRD.
- **Só estender `set_pipeline`**: obrigaria a reenviar os passos da coluna para mudar uma flag.