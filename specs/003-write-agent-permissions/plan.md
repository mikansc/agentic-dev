# Implementation Plan: Agentes com Escrita Conseguem Gravar no Repositório

**Branch**: `003-write-agent-permissions` | **Date**: 2026-10-24 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `/specs/003-write-agent-permissions/spec.md`

## Summary

Os agentes com "pode gravar no repositório" rodam `claude -p` sem modo de permissão, e por isso toda edição e quase todo comando são negados em silêncio. O runner passa a dar a eles:
- `--permission-mode acceptEdits`, que libera edições só dentro do repositório;
- uma lista fixa de comandos de shell em `--allowedTools`;
- negação explícita de publicação em `--disallowedTools`;
- `--setting-sources project,local`, para que hooks pessoais não quebrem as regras.

O runner também passa a ler `permission_denials` do resultado do Claude Code. Em qualquer agente, registra o aviso `permission_denied`. Em agentes com escrita, o passo falha, e a resposta continua preservada.

Os agentes sem escrita e os comandos personalizados não mudam. Não há migração nem nova versão de protocolo. Todas as escolhas foram verificadas com o CLI real ([research.md](research.md) R1–R5).

## Technical Context

**Language/Version**: Python 3.12+ (runner e backend), TypeScript 5.9 com React 19 (frontend)

**Primary Dependencies**:
- runner: Typer, websockets, rich e o Claude Code CLI 2.1.x (externo);
- backend: FastAPI e Pydantic v2;
- frontend: Styled Components.

**Storage**: PostgreSQL. Sem mudança de schema: `agent_runs.warnings` já é JSON.

**Testing**: pytest + mypy (runner e backend), vitest + tsc (frontend)

**Target Platform**: runner local (macOS/Linux) conectado por WSS ao backend no Render

**Project Type**: web app (backend + frontend) + CLI do runner

**Performance Goals**: N/A. Só muda o comando montado e o parse de um campo do evento final.

**Constraints**:
- o template padrão continua com `--` antes do prompt, porque as flags de ferramentas são variádicas;
- o comportamento dos agentes sem escrita não pode mudar (FR-005);
- as flags precisam existir no Claude Code instalado na máquina do desenvolvedor.

**Scale/Scope**:
- runner: ~4 arquivos (`executor.py`, `agent_output.py`, `cli.py` e testes);
- backend: 1 schema e 1 teste;
- frontend: 2 arquivos e 1 teste;
- docs: README e ADR.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Princípio | Avaliação | Status |
|-----------|-----------|--------|
| I. Control plane na nuvem e runner local | Toda a execução e todas as permissões ficam no runner local. Nenhuma conexão de entrada nova. | ✅ |
| II. Kanban reativo | Uma execução com negação vira `failed` e não dispara `auto_advance`, o que reforça o princípio: só avança o que de fato concluiu. | ✅ |
| III. Fases e spec-driven | Nenhuma mudança no ciclo de fases. Esta feature segue o fluxo spec → plan → tasks. | ✅ |
| IV. Stack | Só Python, TypeScript e Styled Components já existentes. Nenhuma dependência nova. | ✅ |
| V. Test-first e observabilidade | Testes para `render_command`, o parser e o executor, mais o contrato WS. A negação passa a ser visível no app, e o log em tempo real não muda. | ✅ |
| Governança (ADR para mudança no protocolo do runner) | Um código de aviso novo e o conteúdo de `{tool_flags}` estão registrados no [ADR-0002](adr-0002-write-agent-permissions.md). | ✅ |

**Pós-design**: reavaliado depois da Fase 1, sem violações. O ADR-0002 cobre a mudança de comportamento do runner.

## Project Structure

### Documentation (this feature)

```text
specs/003-write-agent-permissions/
├── spec.md
├── plan.md                              # este arquivo
├── research.md                          # R1–R8, com experimentos no CLI
├── data-model.md                        # sem migração; aviso novo e output em falha
├── quickstart.md                        # testes, verificação do CLI e cenários manuais
├── adr-0002-write-agent-permissions.md
├── contracts/
│   ├── runner-command.md                # {tool_flags}, lista ALLOW/DENY, regras de resultado
│   └── ws-protocol.md                   # aviso permission_denied em AGENT_RUN_FINISHED
├── checklists/requirements.md
└── tasks.md                             # /speckit-tasks (ainda não criado)
```

### Source Code (repository root)

```text
runner/
├── agentic_runner/
│   ├── executor.py            # WRITE_TOOL_FLAGS (ALLOW/DENY), render_command, falha por negação, output em falha
│   ├── cli.py                 # ajuda de --agent-command (FR-012)
│   └── tools/agent_output.py  # coleta de result.permission_denials e formatação do aviso
└── tests/
    ├── test_executor.py
    └── test_agent_output.py

backend/
├── app/schemas/agents.py      # RunWarning.code: + "permission_denied"
├── app/models/agent.py        # comentário dos códigos de aviso
└── tests/test_websocket_protocol.py

frontend/
├── src/types/api.ts                          # RunWarning.code: + 'permission_denied'
└── src/components/runs/
    ├── AgentRunList.tsx                      # WARNING_TEXT.permission_denied
    └── AgentRunList.test.tsx

README.md                      # seção do comando padrão: permissões por tipo de agente e lista fixa
```

**Structure Decision**: Usa a estrutura existente de três projetos (`runner/`, `backend/`, `frontend/`). A maior parte da mudança fica no runner, que é onde o comando é montado e o resultado é lido. Backend e frontend só ganham o código de aviso novo.

## Implementation Notes

1. **`executor.py`**:
   - Criar `WRITE_ALLOWED_COMMANDS` e `WRITE_DENIED_RULES` como tuplas.
   - `WRITE_TOOL_FLAGS` é montado com `shlex.join`, com um argumento por regra e as duas formas, `Bash(p)` e `Bash(p *)`.
   - `render_command` escolhe `WRITE_TOOL_FLAGS` ou `READ_ONLY_TOOL_FLAGS`.
2. **`executor.py` (`_run_agent` / `_run_step`)**:
   - O parser precisa sobreviver à falha. Uma opção é `_run_agent` devolver o parser e lançar `AgentFailed` com o parser anexado, para que `_run_step` preencha `output` e `skills_called` antes de marcar `failed`.
   - Depois do agente, `_run_step` acrescenta o aviso `permission_denied` quando houver negações. Se o passo tem `can_write`, lança a falha com a mensagem do contrato.
   - A ordem com o WorkspaceGuard não muda: a restauração acontece no `finally`, antes da avaliação.
3. **`agent_output.py`**:
   - `permission_denials: list[dict]` vem do evento `result`.
   - `format_denials(denials, repo_path)` devolve o `detail`, com no máximo 20 itens e cada alvo truncado em 200 caracteres.
4. **Docs**: atualizar a ajuda de `--agent-command` e o parágrafo do comando padrão no README, com a tabela do contrato.

## Complexity Tracking

Sem violações da constituição.
