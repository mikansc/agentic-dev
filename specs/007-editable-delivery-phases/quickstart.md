# Quickstart: validar fases de entrega editáveis

Contratos: [rest-api.md](contracts/rest-api.md) e [ws-protocol.md](contracts/ws-protocol.md). Modelo: [data-model.md](data-model.md).

## Pré-requisitos

- Backend e frontend rodando como no [README](../../README.md).
- Um banco com pelo menos uma entrega **já arquivada antes** da migração, para validar o backfill.
- Migração aplicada:

```bash
cd backend && uv run alembic upgrade head
```

## Testes automatizados

```bash
cd backend && uv run pytest tests/test_delivery_phases.py tests/test_delivery_archive.py tests/test_delivery_report.py tests/test_websocket_protocol.py && uv run mypy app
```

```bash
cd frontend && npm test && npm run typecheck
```

```bash
cd runner && uv run pytest
```

Os testes devem cobrir, no mínimo:

| Área | Cenário | Esperado |
|---|---|---|
| Seed | projeto novo e projeto existente após a migração | 5 fases padrão, com os nomes atuais |
| Edição | adicionar fase no meio, renomear outra, remover uma terceira em um único PUT | 200; a ordem e os nomes batem; os `pipeline_steps` da removida somem; agentes intactos |
| Edição | nome vazio, com 61 caracteres, ou duplicado com outra caixa ("discovery" × "Discovery") | 422 |
| Edição | sem `task_breakdown`, com `execution` fora da última posição, ou com fase nova depois de `task_breakdown` | 422 |
| Edição | 13 fases, ou fases existentes reordenadas | 422 |
| Edição | só as 2 fases fixas | 200 |
| Bloqueio | 1 entrega ativa | 409 `phases_locked`, `active_deliveries: 1`, nada muda |
| Bloqueio | `version` antigo | 409 `phases_changed` |
| Bloqueio | `PUT /pipeline` com entrega ativa | 200 (FR-011) |
| Corrida | `create_delivery` e `PUT /phases` simultâneos (PostgreSQL) | uma das duas vence; a entrega nunca fica em uma fase inexistente |
| Fluxo | entrega nova após a edição | percorre as fases configuradas; sair de `task_breakdown` (renomeada) gera os cards |
| Desarquivar | admin e não admin | 409 `delivery_archive_permanent`; `/me` sem `delivery.unarchive` |
| Snapshot | arquivar | `report_snapshot` preenchido na mesma transação, com `schema_version: 1` e `backfilled: false` |
| Snapshot | falha simulada em `build_report` durante o arquivamento | nada arquivado (rollback) |
| Snapshot | renomear ou remover fases, editar agentes, `PATCH` de projeto | `report_snapshot` byte a byte igual |
| Snapshot | `GET …/report` de arquivada | igual a `snapshot.report`, com nomes antigos mesmo após o renomeio |
| Backfill | arquivada sem snapshot ao subir o app | snapshot com `backfilled: true`; uma segunda execução não altera nada |
| WS | `PUT /phases` | `PHASES_UPDATED` com a nova `version` |
| Runner | `STAGE_DISPATCH` de uma fase nova | `phase` = key, `phase_name` = nome, `context` indexado por nome |

## Cenários manuais

1. **Bloqueio** (US2): abra **Pipelines → Fases da entrega** em um projeto com entregas ativas. Os controles devem estar desabilitados, com a mensagem "Arquive ou exclua as N entregas ativas para editar as fases". O editor de agentes por fase deve continuar funcionando.
2. **Liberação**: arquive todas as entregas. A aba deve ser liberada sem recarregar a página, via `DELIVERY_UPDATED`.
3. **Edição** (US1):
   - Adicione "Revisão de Segurança" depois de Discovery. O seletor de posição não oferece lugar depois de "Lista de Tarefas".
   - Renomeie "Execução" para "Desenvolvimento".
   - Remova "Decisões Técnicas". A confirmação deve mostrar o número de agentes.
   - Salve e recarregue: a configuração persiste.
4. **Fases fixas**: "Lista de Tarefas" e "Desenvolvimento" não devem ter botão de remover.
5. **Duas abas**: com a aba aberta em duas janelas, salve em uma. A outra deve mostrar a nova lista. Se ela tiver um rascunho sujo, deve aparecer o aviso de configuração alterada.
6. **Entrega nova**: crie uma entrega. O indicador de fases deve mostrar a nova sequência e nomes. Configure um agente em "Revisão de Segurança", rode a fase com o runner e confira no log do runner o cabeçalho `## Current phase: Revisão de Segurança`.
7. **Relatório antigo** (US3):
   - Abra no Arquivo uma entrega arquivada antes da edição. O relatório deve mostrar "Decisões Técnicas" e "Execução" com os nomes antigos, e sem "Revisão de Segurança".
   - Não deve haver botão "Desarquivar", nem para administrador.
8. **Auditoria**: confira no banco, via `psql`, o envelope do snapshot:

```sql
SELECT id, report_snapshot->>'schema_version', report_snapshot->>'backfilled' FROM deliveries WHERE archived_at IS NOT NULL;
```

Todas as linhas devem ter `schema_version = 1`, e as antigas devem ter `backfilled = true`.
