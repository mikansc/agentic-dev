# Implementation Plan: Handoff entre colunas do Kanban

**Branch**: `027-kanban-column-handoff` | **Date**: 2026-10-30 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `/specs/027-kanban-column-handoff/spec.md`

## Summary

Hoje as colunas do Kanban não conversam. A saída de um agente só chega ao seguinte dentro da mesma coluna. Esta feature deixa cada coluna declarar se **produz** e se **consome** um handoff estruturado, com resumo, decisões, pendências e riscos.

Abordagem técnica:

- **Produção**: o runner injeta uma instrução fixa no último agente da coluna produtora, extrai o bloco `<handoff>{json}</handoff>` e valida. Um bloco inválido falha o passo.
- **Gravação**: o backend revalida o handoff e grava uma versão imutável em `card_handoffs` quando o job termina com sucesso.
- **Consumo**: ao enviar o job de uma coluna consumidora, o backend anexa a versão mais recente da última coluna produtora, e o runner a renderiza só no prompt do passo 0. Sem handoff, o backend não envia o job e o card falha.
- **Edição humana**: gera uma nova versão. Ela é exposta na aba Handoff do card e no MCP.
- **PR writer**: um preset de agente "PR writer" usa o handoff na review para reescrever o corpo do PR.
- **Protocolo**: sobe para v5 (ADR-0017).

Detalhes em [research.md](research.md).

## Technical Context

**Language/Version**: Python 3.12 (backend, runner, mcp-server); TypeScript strict + React 19 (frontend)

**Primary Dependencies**:

- backend: FastAPI, SQLAlchemy 2.0 async, Alembic, Pydantic v2;
- frontend: TanStack Query, Styled Components;
- MCP Python SDK;
- runner: Typer/websockets. O runner usa só stdlib para validar (`json`, `re`), sem dependência nova.

**Storage**: PostgreSQL (produção), SQLite/aiosqlite (testes). Migração `0014_card_handoffs`, com tabela nova e colunas novas em `board_columns` e `agent_runs`.

**Testing**: pytest (backend, runner, mcp-server); Vitest + Testing Library (frontend)

**Target Platform**: plano de controle na nuvem + runner local (macOS/Linux)

**Project Type**: aplicação web (backend + frontend), com runner CLI e servidor MCP

**Performance Goals**: a consulta de consumo é uma query indexada por envio, sem impacto perceptível no tempo de envio. A aba Handoff carrega em uma requisição.

**Constraints**:

- o prompt do passo 0 é limitado por `MAX_CHAIN_CHARS` (100 000);
- as versões são imutáveis;
- nenhum comportamento muda em colunas sem flags.

**Scale/Scope**: dezenas de versões por card no pior caso. São 4 pacotes (backend, runner, frontend e mcp-server), 1 migração e 1 bump de protocolo.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Princípio | Como o plano atende | Status |
|---|---|---|
| I. Cloud Control Plane & Local Runner | O handoff é gerado pelo agente no runner e viaja pelo WebSocket já aberto pelo runner. A nuvem não inicia nenhuma conexão. O conteúdo é texto, sem execução nova. | ✅ |
| II. Event-Driven Reactive Kanban | Mover um card continua disparando os agentes da coluna. A checagem de consumo fica no envio e não muda a reação ao move. O auto-avanço roda depois de gravar o handoff, então a coluna seguinte já o recebe. | ✅ |
| III. Delivery Phasing | Não muda as fases nem as entregas. O handoff é só de cards (os jobs de fase e de Discover ficam fora). | ✅ |
| IV. Stack | Pydantic v2 no backend, Styled Components no frontend, stdlib no runner. Nenhuma biblioteca nova. | ✅ |
| V. Test-First & Observability | Testes pytest para as mensagens v5, os endpoints de handoff, a validação de colunas, a migração e o executor. O evento `CARD_HANDOFF` atualiza a UI em tempo real. Os erros e os warnings aparecem no run. | ✅ |
| Governance (ADR) | O schema e o protocolo estão em [ADR-0017](adr-0017-kanban-column-handoff.md). | ✅ |

**Re-check pós-design**: ✅. Os contratos e o data model não introduzem violação, e o Complexity Tracking não é necessário.

## Project Structure

### Documentation (this feature)

```text
specs/027-kanban-column-handoff/
├── spec.md
├── plan.md                         # este arquivo
├── research.md                     # R1–R16
├── data-model.md
├── adr-0017-kanban-column-handoff.md
├── quickstart.md
├── contracts/
│   ├── runner-protocol.md          # v5
│   ├── rest-api.md                 # colunas, handoffs, preset, evento CARD_HANDOFF
│   ├── mcp-tools.md                # get_card_handoff, update_card_handoff
│   └── ui.md
├── checklists/requirements.md
└── tasks.md                        # /speckit-tasks
```

### Source Code (repository root)

