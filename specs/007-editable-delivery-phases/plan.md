# Implementation Plan: Fases de Entrega Editáveis

**Branch**: `007-editable-delivery-phases` | **Date**: 2026-10-25 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `/specs/007-editable-delivery-phases/spec.md`

## Summary

As fases de entrega deixam de ser um enum fixo e passam a ser configuráveis por projeto, na aba "Fases da entrega" da tela de Pipelines.

- **Modelo**:
  - Cada fase tem um `key` imutável, que é o que as tabelas existentes já guardam, e um `name` editável.
  - "Lista de Tarefas" e "Execução" só podem ser renomeadas e ficam sempre no fim.
- **Edição**:
  - substitui a lista inteira, de forma atômica;
  - só é aceita sem entregas ativas, com lock da linha do projeto e controle por versão;
  - avisa os clientes por `PHASES_UPDATED`.
- **Arquivamento**:
  - passa a ser permanente: `unarchive` sempre responde 409, e a permissão é removida;
  - grava na mesma transação um snapshot JSON completo do relatório, que passa a ser a fonte do relatório exibido;
  - entregas já arquivadas recebem o snapshot por um backfill idempotente na subida do app.

São uma migração (`0004`), uma mudança aditiva no protocolo do runner (`phase_name`) e uma emenda ao Princípio III da constituição.

## Technical Context

**Language/Version**: Python 3.12+ (backend e runner), TypeScript 5.9 com React 19 (frontend)

**Primary Dependencies**:
- backend: FastAPI, SQLAlchemy 2.0 async, Alembic e Pydantic v2;
- frontend: React Query e Styled Components;
- runner: Typer e websockets.

Nenhuma dependência nova.

**Storage**: PostgreSQL (SQLite nos testes). A migração `0004` cria a tabela `delivery_phases` e adiciona `projects.phases_version` e `deliveries.report_snapshot` (JSONB).

**Testing**: pytest + mypy (backend e runner), vitest + tsc (frontend)

**Target Platform**: backend no Render (uma instância), frontend servido pelo backend, navegador desktop

**Project Type**: web app (backend + frontend) + runner local. O runner tem uma mudança mínima.

**Performance Goals**:
- salvar fases em menos de 1 s (o usuário completa a tarefa em menos de 1 min, SC-001);
- `PHASES_UPDATED` em até 2 s (SC-007);
- relatório de entrega arquivada lido do snapshot, com uma consulta, mais rápido que hoje (SC-004 da 004).

**Constraints**:
- bloqueio por entregas ativas aplicado no servidor e sem corrida com a criação de entrega (FR-012/014);
- snapshot gravado atomicamente com o arquivamento e nunca alterado (FR-020/021);
- histórico de fases removidas preservado (FR-026);
- compatibilidade com runners antigos;
- migração apenas aditiva, sem reescrever dados.

**Scale/Scope**:
- backend: 1 modelo novo (`models/delivery_phase.py`), 1 serviço novo (`services/delivery_phases.py`), 1 rota nova (`api/v1/phases.py`), a migração `0004` e cerca de 12 arquivos alterados, porque o enum `DeliveryPhase` é usado em cerca de 70 pontos;
- runner: 1 arquivo;
- frontend: 1 componente e 1 hook novos, cerca de 9 alterados;
- testes: 1 arquivo novo e 4 alterados.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Princípio | Avaliação | Status |
|-----------|-----------|--------|
| I. Control plane na nuvem e runner local | Tudo acontece no control plane. O runner recebe só um campo opcional novo em `STAGE_DISPATCH` e nenhuma conexão de entrada. | ✅ |
| II. Kanban reativo | Colunas, `auto_advance` e o arquivamento de cards em Production não mudam. "Execução" pode ser renomeada, mas continua sendo o Kanban. | ✅ |
| III. Fases e spec-driven | Conforme a constituição **v1.1.0** (emendada em 2026-10-25, [research](research.md) R11): as fases de refinamento são configuráveis por projeto; Task Breakdown e Execution são obrigatórias, no fim e só renomeáveis; a configuração fica congelada com entregas ativas; arquivadas mantêm o relatório do ciclo que percorreram. | ✅ |
| IV. Stack | FastAPI, SQLAlchemy async, Alembic, Pydantic v2, React 19 e Styled Components, sem Tailwind. O JSONB vem via `JSONType`, que já existe. | ✅ |
| V. Test-first e observabilidade | pytest para `GET/PUT /phases`, o bloqueio, a corrida, o snapshot, o backfill, o `unarchive` 409, `PHASES_UPDATED` e `STAGE_DISPATCH`. Os eventos em tempo real cobrem a edição de fases. Tipagem estrita mantida (o enum vira `str` com validação no serviço). | ✅ |
| Governança (ADR para schema e protocolo) | O [ADR-0005](adr-0005-editable-delivery-phases.md) cobre o schema, o protocolo do runner, o fim do desarquivamento e a emenda constitucional. | ✅ |

