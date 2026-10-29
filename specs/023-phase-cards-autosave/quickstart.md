# Quickstart: validar a refatoração da tela de fases

Referências: [rest-api.md](contracts/rest-api.md), [mcp-tools.md](contracts/mcp-tools.md), [ui-phases-tab.md](contracts/ui-phases-tab.md), [data-model.md](data-model.md).

## Pré-requisitos

```bash
docker compose up -d db
cd backend && uv sync && uv run alembic upgrade head    # aplica 0012 (description + seed)
uv run uvicorn app.main:app --reload                     # :8000
cd frontend && npm install && npm run dev                # :5173
```

Use um projeto com pelo menos um agente no catálogo e **nenhuma** entrega ativa.

## Testes automatizados

```bash
cd backend && uv run pytest tests/test_delivery_phases.py tests/test_migration_0012_data.py tests/test_migrations.py && uv run mypy app
cd mcp-server && uv run pytest && uv run mypy agentic_mcp tests
cd frontend && npm test && npm run typecheck
```

Esperado: tudo verde; os casos listados em cada contrato estão cobertos.

## Cenários manuais

| # | Passos | Resultado esperado |
|---|---|---|
| 1 | Abrir Pipelines → "Fases da entrega" | Título e texto atuais; "Adicionar fase"; sem "Descartar", "Salvar fases" nem "Salvar pipeline". Fases padrão com descrição. |
| 2 | "Adicionar fase" → "Revisão" + descrição de 80 caracteres → Adicionar | Card antes de "Lista de Tarefas"; "Salvando…" e depois "Salvo"; novo bloco vazio na grade. |
| 3 | Tentar título "discovery" ou descrição com 81 caracteres | Erro no campo; confirmar desabilitado. |
| 4 | Arrastar "Revisão" para a 1ª posição; depois tentar soltá-la após "Execução" | A ordem muda e a grade acompanha; não há alvo depois das fixas. |
| 5 | Focar a alça de "Discovery", espaço → seta direita → espaço | Reordenada só pelo teclado e salva. |
| 6 | Na grade: "+ Passo", trocar agente, reordenar, encadear, remover passo | Cada ação salva sozinha; remover não pede confirmação. |
| 7 | Ver a fase Execução na grade | Box "Os agentes da Execução são configurados nas colunas do Kanban." |
| 8 | ⋯ → Remover numa fase com agentes | Diálogo com a contagem; ao confirmar, a fase some e o salvamento acontece. |
| 9 | Recarregar a página | Tudo do 2 ao 8 persistiu (SC-002). |
| 10 | Abas "Colunas do Kanban" / "Discover" | "Salvar pipeline" presente e funcionando como antes; salvar colunas não altera os passos das fases. |
| 11 | DevTools offline → renomear uma fase | A mudança aparece e é desfeita; mensagem de erro. |
| 12 | Em outra aba do navegador, renomear uma fase; na primeira (sem recarregar), mover uma fase | Configuração recarregada; aviso de alteração em outro lugar. Se o evento WS chegou antes, a tela já estava atualizada e a ação salva normalmente. |
| 13 | Criar uma entrega (ativa) e voltar à aba | Aviso de entregas ativas; "Adicionar fase", alças e ⋯ desabilitados. Lápis funciona: renomear "Discovery" salva; a entrega mostra o novo nome e continua na mesma fase. |

## API / MCP

```bash
TOKEN=...; P=<project_id>
curl -s -H "Authorization: Bearer $TOKEN" localhost:8000/api/v1/projects/$P/phases | jq '.phases[] | {key,name,description}'
```

- Com entrega ativa, um `PUT` com as mesmas chaves e descrições novas → 200. Trocar a ordem de duas fases livres → 409 `phases_locked`.
- Pelo MCP: `get_phases` mostra `description`; `update_phases` com `description` de 81 caracteres → `validacao`.
