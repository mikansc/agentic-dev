# Quickstart: validar arquivamento e exclusão de entregas

Contratos: [rest-api.md](contracts/rest-api.md) e [ws-protocol.md](contracts/ws-protocol.md). Modelo: [data-model.md](data-model.md).

## Pré-requisitos

- Backend e frontend rodando como no [README](../../README.md).
- Migração aplicada:

```bash
cd backend && uv run alembic upgrade head
```

- Para testar como administrador sem basic auth, inicie o backend com:

```bash
AGENTIC_LOCAL_USERNAME=dev AGENTIC_ADMIN_USERS='["dev"]' uv run uvicorn app.main:app --reload
```

- Para testar como não administrador, reinicie sem `AGENTIC_ADMIN_USERS`.

## Testes automatizados

```bash
cd backend && uv run pytest tests/test_delivery_archive.py tests/test_permissions.py tests/test_websocket_protocol.py && uv run mypy app
```

```bash
cd frontend && npm test && npm run typecheck
```

Os testes devem cobrir, no mínimo:

| Área | Cenário | Esperado |
|---|---|---|
| Arquivar | motivo vazio, só com espaços, ou com 1.001 caracteres | 422 |
| Arquivar | etapa `running`, card `queued` ou `running`, run `pending` | 409 `delivery_busy` |
| Arquivar | sucesso | some de `/deliveries`, aparece em `/deliveries/archived`, um evento `archive` |
| Somente leitura | cada mutação listada no contrato, em entrega arquivada | 409 `delivery_archived` |
| Board | card de entrega arquivada | não aparece |
| Desarquivar | sem permissão | 403 `forbidden` |
| Desarquivar | admin | volta para a lista, mesma fase e mesmas colunas, dois eventos no histórico |
| Excluir | sem permissão | 403, nada removido |
| Excluir | `confirm_title` errado | 422, nada removido |
| Excluir | admin, entrega com cards, runs e logs | 204; nenhuma linha restante em `delivery_stage_data`, `task_cards`, `agent_runs`, `agent_run_logs` e `delivery_archive_events`; uma linha em `delivery_deletions` |
| Permissões | `admin_users` vazio | `/me` sem permissões, para qualquer usuário |
| Permissões | basic auth ligada | `/me.username` igual ao login |
| Relatório | entrega sem execuções | 5 etapas (as não iniciadas como `not_started`), `run_summary` vazio |
| Relatório | agente com 3 runs (failed, failed, success) | o `run_summary` conta 3; `latest_runs` traz só a de sucesso |
| Relatório | agente apagado do catálogo | `agent_name` vem do snapshot |
| WS | arquivar e excluir | `DELIVERY_UPDATED{archived:true}` e `DELIVERY_DELETED` |

## Cenários manuais (navegador)

1. **Arquivar (US1)**:
   - Abra uma entrega e escolha *Arquivar*.
   - Tente confirmar sem motivo: o botão fica desabilitado.
   - Informe um motivo e confirme.
   - A entrega sai da aba **Ativas** e aparece na aba **Arquivo**, com data, autor e motivo.
   - Com uma segunda aba do navegador aberta no mesmo projeto, a mudança aparece em até 2 s.
2. **Bloqueio por execução ativa**:
   - Dispare uma fase com o runner online e tente arquivar durante a execução.
   - A mensagem pede para aguardar ou cancelar.
3. **Relatório (US2)**:
   - Na aba Arquivo, abra a entrega.
   - O relatório mostra o cabeçalho, as 5 etapas, o resumo de execuções, as últimas execuções e os cards.
   - Não há botões de edição nem quadro Kanban.
   - *Imprimir* gera uma página legível, com as saídas expandidas.
4. **Desarquivar (US3)**:
   - Como admin, use *Desarquivar*.
   - A entrega volta para Ativas, na mesma fase, com os cards nas mesmas colunas.
   - Como não admin, o botão não aparece.
5. **Excluir (US3)**:
   - Como admin, use *Excluir*. O botão só habilita depois de digitar o título exato.
   - Depois de confirmar, a entrega não aparece em nenhuma aba.
   - Como não admin, o botão não aparece. Confirme também que a chamada direta é recusada:

```bash
curl -i -X DELETE localhost:8000/api/v1/projects/$PID/deliveries/$DID -H 'content-type: application/json' -d '{"confirm_title":"…"}'
```

   - O esperado é `403`.
