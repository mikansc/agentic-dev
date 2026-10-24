# ADR-0002: Modo de permissão para agentes com escrita

**Status**: Accepted | **Date**: 2026-10-24 (accepted 2026-10-24) | **Feature**: [003-write-agent-permissions](spec.md) | **Corrige**: [ADR-0001](../002-agent-catalog/adr-0001-agent-catalog-readonly-runs.md), item "O `--permission-mode` não foi necessário"

## Context

O ADR-0001 só acrescentou flags ao comando padrão para *bloquear* edição em agentes sem escrita. Os agentes com escrita rodam `claude -p` sem modo de permissão. Em modo não interativo não há quem aprove, então toda edição e quase todo comando de shell são negados, e a execução termina como `success`. Isso foi visto em produção em 2026-10-24 e reproduzido em [research.md](research.md) R1.

## Decision

1. Para agentes com escrita, `{tool_flags}` passa a ser `--setting-sources project,local --permission-mode acceptEdits --allowedTools <lista fixa> --disallowedTools <publicação>`. A lista está em [contracts/runner-command.md](contracts/runner-command.md).
2. Os agentes sem escrita continuam exatamente como no ADR-0001.
3. O runner lê `result.permission_denials`:
   - em qualquer agente, registra o aviso `permission_denied`;
   - em agente com escrita, marca o passo como `failed`;
   - em qualquer falha, preserva `output` e `skills_called`.
4. Sem nova versão de protocolo e sem migração. Só entra um novo código de aviso.

## Consequences

- O FR-013a da 002 passa a ser cumprido. O fluxo `Doing` e as fases que geram artefatos voltam a funcionar.
- Os agentes com escrita ignoram as configurações de usuário do Claude Code: hooks, permissões e plugins pessoais. O comportamento fica previsível, mas quem depende delas precisa de um template próprio.
- A lista fixa limita quais programas o agente chama, mas não o que os scripts do projeto executados por `npm`/`uv` fazem. Esse risco é aceito, porque o projeto é do próprio desenvolvedor.
- Uma negação pequena derruba a execução. Isso é intencional (Q2 da spec): é preferível falhar visivelmente a avançar sem o trabalho feito.
- A lista e as flags dependem do CLI do Claude Code. O [quickstart](quickstart.md) tem um teste manual para repetir a cada atualização.
