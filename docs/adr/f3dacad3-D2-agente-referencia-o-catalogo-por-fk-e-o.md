# ADR: Referência do agente ao catálogo de modelos

## Contexto

Uma mudança no catálogo precisa alcançar os agentes vinculados, sem alterar execuções passadas.

## Decisão

`Agent.model_id` é uma FK anulável com `ondelete=RESTRICT`. `Agent.snapshot()` resolve o identificador e o grava como string em `model`. A relação é carregada de forma antecipada.

## Consequências

O protocolo com o runner não muda, e snapshots antigos continuam válidos. A exclusão de um modelo em uso exige limpar as referências antes, no serviço.

## Alternativas

- Manter o texto e validar contra o catálogo: mudanças no catálogo não alcançariam os agentes.
- `ondelete=SET NULL`: não incrementa a versão dos agentes.