# Implementation Plan: Arquivamento e Exclusão de Entregas

**Branch**: `004-archive-delete-deliveries` | **Date**: 2026-10-24 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `/specs/004-archive-delete-deliveries/spec.md`

## Summary

As entregas ganham um estado de arquivamento.

- **Arquivar**: qualquer usuário pode, com motivo obrigatório. A entrega sai da lista e do quadro e fica somente leitura, com a regra aplicada no serviço.
- **Relatório**: a entrega arquivada abre como um relatório de uma página, montado no backend: etapas, resumo de execuções, última execução por agente e cards. O relatório pode ser impresso.
- **Desarquivar e excluir**: exigem permissões nomeadas (`delivery.unarchive`, `delivery.delete`).
  - Elas são concedidas por um ponto único, `permissions_for`, que hoje lê uma lista de logins administradores da configuração e no futuro será trocado pela RBAC.
  - A exclusão é física e deixa um registro mínimo.
- **Bloqueio**: arquivar ou excluir é bloqueado enquanto houver trabalho de agente ativo.

Uma migração nova, nenhuma mudança no protocolo do runner e dois eventos de cliente (um alterado, um novo).

## Technical Context

**Language/Version**: Python 3.12+ (backend), TypeScript 5.9 com React 19 (frontend)

**Primary Dependencies**:
- backend: FastAPI, SQLAlchemy 2.0 async, Alembic, Pydantic v2 e pydantic-settings;
- frontend: React Query, Styled Components e lucide-react.

Nenhuma dependência nova.

**Storage**: PostgreSQL (SQLite nos testes). A migração `0003` acrescenta 3 colunas em `deliveries` e 2 tabelas.

**Testing**: pytest + mypy (backend), vitest + tsc (frontend)

**Target Platform**: backend no Render, frontend servido pelo backend, navegador desktop

**Project Type**: web app (backend + frontend). O runner não é afetado.

**Performance Goals**: relatório em menos de 3 s com 50 cards e 500 execuções (SC-004); eventos em tempo real em até 2 s (SC-002)

**Constraints**:
- a regra de somente leitura vale para qualquer cliente (FR-006);
- sem nenhum administrador configurado, ninguém é administrador (FR-024);
- rotas e UI decidem por permissão, nunca por papel (FR-025/026);
- o cascade da exclusão precisa funcionar em PostgreSQL e em SQLite.

**Scale/Scope**:
- backend: ~6 arquivos novos (`core/permissions.py`, `core/current_user.py`, `models/delivery_archive.py`, `services/delivery_archive.py`, `services/delivery_report.py`, migração `0003`) e ~8 alterados;
- frontend: ~4 componentes novos e 4 alterados;
- testes: 2 arquivos novos e 2 alterados.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Princípio | Avaliação | Status |
|-----------|-----------|--------|
| I. Control plane na nuvem e runner local | Tudo acontece no control plane. O runner e `/ws/runners` não mudam, e nenhuma conexão de entrada é criada. | ✅ |
| II. Kanban reativo | Cards de entrega arquivada saem do quadro e não disparam agentes; os `queued` são filtrados em `on_runner_online`. O arquivamento automático de cards em Production continua igual e separado. | ✅ |
| III. Fases e spec-driven | O ciclo de fases não muda. O arquivamento não altera `phase`, e o desarquivamento devolve a entrega à mesma fase. | ✅ |
| IV. Stack | FastAPI, SQLAlchemy async, Alembic, Pydantic v2, React 19 e Styled Components, sem Tailwind. A impressão usa CSS `@media print`, sem biblioteca de PDF. | ✅ |
| V. Test-first e observabilidade | Testes pytest para cada rota nova, para a guarda de somente leitura em cada mutação, para as permissões e para os eventos WS. Os eventos em tempo real cobrem arquivar, desarquivar e excluir. Tipagem estrita mantida. | ✅ |
| Governança (ADR para mudança de schema) | [ADR-0003](adr-0003-delivery-archive-and-permissions.md) cobre o schema, a guarda, a identidade e o contrato de permissões. | ✅ |

**Pós-design**: reavaliado depois da Fase 1, sem violações.

## Project Structure

### Documentation (this feature)

```text
specs/004-archive-delete-deliveries/
├── spec.md
├── plan.md                                    # este arquivo
├── research.md                                # R1–R10
├── data-model.md                              # colunas, tabelas, transições, consultas afetadas
├── quickstart.md                              # testes e cenários manuais
├── adr-0003-delivery-archive-and-permissions.md
├── contracts/
│   ├── rest-api.md                            # /me, archive, unarchive, delete, archived, report, guardas
│   └── ws-protocol.md                         # DELIVERY_UPDATED.archived, DELIVERY_DELETED
├── checklists/requirements.md
└── tasks.md                                   # /speckit-tasks (ainda não criado)
```

### Source Code (repository root)

