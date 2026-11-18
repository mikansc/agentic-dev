# ADR: Protocolo backend↔runner v9

## Contexto
A entrega precisa de mensagens de clone, varredura sob demanda e estatísticas de repositório. A v8 já usa corte seco com `4426`.

## Decisão
Subir para a v9 com `CLONE_REQUEST`, `CLONE_PROGRESS`, `CLONE_RESULT`, `RUNNER_RESCAN` e `REPO_STATS`. Clientes com versão menor são fechados com `4426` e orientação de atualizar.

## Consequências
Runners v8 deixam de conectar até atualizar. Nenhuma credencial trafega nas mensagens novas.

## Alternativas
- Negociação de capacidades com compatibilidade v8: contraria a decisão do PRD e aumenta a matriz de testes.