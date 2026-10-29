# Quickstart: validar o Dashboard de Consumo

**Feature**: 020-claude-usage-dashboard

## Pré-requisitos

- Backend, frontend e runner deste branch rodando (ver [README](../../README.md)), com a migração `0011_usage_records` aplicada (`uv run alembic upgrade head` em `backend/`).
- Um projeto com runner conectado, dois agentes no catálogo (A e B) e um pipeline de coluna com os dois em sequência.

## Testes automatizados

```bash
cd runner && uv run pytest
cd backend && uv run pytest
cd frontend && npm test
```

Cobertura esperada: [runner-protocol.md](contracts/runner-protocol.md#testes-pytest), [usage-api.md](contracts/usage-api.md#testes-pytest), [ui-usage-page.md](contracts/ui-usage-page.md#testes-vitest--testing-library).

## Cenários manuais

| # | Passos | Resultado esperado |
|---|---|---|
| 1 | Mover um card para a coluna do pipeline e esperar os dois agentes terminarem | No detalhe do card, cada run mostra custo e tokens; o total do card é a soma (US3) |
| 2 | Abrir **Consumo** pelo sidebar do projeto | `/usage?project=<id>` com os últimos 30 dias: os cartões batem com a soma das duas runs; "Dados disponíveis desde" = hoje (US1) |
| 3 | Conferir o custo das runs com o log `result` do runner (`total_cost_usd`) | O valor do cartão é igual à soma, sem diferença (SC-002) |
| 4 | Editar o prompt do agente A (nova versão), rodar o card de novo e expandir A na tabela | Duas versões, cada uma com seu custo médio (US2) |
| 5 | Mover outro card e **parar** o agente B no meio | Run B `cancelled` com "consumo parcial": tokens > 0, sem custo; não entra no custo médio (FR-008) |
| 6 | Configurar no agente B um `command` customizado (ex.: `echo ok`) e rodar | Run com "sem dados de uso"; aviso "1 execução sem dados" na página; coluna "Sem dados" = 1 em B |
| 7 | Mandar uma mensagem no chat de uma ideia (Discover) | O consumo do turno aparece com origem `discover`; o filtro de origem o isola |
| 8 | Excluir o agente A (sem pipeline usando) | A continua na tabela como "A · Projeto (excluído)" e nos totais |
| 9 | Escolher "Todos os projetos" com dois projetos com consumo | Linhas "Agente · Projeto" distintas para agentes homônimos |
| 10 | Intervalo customizado de 120 dias | Gráfico em barras semanais |
| 11 | Período sem execuções | Mensagem "Nenhuma execução neste período", sem gráfico |
| 12 | Conectar um runner da versão anterior (sem esta feature) e rodar um card | A execução funciona normalmente; a run aparece como "sem dados de uso" (FR-005) |
