# ADR: Níveis de esforço no registry de harnesses

## Contexto
O catálogo de modelos precisa saber quais níveis cada harness CLI aceita, e a API já expõe metadados de harness de forma dinâmica. Não existe hoje fonte declarativa para esforço.

## Decisão
Adicionar `effort_levels` ao `HarnessSpec`, com os cinco níveis para `claude` e `agy` e lista vazia para `litellm`; expor o campo em `HarnessRead` e em `GET /harnesses`. A ordem da tupla é a ordem canônica de exibição e persistência.

## Consequências
Frontend, backend e runner passam a ter uma referência explícita; adicionar um nível exige alterar o registry e o runner. O contrato é aditivo e não quebra clientes existentes.

## Alternativas
Texto livre por modelo, rejeitado por RNF-03/RNF-05; lista configurável em banco, rejeitada por exigir validação, seed e versionamento próprios.