**Pós-design**: reavaliado depois da Fase 1 e da emenda ao Princípio III (v1.1.0), sem violações.

## Project Structure

### Documentation (this feature)

```text
specs/007-editable-delivery-phases/
├── spec.md
├── plan.md                                  # este arquivo
├── research.md                              # R1–R11
├── data-model.md                            # delivery_phases, snapshot, transições, consultas afetadas
├── quickstart.md                            # testes e cenários manuais
├── adr-0005-editable-delivery-phases.md
├── contracts/
│   ├── rest-api.md                          # /phases, pipeline, report, unarchive 409, erros
│   └── ws-protocol.md                       # PHASES_UPDATED, STAGE_DISPATCH.phase_name
├── checklists/requirements.md
└── tasks.md                                 # /speckit-tasks (ainda não criado)
```

### Source Code (repository root)

```text
backend/
├── alembic/versions/0004_editable_delivery_phases.py  # novo: tabela + seed por projeto + 2 colunas
├── app/
│   ├── core/permissions.py            # remove DELIVERY_UNARCHIVE
│   ├── models/
│   │   ├── enums.py                   # remove DeliveryPhase/REFINEMENT_PHASES; TASK_BREAKDOWN, EXECUTION, DEFAULT_PHASES
│   │   ├── delivery_phase.py          # novo: DeliveryPhaseConfig (tabela delivery_phases)
│   │   ├── delivery.py                # phase: str; report_snapshot
│   │   ├── delivery_archive.py        # phase: str
│   │   ├── project.py                 # phases_version; relationship phases
│   │   └── __init__.py
│   ├── schemas/
│   │   ├── phases.py                  # novo: PhaseRead, PhaseConfigRead, PhaseConfigUpdate
│   │   ├── stage_config.py            # PipelineRead.phases como lista; chaves str
│   │   ├── delivery.py                # phase: str, phase_name
│   │   ├── delivery_report.py         # name/position/target_name/phase_name; SNAPSHOT_SCHEMAS
│   │   ├── agents.py                  # Usage.target_name
│   │   └── ws_messages.py             # phase: str; StageDispatch.phase_name; PhasesUpdatedEvent
│   ├── services/
│   │   ├── delivery_phases.py         # novo: list/get_ordered, next_phase, replace_phases (lock, versão, validação)
│   │   ├── projects.py                # seed no create; get/update_pipeline com fases do projeto
│   │   ├── deliveries.py              # create com lock + primeira fase; advance via next_phase
│   │   ├── delivery_archive.py        # snapshot no archive; remove unarchive; backfill_report_snapshots
│   │   ├── delivery_report.py         # fases do projeto; nomes no relatório; leitura do snapshot
│   │   ├── orchestrator.py            # STAGE_DISPATCH com phase_name e context por nome
│   │   ├── agents.py                  # ordem e nome das usages pelo projeto
│   │   └── errors.py                  # PhasesLockedError, PhasesChangedError, ArchivePermanentError
│   ├── api/v1/
│   │   ├── phases.py                  # novo: GET/PUT /projects/{id}/phases
│   │   └── deliveries.py              # {phase}: str; unarchive → 409; report do snapshot
│   └── main.py                        # inclui phases.router; backfill no lifespan
└── tests/
    ├── test_delivery_phases.py        # novo
    ├── test_delivery_archive.py       # unarchive 409, snapshot, backfill
    ├── test_delivery_report.py        # nomes, snapshot, etapas órfãs
    ├── test_deliveries.py             # fluxo com fases customizadas
    └── test_websocket_protocol.py     # PHASES_UPDATED, STAGE_DISPATCH

runner/agentic_runner/executor.py      # usa phase_name no prompt quando presente

frontend/src/
├── types/api.ts                       # remove DELIVERY_PHASES/PHASE_LABELS; ProjectPhase; Permission sem unarchive; eventos
├── services/api.ts                    # getPhases, updatePhases; remove unarchiveDelivery
├── hooks/
│   ├── useProjectPhases.ts            # novo
│   └── useWebSocket.ts                # PHASES_UPDATED; invalidar phases em DELIVERY_*
└── components/
    ├── settings/
    │   ├── PipelineSettings.tsx       # aba de fases: PhaseListEditor + agentes por fase da config
    │   └── PhaseListEditor.tsx        # novo: rascunho, adicionar/renomear/remover, bloqueio, aviso de versão
    └── delivery/
        ├── PhaseStepper.tsx           # fases do hook
        ├── DeliveriesView.tsx         # fases do hook
        ├── StageEditor.tsx            # nome da fase do hook
        ├── DeliveryActions.tsx        # remove Desarquivar
        └── DeliveryReport.tsx         # nomes vindos do relatório

README.md                              # fases configuráveis; arquivamento permanente
```

