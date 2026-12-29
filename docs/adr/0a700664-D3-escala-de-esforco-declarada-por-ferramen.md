# ADR: Escala de esforço por tipo de execução

## Contexto
Hoje todas as ferramentas CLI compartilham `CLI_EFFORT_LEVELS` (`low, medium, high, xhigh, max`). O Codex usa outra escala em `model_reasoning_effort` (`none, minimal, low, medium, high, xhigh`, conforme o modelo), e o PRD decidiu que a pessoa escolhe exatamente o que será executado.

## Decisão
Cada `HarnessSpec`, no backend, e cada adaptador, no Runner, declara a sua escala ordenada. `EffortLevel` ganha `none` e `minimal`. As validações de catálogo e de agente usam a escala do tipo de execução do modelo.

## Consequências
- O contrato da API aceita dois valores novos de esforço (aditivo). Não há migração: as colunas são `String(20)` e JSON.
- A UI ordena e rotula os níveis pelo registro.
- Trocar a ferramenta de um agente pode limpar o esforço, como o PRD já prevê.
- A lista do Codex precisa ser validada contra a versão instalada.

## Alternativas
- **Mapeamento da escala comum:** a pessoa não veria o nível real e o `max` não teria equivalente. Rejeitada.
- **Esforço livre (texto):** sem validação nem ordem. Rejeitada.