```text
backend/
├── alembic/versions/0014_card_handoffs.py        # NOVO (down_revision = "0013")
├── app/models/
│   ├── handoff.py                                # NOVO: CardHandoff
│   ├── board.py                                  # BoardColumn.handoff_produces / handoff_consumes
│   ├── agent.py                                  # AgentRun.produced_handoff / consumed_handoff_id
│   └── enums.py                                  # HandoffOrigin
├── app/schemas/
│   ├── handoff.py                                # NOVO: HandoffContent, CardHandoffRead, CardHandoffsRead, CardHandoffCreate
│   ├── board.py                                  # flags em BoardColumnRead/Write
│   ├── agents.py                                 # AgentRunRead.consumed_handoff; RunWarning handoff_truncated
│   └── ws_messages.py                            # v5: DispatchHandoff, JobDispatch.*, AgentRunFinished.handoff, CardHandoffEvent
├── app/services/
│   ├── handoffs.py                               # NOVO: latest_for_dispatch, create_version, list_for_card
│   ├── agent_presets.py                          # NOVO: PR_WRITER + ensure_preset
│   ├── boards.py                                 # validação em _column_errors e update_board_pipeline
│   └── orchestrator.py                           # checagem em _dispatch_card_job; produced_handoff em
│                                                 #   handle_agent_run_finished; versão em handle_job_finished
├── app/api/v1/
│   ├── cards.py                                  # GET/POST /cards/{id}/handoffs, GET …/{column_key}/{version}
│   └── agents.py                                 # POST /projects/{id}/agents/presets/pr-writer
└── tests/
    ├── test_handoff_schema.py                    # casos compartilhados (fixtures/handoff_cases.json)
    ├── test_card_handoffs.py                     # REST: listar, criar, 409, 422, versões
    ├── test_handoff_dispatch.py                  # consumo, indisponível, produção, auto-avanço, restart
    ├── test_board_columns_handoff.py             # validação de colunas e pipeline
    ├── test_ws_protocol_v5.py                    # recusa v5, mensagens novas
    └── test_migration_0014.py

runner/
├── agentic_runner/
│   ├── handoff.py                                # NOVO: extract_handoff, render_handoff, HANDOFF_INSTRUCTION
│   ├── executor.py                               # build_card_prompt, _run_step (último passo), truncate_section
│   └── client.py                                 # PROTOCOL_VERSION = 5
└── tests/
    ├── test_handoff.py                           # extração/validação com os mesmos casos
    └── test_executor_handoff.py                  # prompt do passo 0 e do último, falha, truncamento

frontend/src/
├── components/runs/CardHandoff.tsx (+ .test.tsx) # NOVO: aba Handoff, editor, versões
├── components/terminal/LogViewer.tsx             # nova aba
├── components/runs/AgentRunList.tsx              # "Recebeu handoff de …"
├── components/boards/BoardColumnsEditor.tsx      # toggles + oferta do PR writer
├── hooks/useBoardColumnsAutosave.ts              # flags no payload
├── services/api.ts, types/api.ts                 # endpoints e tipos novos
└── (handler WS)                                  # CARD_HANDOFF → invalidar query do card

mcp-server/
├── agentic_mcp/tools/kanban.py                   # get_card_handoff, update_card_handoff
├── agentic_mcp/server.py                         # frase nas instruções
└── tests/                                        # tools novas com cliente fake
```

**Structure Decision**: a feature segue a estrutura atual de quatro pacotes. O handoff ganha um módulo próprio em cada camada: `models/handoff.py`, `services/handoffs.py` e `runner/agentic_runner/handoff.py`. Assim o `orchestrator.py` e o `executor.py` só chamam as funções novas, sem acumular regras.

## Sequência de implementação

1. **Base** (bloqueia o resto):
   - migração 0014 e modelos;
   - `HandoffContent` e os casos compartilhados;
   - mensagens v5 nos dois lados.
2. **US2, configuração**: flags e validação em colunas e pipeline; toggles no editor.
3. **US1, produção e consumo**:
   - `runner/handoff.py` e o executor;
   - no orchestrator: checagem no envio, `produced_handoff` e criação da versão no `JOB_FINISHED` antes do auto-avanço.
4. **US4 e US5**: o caso indisponível e o ciclo de vida, cobertos por testes do orchestrator. Quase sem código além do passo 3.
5. **US3, UI**: endpoints GET/POST, evento `CARD_HANDOFF`, `CardHandoff.tsx` e a linha no `AgentRunList`.
6. **US6, MCP**: as duas tools.
7. **US7, PR writer**: preset, endpoint e oferta no editor de colunas.
8. **Fechamento**: quickstart manual, README do runner (protocolo 5), graphify e PR para `main`.

## Riscos e dependências

| Risco | Mitigação |
|---|---|
| A 025 (worktrees) ainda não foi implementada e também mexe no `executor.py` e no protocolo. | A 027 entra antes (decisão de 2026-10-30) com v5 e `0014`; a 025 renumera para v5 e `0014` e faz rebase sobre a 027. Se a ordem mudar, o número do protocolo e o `down_revision` mudam (R13 e R14). |
| Colisão de migração: a 025 planeja `0013`, mas a 026 já a usou e a 027 usa a seguinte. | A 025 deve ser renumerada para `0015`. A tarefa de migração da 027 confere `alembic heads` antes de criar a `0014`. |
| Agentes que não emitem o bloco quebram colunas produtoras. | Os flags vêm desligados, a instrução é fixa e traz um exemplo, e o erro `Invalid handoff: <motivo>` é claro. |
| O PR writer precisa de `can_write` para usar `gh`. | O prompt proíbe alterar arquivos. Um preset criado sob demanda deixa o usuário revisar o agente antes de usar. |
| Os validadores do runner e do backend podem divergir. | Os mesmos casos de teste em JSON rodam nos dois pacotes. |

## Complexity Tracking

Nenhuma violação da constituição.
