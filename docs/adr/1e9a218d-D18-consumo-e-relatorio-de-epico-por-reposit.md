# ADR: Consumo e relatório de épico por repositório

## Contexto
`usage_records` guarda projeto e épico, mas não repositório; o relatório de épico e seu snapshot congelado também não têm repositório. O PRD pede totais consolidados mais filtro e quebra por repositório, com o planejamento no nível do projeto (RF-23), e snapshots íntegros (RNF-03).

## Decisão
- `usage_records.repository_id` gravado nas execuções de card e nulo para Discover, Técnico, geração de cards e normalizações sem card (nível do projeto). A migração preenche as execuções de card com o vínculo legado.
- Filtro `repository_id` (id ou `none`) e `by_repository` no resumo, nas chamadas e no consumo do épico; `EpicProgress.by_repository`.
- Relatório com repositório por card e seção por repositório. `SNAPSHOT_SCHEMA_VERSION = 3` congela os rótulos; v1 e v2 continuam legíveis.

## Consequências
- O custo por repositório sobrevive à exclusão de cards.
- O Consumo mostra o rótulo atual, e o relatório arquivado, o rótulo do momento do arquivamento.

## Alternativas
- Derivar o repositório por junção com o card: perde-se com a exclusão do card.
- Ratear o planejamento entre repositórios: rateio arbitrário.