# Quickstart: validar o Catálogo de Agentes e as execuções sem escrita

Contratos: [rest-api.md](contracts/rest-api.md) e [ws-protocol.md](contracts/ws-protocol.md). Modelo: [data-model.md](data-model.md).

## Pré-requisitos

Ambiente local do [README](../../README.md): PostgreSQL via `docker compose up -d`, backend, frontend e um clone git limpo de um repositório de teste.

```bash
cd backend && uv sync && uv run alembic upgrade head && uv run uvicorn app.main:app --reload
cd frontend && npm install && npm run dev
cd runner && uv sync && uv run agentic-runner start --token <TOKEN> --server-url ws://localhost:8000 --repo /tmp/sandbox-repo
```

## Testes automatizados

```bash
cd backend && uv run pytest && uv run mypy app
cd runner && uv run pytest && uv run mypy agentic_runner
cd frontend && npm test && npm run typecheck
```

O que precisa estar coberto, no mínimo:

- `backend/tests/test_agents.py`: CRUD, nome duplicado → 409, exclusão em uso → 409 com `usages`, isolamento entre projetos.
- `backend/tests/test_projects.py`: pipeline com `steps`, agente inexistente → 422, `chain_previous` no passo 0 → 422.
- `backend/tests/test_websocket_protocol.py`: runner com `protocol_version` 1 recusado; dispatch com `steps`; `AGENT_RUN_*` persistido e repassado; passos seguintes `skipped` em falha.
- `backend/tests/test_migrations.py`: upgrade, check e downgrade. Um teste novo, `test_migration_0002_data.py`, semeia JSON antigo e verifica deduplicação, renomeação `(2)`, `can_write` nos agentes de coluna e `chain_previous` nas fases.
- `runner/tests/test_workspace_guard.py`: arquivo novo é apagado, arquivo modificado volta, alteração prévia do dev é preservada, commit do agente é desfeito, índice é restaurado.
- `runner/tests/test_executor.py`: encadeamento liga e desliga, truncamento, parse de stream-json (resposta e skills), fallback para stdout.
- `frontend`: `AgentCatalog.test.tsx`, `PipelineSettings.test.tsx` (select, toggle de encadeamento, estado vazio).

## Cenários manuais ponta a ponta

1. **Catálogo (US1)**: na aba *Agentes*, crie "Analista" (sem escrita) e "Dev" (com escrita). Tente criar outro "Analista" → erro de nome em uso. Abra outro projeto → nenhum dos dois aparece.
2. **Pipeline por select (US2)**: em *Pipelines → Discovery*, adicione Analista e Analista de novo, e ligue "usar resposta do passo anterior" no segundo. Salve e recarregue → ordem e toggle mantidos, sem campo de prompt na tela.
3. **Sem escrita (US3)**: dê ao Analista um prompt como "Crie o arquivo NOTES.md com um resumo e responda 'ok'". Rode a fase Discovery e depois:
   ```bash
   git -C /tmp/sandbox-repo status --porcelain
   ```
   A saída deve ser vazia. No app, a execução mostra a resposta, o aviso `write_attempt` citando `NOTES.md`, e o status.
4. **Com escrita (US3 cenário 4)**: coloque Dev em `Doing` e mova um card para lá. As alterações ficam na branch da tarefa, e a resposta do Dev aparece no detalhe do card.
5. **Encadeamento (US4)**: no cenário 2, o `chained_input` do segundo passo é a resposta do primeiro. Desligue o toggle, rode de novo → `chained_input` nulo.
6. **Exclusão protegida**: tente excluir o Analista → o app lista "Discovery #1, #2" e não deixa excluir.
7. **Migração (US5)**: num banco com dados no formato antigo:
   ```bash
   uv run alembic downgrade 0001 && <semear JSON antigo> && uv run alembic upgrade head
   ```
   Os agentes aparecem no catálogo, os pipelines apontam para eles, e os agentes de coluna ficam com "pode gravar".
8. **Runner desatualizado**: conecte um runner da versão anterior → ele recebe `Runner outdated` e o frontend continua mostrando o runner offline.