```text
backend/
├── alembic/versions/0003_delivery_archive.py      # novo
├── app/
│   ├── core/
│   │   ├── config.py               # admin_users, local_username
│   │   ├── basic_auth.py           # guarda o login em scope["state"]["username"]
│   │   ├── current_user.py         # novo: CurrentUser, CurrentUserDep
│   │   └── permissions.py          # novo: Permission, permissions_for, require()
│   ├── models/
│   │   ├── enums.py                # DeliveryArchiveAction
│   │   ├── delivery.py             # archived_* + CheckConstraint + archive_events
│   │   ├── delivery_archive.py     # novo: DeliveryArchiveEvent, DeliveryDeletion
│   │   └── __init__.py             # exporta os novos modelos
│   ├── schemas/
│   │   ├── delivery.py             # archived_* no Summary, ArchiveRequest, DeleteRequest, DeliveryReport
│   │   ├── me.py                   # novo: MeRead
│   │   └── ws_messages.py          # DeliveryEvent.archived, DeliveryDeletedEvent
│   ├── services/
│   │   ├── errors.py               # DeliveryArchivedError, DeliveryBusyError, PermissionDeniedError
│   │   ├── deliveries.py           # ensure_active nas mutações; _broadcast com archived
│   │   ├── delivery_archive.py     # novo: has_active_work, archive, unarchive, delete
│   │   ├── delivery_report.py      # novo: build_report
│   │   └── orchestrator.py         # on_runner_online ignora entregas arquivadas
│   ├── api/v1/
│   │   ├── deliveries.py           # lista filtrada, /archived, /archive, /unarchive, DELETE, /report
│   │   ├── cards.py                # ensure_active nas mutações; board sem entregas arquivadas
│   │   └── me.py                   # novo: GET /me
│   └── main.py                     # inclui me.router
└── tests/
    ├── test_delivery_archive.py    # novo
    ├── test_permissions.py         # novo
    ├── test_deliveries.py          # lista sem arquivadas
    └── test_websocket_protocol.py  # eventos novos

frontend/src/
├── types/api.ts                    # archived_*, Me, DeliveryReport, eventos WS
├── services/api.ts                 # getMe, listArchivedDeliveries, archive, unarchive, delete, getReport
├── hooks/
│   ├── useWebSocket.ts             # queryKeys novos; DELIVERY_DELETED; invalidações
│   └── usePermissions.ts           # novo: useQuery(/me) → can(permission)
└── components/delivery/
    ├── DeliveriesView.tsx          # abas Ativas/Arquivo; abre o relatório para arquivadas
    ├── DeliveryActions.tsx         # novo: menu Arquivar/Desarquivar/Excluir
    ├── ArchiveDialog.tsx           # novo: motivo obrigatório (contador de 1.000)
    ├── DeleteDialog.tsx            # novo: confirmação por título
    └── DeliveryReport.tsx          # novo: relatório de página única + @media print

README.md, render.yaml              # AGENTIC_ADMIN_USERS e AGENTIC_LOCAL_USERNAME
```

**Structure Decision**: Usa a estrutura existente de backend e frontend. A lógica nova fica em serviços próprios (`delivery_archive.py`, `delivery_report.py`), para não inchar `deliveries.py`. Identidade e permissões ficam em `core/`, porque a RBAC vai crescer a partir dali.

## Implementation Notes

1. **Ordem sugerida**:
   1. migração e modelos;
   2. identidade e permissões, com `/me`;
   3. guarda de somente leitura e filtros de lista e board;
   4. arquivar e desarquivar;
   5. excluir;
   6. relatório;
   7. eventos WS;
   8. frontend;
   9. docs.

   Os passos 2 e 3 desbloqueiam o resto e são testáveis sozinhos.
2. **Guarda**:
   - `ensure_active` precisa ser a primeira linha de cada mutação.
   - Nas rotas de card, carregar a entrega com `session.get(Delivery, card.delivery_id)`.
   - O teste itera a tabela de mutações do contrato, para que uma rota nova esquecida apareça.
3. **Concorrência no arquivamento**: o `UPDATE deliveries SET archived_at=… WHERE id=:id AND archived_at IS NULL`, seguido da checagem de `rowcount`, evita dois eventos `archive` sem precisar de lock.
4. **Exclusão**: siga a ordem do R7. A transação é única, e o broadcast vem só depois do commit.
5. **Relatório**: use um número fixo de consultas (entrega com projeto, etapas e eventos; cards; todas as `AgentRun` da entrega e dos cards; cinco no total) e agrupe em Python. Não use uma consulta por card.
6. **`/me` no frontend**: `usePermissions` usa `staleTime: Infinity`, porque as permissões só mudam com reinício da implantação. Na falha, trata como sem permissões.
7. **Migração**: o `CheckConstraint` precisa ser compatível com SQLite (`batch_alter_table`), como na `0002`.

## Complexity Tracking

Sem violações da constituição.
