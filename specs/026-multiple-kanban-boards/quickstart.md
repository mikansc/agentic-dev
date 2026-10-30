# Quickstart: validar múltiplos quadros Kanban

Referências: [rest-api.md](contracts/rest-api.md), [mcp-tools.md](contracts/mcp-tools.md), [ui.md](contracts/ui.md), [runner-protocol.md](contracts/runner-protocol.md), [data-model.md](data-model.md).

## Pré-requisitos

```bash
docker compose up -d db
cd backend && uv run alembic upgrade head      # aplica 0013_kanban_boards
cd backend && uv run uvicorn app.main:app --reload     # :8000
cd frontend && npm run dev                              # :5173
```

Use um banco **com dados anteriores** (projetos com cards ativos e arquivados, agentes nas colunas e auto-avanço ligado em alguma coluna) e um runner conectado ao projeto.

## Testes automatizados

```bash
cd backend && uv run pytest
cd mcp-server && uv run pytest
cd runner && uv run pytest
cd frontend && npm test && npm run typecheck
```

Esperado: tudo verde. Cobertura mínima nova:

- **Migração**: contagens de cards, passos e auto-avanço iguais antes e depois; numeração por `created_at`; prefixo derivado.
- **Endpoints de quadros e colunas**: todos os códigos de erro de [data-model.md](data-model.md#mapa-de-validação--erro).
- **Numeração concorrente**: 20 criações paralelas geram números 1..20 sem repetir.
- **Orquestrador**: colunas homônimas em quadros diferentes disparam só os agentes do próprio quadro; a coluna final arquiva.
- **MCP**: `list_boards`, `board_id` por prefixo e `card_id` por chave, com e sem `project_id`.
- **Frontend**: query `?board`, válida e inválida, push e replace; sidebar de Propriedades; modal de Execução.

## Cenários manuais

| # | Passos | Resultado esperado |
|---|---|---|
| 1 | Após a migração, abrir o Kanban de um projeto existente | Quadro "Kanban - <projeto>" com as 6 colunas, os cards de antes com chips `AD-1…AD-n` e o mesmo auto-avanço. URL sem `?board`. |
| 2 | Sidebar do dashboard | Sem "Pipelines". Clicar em "Propriedades" troca a sidebar: Voltar ao dashboard · Geral · Consumo · Pipelines · Quadros Kanban. |
| 3 | Propriedades › Pipelines | Abas "Fases da entrega" e "Discover", sem "Colunas do Kanban". |
| 4 | Quadros Kanban › Novo quadro › nome "Speckit flow" | O prefixo sugerido é `SF`. Trocar para `spec` vira `SPEC`. Criar leva a `/settings/boards/SPEC` com 6 colunas sem agentes. |
| 5 | Repetir com o prefixo `SPEC` ou o nome "speckit flow" | Erro no campo e nada é criado. |
| 6 | Na edição: renomear o título inline, adicionar a coluna "Spec review" com um agente e auto-avanço, arrastá-la para depois de Backlog e recarregar | Tudo persistido. A coluna tem chave `c_…`. Backlog e Production não podem ser arrastadas nem removidas. |
| 7 | Kanban › seletor › "Speckit flow" | URL `?board=SPEC`. Voltar no navegador retorna ao padrão. "Novo card" cria `SPEC-1` no Backlog do SPEC. |
| 8 | Mover `SPEC-1` para "Spec review" | O runner recebe `JOB_DISPATCH` com `column=c_…` e `column_name="Spec review"`. Só o agente do SPEC roda. Ao concluir, o card avança. |
| 9 | Abrir `/projects/:id/board?board=XYZ` | Mostra o padrão, a URL perde a query (sem nova entrada no histórico) e aparece o aviso "Quadro não encontrado; exibindo o padrão". |
| 10 | Remover "Spec review" com `SPEC-1` dentro | Bloqueado com "Há 1 cards ativos…". Mover o card e remover de novo funciona. |
| 11 | Entrega com Lista de Tarefas aprovada › avançar | O modal mostra "Os N cards serão criados no quadro 'Kanban - <projeto>'". Cancelar não muda nada. Confirmar cria `AD-(n+1)…` no Backlog do padrão. |
| 12 | Marcar "Tornar padrão" no SPEC e confirmar | A tag "Padrão" vai para o SPEC na lista, e o Kanban sem query abre o SPEC. Os cards antigos continuam no quadro antigo. |
| 13 | Excluir o quadro antigo (agora não padrão) com cards ativos, e depois sem cards | Primeiro bloqueado com a contagem. Depois excluído e fora do seletor. |
| 14 | MCP: `list_boards`, `get_kanban_board(board_id="SPEC")`, `get_card(card_id="SPEC-1", project_id=…)`, `get_card(card_id="SPEC-1")` | Listagem com prefixos e padrão. Cards com `key`. O último falha com `validacao: informe project_id…`. |
| 15 | MCP: `create_card(project_id, board_id="SPEC", delivery_id=…)` | `validacao: cards vinculados a entregas só existem no quadro padrão`. |
| 16 | Agentes › um agente usado numa coluna | Uso exibido como "Speckit flow · Spec review". |
