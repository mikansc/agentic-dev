# ADR: Protocolo 12 com esforço aditivo e mínimo 9

## Contexto
O esforço precisa chegar ao runner no mesmo caminho do modelo. Runners antigos não conhecem o campo e não podem ser derrubados.

## Decisão
Adicionar `effort` a `StepSpec` e ao snapshot persistido, enviar em `JOB_DISPATCH`, `EPIC_DISPATCH` e `DISCOVER_DISPATCH`, subir `RUNNER_PROTOCOL_VERSION`/`PROTOCOL_VERSION` para 12 e manter o mínimo em 9. Runners anteriores ignoram a chave.

## Consequências
A plataforma detecta runner antigo pelo protocolo já registrado, sem chamada extra. Runners 9 a 11 continuam conectando e executam com o padrão da CLI.

## Alternativas
Manter o protocolo em 11 e inferir pela ausência do campo, que é ambíguo; exigir mínimo 12, que derrubaria runners existentes.