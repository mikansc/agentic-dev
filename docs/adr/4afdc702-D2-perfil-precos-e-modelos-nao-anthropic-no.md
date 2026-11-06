# ADR: Vínculo de perfil e preços no catálogo de modelos

## Contexto
O catálogo só tem modelos Claude. O `identifier` já é texto livre e único, e o agente referencia o modelo por FK.

## Decisão
Adicionar `provider_profile_id`, `input_price_per_mtok` e `output_price_per_mtok` (todos opcionais) a `model_catalog`. Manter `harness='claude'` e a unicidade de `identifier`. Liberar o cadastro de qualquer `identifier`.

## Consequências
- O agente não ganha campo novo; o perfil vem do modelo.
- Um mesmo modelo não pode ser listado em dois provedores sem alias.

## Alternativas
- Perfil por agente: fora de escopo.
- Novo `harness` por provedor: sem consumidor no runner.
- `identifier` de exibição separado do valor do `--model`: adiado.