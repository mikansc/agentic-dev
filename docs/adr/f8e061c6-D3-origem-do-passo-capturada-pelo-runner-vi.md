# ADR: Origem do passo (agente principal × subagente) no contrato do Runner

## Contexto
Os turnos de subagentes chegam misturados aos do agente principal em `usage.steps`. Por isso o estudo da #501 descartou 32 execuções e não conseguiu decompor o Review - Orquestrador. No stream-json do Claude Code, cada evento `assistant` traz `parent_tool_use_id`: nulo no agente principal, preenchido com o id da chamada que criou o subagente. O protocolo do Runner aceita campos aditivos sem subir a versão (ADR `0be1387e-D3`).

## Decisão
- O parser do Claude grava em cada passo `origin = 'main'` quando a chave existe e é nula, `'subagent'` quando há id e `None` quando a chave falta ou a leitura falha.
- `RunStep` ganha o campo opcional `origin`, tolerante a valores desconhecidos. A versão do protocolo continua 18.
- O agy não informa a origem.
- Não há numeração de delegações nem tipo de subagente.

## Consequências
- Runners atualizados passam a separar os turnos. Runners antigos e o agy produzem chamadas sem origem, exibidas como “origem não identificada”.
- Subagentes em paralelo são rotulados corretamente.
- Há dependência do campo do Claude Code, coberta por fixtures nos testes.

## Alternativas
- Ler as transcrições locais do Claude Code: fora da worktree, com risco de privacidade.
- Inferir pela janela entre `tool_use` e `tool_result` de `Task`: falha com subagentes em paralelo.
- Marca de origem no nível da chamada: redundante.

## Notas de implementação
- O parser sempre envia a chave `origin` (`null` quando desconhecida); o backend normaliza qualquer valor diferente de `main` e `subagent` para `null`, sem rejeitar `AGENT_RUN_FINISHED`. Contrato em `specs/020-claude-usage-dashboard/contracts/runner-protocol.md`.
- Chamada cortada no teto de 500 passos (`usage.truncated` com 500 passos) é tratada como origem não identificada, porque a origem dos passos descartados é desconhecida.
