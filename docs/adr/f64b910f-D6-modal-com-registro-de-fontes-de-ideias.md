# ADR: Registro de fontes de ideias

## Contexto

A modal nasce com uma fonte, mas novas fontes não podem exigir redesenho. As próximas fontes ainda não são conhecidas.

## Decisão

Usar uma lista estática de fontes no frontend. Cada fonte tem sua tela e entrega o texto da ideia por `onImport(text)`.

## Consequências

Adicionar uma fonte é registrar uma entrada e sua tela. O vínculo com a origem continua fora do sistema, como aceito no PRD.

## Alternativas

- Tela de issues fixa na modal: menos código agora, com retrabalho na próxima fonte.
- Catálogo de fontes no backend: flexível, sem uso previsto.
- Contrato com metadados da origem: antecipa uma necessidade que o PRD deixou de fora.