**Structure Decision**: Usa a estrutura existente. A configuração de fases ganha modelo, serviço e rota próprios (`delivery_phase(s)`), para não inchar `projects.py`. O snapshot fica em `delivery_archive.py` e `delivery_report.py`, onde arquivamento e relatório já vivem.

## Implementation Notes

1. **Ordem sugerida**:
   1. migração e modelo `delivery_phases`, com seed;
   2. troca de `DeliveryPhase` por `str` em todo o backend, com testes atuais verdes e sem mudança de comportamento;
   3. serviço e rota `/phases`, com bloqueio, versão e validação;
   4. criação e avanço de entrega pela configuração;
   5. pipeline e agentes com fases do projeto;
   6. fim do `unarchive`;
   7. snapshot no arquivamento, relatório a partir dele e backfill;
   8. WS e runner;
   9. frontend;
   10. constituição, README e ADR.

   O passo 2 é um refactor puro e deve ir num commit separado, para facilitar a revisão.
2. **Remoção do enum**: siga a lista de [data-model.md](data-model.md#consultas-afetadas). Pontos fáceis de esquecer:
   - `TARGET_ORDER` em `delivery_report.py` e `_TARGET_ORDER` em `agents.py`;
   - o path param `{phase}` nas 4 rotas de etapa;
   - os modelos WS.
3. **Lock**: use `select(Project).where(Project.id == id).with_for_update()` em `replace_phases` e `create_delivery`, como primeira consulta da transação.
4. **Snapshot no arquivamento**: mantenha a ordem `UPDATE` condicional → evento → `flush` → `build_report` → grava snapshot → `commit`. `build_report` usa `populate_existing`, então enxerga o estado já gravado na transação. Uma exceção ali deve fazer rollback de tudo.
5. **Backfill**: chame-o no `lifespan` depois de `recover_after_restart`. Use uma sessão por entrega e logue as falhas. O teste chama a função diretamente duas vezes, para provar a idempotência.
6. **Frontend**: o `PhaseListEditor` trabalha sobre uma cópia local de `phases`. "Salvar" envia a lista inteira com `version`. Trate `409 phases_locked` e `409 phases_changed` com mensagens específicas. O seletor de posição da fase nova lista só as posições de 0 até `N-2`.
7. **Migração**: o seed deve usar `op.bulk_insert` com UUIDs gerados em Python, compatível com SQLite. A coluna `phases_version` tem `server_default="0"`.

## Complexity Tracking

Sem violações da constituição. O conflito com o Princípio III (5 fases fixas) foi resolvido pela emenda v1.1.0, conforme o ADR-0005.
